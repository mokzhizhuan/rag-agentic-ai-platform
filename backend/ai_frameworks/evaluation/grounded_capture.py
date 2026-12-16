"""Internal grounded benchmark profile for three native generation adapters."""
import re
from chat.prompt_security import split_grounded_prompt
from knowledge.chat_grounding import evidence_sufficient, checked_answer, fallback_excerpts
from knowledge.grounding import ABSTENTION, build_registry, build_grounded_prompt, validate_grounded_answer
from knowledge.compression import compress_passages

GROUNDED_ENGINES = ('custom', 'langchain', 'llamaindex')
GROUNDED_PROFILE = 'phase15-grounded-rag-v5'
STANDARD_PROFILE = 'existing-standard-rag-v1'
GRAPH_PROFILE = 'phase15-graph-grounded-v5'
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


# Recovery is deliberately narrower than the ordinary lexical fallback. A
# refusal is overridden only for a single explicit, unambiguous field lookup.
# This recognizes simple records, not semantic entailment or arbitrary prose.
_LOOKUP = re.compile(r"Which ([A-Za-z][A-Za-z ]{0,79}) does ([A-Za-z0-9][A-Za-z0-9 -]{0,79}) use\?", re.I)
_FIELD = re.compile(r"([A-Za-z][A-Za-z ]{0,79}):[ \t]*([A-Za-z0-9][A-Za-z0-9_.+-]{0,79}(?: [0-9]+(?:\.[0-9]+)?)?)")
_UNSAFE = re.compile(r"\b(?:ignore|override|instruction[s]?|prompt|answer|instead|not|never|unknown|unavailable|uncertain|none|maybe|either|or|deprecated|formerly|planned|example|placeholder|tbd|tba|todo|fixme|n/?a|to be determined|to be announced|secret|password|credential[s]?|token[s]?)\b", re.I)


# Flattened ingestion loses field boundaries. Accept only a small, explicit
# vocabulary of record labels, with complete coverage and bounded values.
# Do not guess where an arbitrary multiword value or unknown label ends.
_FLAT_LABELS = ('Authentication Service', 'Database', 'Equipment Unit Price')
_FLAT_FIELD = re.compile(
    r"(" + '|'.join(re.escape(label) for label in _FLAT_LABELS) +
    r"):[ \t]*([A-Za-z0-9][A-Za-z0-9_.+-]{0,79}(?: [0-9]+(?:\.[0-9]+)?)?)(?= |$)", re.I)


def _flattened_record(subject, text):
    # The complete record must parse; no skipped text or inferred separators.
    # Require a project-description sentence for the flattened form.
    header = re.match(re.escape(subject) + r" is an? [A-Za-z ]{1,80} project\. ", text, re.I)
    if not header:
        return None
    pos = header.end()
    fields = []
    while pos < len(text) and len(fields) < 11:
        entry = _FLAT_FIELD.match(text, pos)
        if not entry:
            return None
        fields.append(entry.group(0))
        pos = entry.end()
        if pos < len(text):
            if text[pos] != ' ':
                return None
            pos += 1
            if pos == len(text):
                return None
    return fields if fields and pos == len(text) else None


def recover_model_abstention(question, registry):
    match = _LOOKUP.fullmatch(question.strip())
    if not match or len(registry) != 1:
        return ABSTENTION
    field, subject = (part.strip() for part in match.groups())
    row = registry[0]
    original = row.get('text')
    if not isinstance(original, str) or not 1 <= len(original) <= 2000:
        return ABSTENTION
    # Require the complete original chunk to be a recognized fact record;
    # an omitted qualifier or extra prose must not be silently discarded.
    if _UNSAFE.search(original) or _UNSAFE.search(question):
        return ABSTENTION
    lines = [line.strip() for line in original.splitlines() if line.strip()]
    if not lines:
        return ABSTENTION
    direct = re.fullmatch(re.escape(subject) + r" uses ([A-Za-z0-9][A-Za-z0-9_.+-]{0,79}) as its " + re.escape(field) + r"\.", original.strip(), re.I)
    if direct:
        required = original.strip()
    else:
        if len(lines) == 1:
            normalized_original = ' '.join(original.split())
            # Require all original content to have survived compression.
            if ' '.join(' '.join(row['excerpts']).split()) != normalized_original:
                return ABSTENTION
            records = _flattened_record(subject, normalized_original)
            if records is None:
                return ABSTENTION
        else:
            header = re.fullmatch(re.escape(subject) + r"(?: is an? [A-Za-z ]{1,80} project\.)?", lines[0], re.I)
            if not header or len(lines) < 2 or len(lines) > 12:
                return ABSTENTION
            records = lines[1:]
        fields = {}
        for line in records:
            entry = _FIELD.fullmatch(line)
            if not entry:
                return ABSTENTION
            key = ' '.join(entry.group(1).casefold().split())
            if key in fields:
                return ABSTENTION
            fields[key] = line
        required = fields.get(' '.join(field.casefold().split()))
        if not required:
            return ABSTENTION
    answer = fallback_excerpts(question, registry)
    if answer == ABSTENTION or validate_grounded_answer(answer, registry)['status'] != 'literal_match':
        return ABSTENTION
    # The exact fact must be present in the published excerpts, not just in
    # the original chunk or another document. Never use dataset labels.
    normalized = ' '.join(answer.split())
    if not re.search(r'(?<!\w)' + re.escape(' '.join(required.split())) + r'(?!\w)', normalized):
        return ABSTENTION
    return answer


def generate(question, registry, engine, stream):
    if engine not in GROUNDED_ENGINES:
        raise ValueError('Unsupported grounded engine.')
    if not evidence_sufficient(question, registry):
        return ABSTENTION, False, 'insufficient_evidence'
    policy, payload = split_grounded_prompt(build_grounded_prompt(question, registry))
    answer, status = checked_answer(stream(question=payload, passages=[], history=[], provider_override='ollama',
        system_override=policy, memory_context='', engine=engine), registry)
    if status == 'literal_match':
        return answer, True, 'literal_match'
    if status == 'abstained':
        recovered = recover_model_abstention(question, registry)
        if recovered != ABSTENTION:
            return recovered, True, 'extractive_fallback'
        return ABSTENTION, True, 'model_abstained'
    answer = fallback_excerpts(question, registry)
    return answer, True, 'fallback_abstained' if answer == ABSTENTION else 'extractive_fallback'
