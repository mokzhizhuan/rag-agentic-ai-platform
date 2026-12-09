"""Internal grounded benchmark profile for three native generation adapters."""
from knowledge.chat_grounding import evidence_sufficient, checked_answer, fallback_excerpts
from knowledge.grounding import ABSTENTION, build_registry, build_grounded_prompt
from knowledge.compression import compress_passages

GROUNDED_ENGINES = ('custom', 'langchain', 'llamaindex')
GROUNDED_PROFILE = 'phase15-grounded-rag-v3'
STANDARD_PROFILE = 'existing-standard-rag-v1'
GRAPH_PROFILE = 'phase15-graph-grounded-v3'
FLOW_PROFILE = 'phase15-flow-evidence-gated-v3'


def profiles(engines):
    return {e: GROUNDED_PROFILE if e in GROUNDED_ENGINES else GRAPH_PROFILE if e == 'langgraph' else FLOW_PROFILE if e == 'langflow' else STANDARD_PROFILE for e in engines}


def registry_for(question, passages, owner, document_ids):
    from knowledge.document_scope import apply_document_scope
    from knowledge.embeddings import config
    from knowledge.models import KnowledgeChunk
    from ai_frameworks.langgraph_agent.security import safe_text
    provider, model = config()
    if provider != 'ollama' or not document_ids or len(passages) > 20:
        raise ValueError('Invalid grounded scope.')
    base = apply_document_scope(KnowledgeChunk.objects.all(), owner, document_ids, provider, model)
    rows = []
    for p in passages:
        chunk = base.select_related('document').get(document_id=p['document_id'], index=p['chunk_index'])
        if p['text'] != chunk.text:
            raise ValueError('Retrieved evidence changed.')
        safe_text(chunk.text, 65536)
        rows.append(dict(chunk_id=chunk.pk, document_id=chunk.document_id, filename=chunk.document.filename,
                         page=chunk.page, chunk_index=chunk.index, text=chunk.text, chunk_metadata=chunk.chunk_metadata))
    return build_registry(compress_passages(question, rows, max_chars=12000, per_passage=2000))


def generate(question, registry, engine, stream):
    if engine not in GROUNDED_ENGINES:
        raise ValueError('Unsupported grounded engine.')
    if not evidence_sufficient(question, registry):
        return ABSTENTION, False, 'insufficient_evidence'
    answer, status = checked_answer(stream(question=question, passages=[], history=[], provider_override='ollama',
        system_override=build_grounded_prompt(question, registry), memory_context='', engine=engine), registry)
    if status == 'literal_match':
        return answer, True, 'literal_match'
    if status == 'abstained':
        return ABSTENTION, True, 'model_abstained'
    answer = fallback_excerpts(question, registry)
    return answer, True, 'fallback_abstained' if answer == ABSTENTION else 'extractive_fallback'
