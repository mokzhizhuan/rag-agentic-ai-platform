"""Reuse local retrieval and Phase 12 literal grounding. Persist references, not raw chunks."""
from ai_frameworks.langgraph_agent.security import safe_text
from knowledge.grounding import ABSTENTION, build_grounded_prompt, validate_grounded_answer
from .validation import digest


def reference(row):
    return {'document_id': row['document_id'], 'chunk_index': row['chunk_index'],
            'digest': digest([row['filename'], row['page'], row['text']])}


def registry(owner, refs, document_ids, question=None):
    from knowledge.models import KnowledgeChunk
    from knowledge.embeddings import config
    from knowledge.document_scope import apply_document_scope
    provider, model = config()
    if provider != 'ollama' or type(refs) is not list or len(refs) > 8:
        raise ValueError('Invalid workflow evidence.')
    base = apply_document_scope(KnowledgeChunk.objects.all(), owner, document_ids, provider, model)
    rows = []
    seen = set()
    for ref in refs:
        chunk = base.select_related('document').get(document_id=ref['document_id'], index=ref['chunk_index'])
        row = dict(document_id=chunk.document_id, chunk_index=chunk.index, filename=chunk.document.filename, page=chunk.page, text=chunk.text)
        if reference(row) != ref:
            raise ValueError('Evidence changed.')
        safe_text(row['text'], 65536)
        safe_text(row['filename'], 255, multiline=False)
        if chunk.pk in seen:
            raise ValueError('Duplicate evidence.')
        seen.add(chunk.pk)
        rows.append(dict(row, chunk_id=chunk.pk, chunk_metadata=chunk.chunk_metadata))
    if question is None:
        return []
    from knowledge.compression import compress_passages
    from knowledge.grounding import build_registry
    return build_registry(compress_passages(question, rows, max_chars=9600, per_passage=1200))


def retrieve(owner, data):
    from knowledge.retrieval import retrieve_passages
    from knowledge.embeddings import config
    if config()[0] != 'ollama':
        raise ValueError('Local embeddings required.')
    rows = retrieve_passages(data['question'], owner, document_ids=data['document_ids'])[:8]
    refs = [reference(row) for row in rows]
    registry(owner, refs, data['document_ids'])
    return refs


def synthesize(question, evidence):
    from knowledge.chat_grounding import evidence_sufficient, checked_answer, fallback_excerpts
    from chat.providers import stream_generate
    if not evidence_sufficient(question, evidence):
        return ABSTENTION, False
    prompt = build_grounded_prompt(question, evidence)
    answer, status = checked_answer(stream_generate(question, [], [], provider_override='ollama', system_override=prompt), evidence)
    if status != 'literal_match':
        answer = fallback_excerpts(question, evidence)
    return safe_text(answer, 4000), True


def evaluate(answer, evidence):
    report = validate_grounded_answer(answer, evidence)
    return {k: report[k] for k in ('status', 'policy', 'claim_count', 'literal_match_count', 'citation_coverage') if k in report}
