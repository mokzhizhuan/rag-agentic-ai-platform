"""Opt-in chat policy. Lexical sufficiency is conservative, not semantic entailment."""
import re
from .grounding import ABSTENTION, validate_grounded_answer
from .keyword_query import content_terms

PROFILES = ('standard', 'advanced', 'deep')
ENGINES = ('custom', 'langchain', 'llamaindex')


def validate_chat_profile(profile, mode, engine, provider, has_files, question):
    if profile not in PROFILES:
        raise ValueError('Unsupported retrieval profile.')
    if profile == 'standard':
        return
    if mode != 'rag' or engine not in ENGINES or provider != 'ollama' or has_files:
        raise ValueError('Advanced retrieval requires RAG mode, local Ollama, a supported generation framework and no attachments.')
    if not 2 <= len(question.strip()) <= 1000:
        raise ValueError('Advanced retrieval requires 2–1000 question characters.')


def evidence_sufficient(question, registry):
    # Require all bounded content terms in the supplied excerpts. This catches
    # missing attributes but can reject synonyms and accept coincidental overlap.
    terms = set(content_terms(question))
    words = set(re.findall(r'[^\W_]+', ' '.join(
        excerpt for row in registry for excerpt in row['excerpts']).lower()))
    return bool(registry and terms and terms <= words)


def checked_answer(tokens, registry):
    """Consume a bounded generation completely before returning publishable text."""
    parts, size = [], 0
    for token in tokens:
        if not isinstance(token, str):
            raise ValueError('Invalid generation fragment.')
        size += len(token)
        if size > 16000:
            raise ValueError('Grounded answer exceeds limit.')
        parts.append(token)
    answer = ''.join(parts).strip()
    status = validate_grounded_answer(answer, registry)['status']
    return (answer, status) if status == 'literal_match' else (ABSTENTION, status)


def fallback_excerpts(question, registry):
    """Return labeled retrieval excerpts, not a verified semantic answer.

    Only use the highest-ranked citation, never pool unrelated documents to
    satisfy coverage. Keep complete retained excerpts, with original citation
    IDs, and independently validate the resulting text before publication.
    """
    if not registry or not evidence_sufficient(question, registry[:1]):
        return ABSTENTION
    terms = set(content_terms(question))
    row = registry[0]
    lines = []
    covered = set()
    for excerpt in row['excerpts']:
        text = ' '.join(excerpt.split())
        overlap = terms & set(re.findall(r'[^\W_]+', text.lower()))
        if not overlap or len(text) > 2000:
            continue
        line = f"{text} [{row['citation_id']}]"
        if validate_grounded_answer(line, registry)['status'] != 'literal_match':
            continue
        if line not in lines:
            lines.append(line)
            covered.update(overlap)
        if len(lines) >= 4:
            break
    answer = '\n'.join(lines)
    if not terms <= covered or len(answer) > 4000:
        return ABSTENTION
    return answer if validate_grounded_answer(answer, registry)['status'] == 'literal_match' else ABSTENTION


def prepare_chat(question, owner_sub, profile):
    from .embeddings import config
    from .grounding import prepare_grounded_retrieval
    from .retrieval import RetrievalError
    if config()[0] != 'ollama':
        raise RetrievalError('Advanced chat requires local Ollama embeddings.')
    deep = profile == 'deep'
    return prepare_grounded_retrieval(question, owner_sub, max_queries=3 if deep else 1,
        rewrite=deep, decompose=deep, top_k=8, adaptive=True, min_k=2,
        score_gap=.15, max_chars=12000, candidate_limit=20, min_similarity=.15)


def chat_sources(result, profile):
    from .comparison import _location
    scores = {r['chunk_id']: r for r in result['passages']}
    return [dict(document_id=r['document_id'], filename=r['filename'], page=r['page'],
        chunk_index=r['chunk_index'], chunk_id=r['chunk_id'], citation_id=r['citation_id'],
        excerpt='\n'.join(r['excerpts']), source=_location(r), source_spans=r['source_spans'],
        similarity=scores[r['chunk_id']].get('first_hit', {}).get('similarity'),
        rerank_score=scores[r['chunk_id']]['rerank_score'], retrieval_profile=profile)
        for r in result['citation_registry']]
