"""Opt-in chat policy. Lexical sufficiency is conservative, not semantic entailment."""
import re
from .grounding import ABSTENTION, validate_grounded_answer
from .keyword_query import content_terms

PROFILES = ('standard', 'advanced', 'deep', 'research')
ENGINES = ('custom', 'langchain', 'llamaindex')


def validate_chat_profile(profile, mode, engine, provider, has_files, question):
    if profile not in PROFILES:
        raise ValueError('Unsupported retrieval profile.')
    if profile == 'standard':
        return
    if profile == 'research':
        from .research_chat import enabled
        if not enabled():
            raise ValueError('Research answers are switched off on this server.')
    if mode != 'rag' or engine not in ENGINES or provider != 'ollama' or has_files:
        raise ValueError('Advanced retrieval requires RAG mode, local Ollama, a supported generation framework and no attachments.')
    if not 2 <= len(question.strip()) <= 1000:
        raise ValueError('Advanced retrieval requires 2–1000 question characters.')


# Deliberately bounded noun variants; do not stem identifiers or arbitrary words.
_NOUN_VARIANTS = {word + 's': word for word in (
    'vector', 'database', 'extension', 'service', 'document', 'token',
    'embedding', 'workflow', 'attribute', 'field', 'record', 'chunk',
    'source', 'citation', 'endpoint', 'model', 'identifier', 'code',
)}


def _canonical(word):
    return _NOUN_VARIANTS.get(word, word)


def _question_terms(question):
    return {_canonical(word) for word in content_terms(question)}


def _words(text):
    return {_canonical(word) for word in re.findall(r'[^\W_]+', text.lower())}


def evidence_sufficient(question, registry):
    # Lexical coverage is a gate, not semantic entailment.
    terms = _question_terms(question)
    words = _words(' '.join(excerpt for row in registry for excerpt in row['excerpts']))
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
    """Return bounded verbatim excerpts from one individually sufficient citation.

    Rank by uncovered question terms before applying the four-line limit.
    Never combine citations to manufacture coverage. Distinct viable outputs
    from multiple citations are treated conservatively as ambiguous.
    """
    terms = _question_terms(question)
    if not terms:
        return ABSTENTION
    answers = []
    for row in registry:
        if not evidence_sufficient(question, [row]):
            continue
        candidates = []
        for index, excerpt in enumerate(row['excerpts']):
            text = ' '.join(excerpt.split())
            overlap = terms & _words(text)
            if not overlap or len(text) > 2000:
                continue
            line = f"{text} [{row['citation_id']}]"
            if validate_grounded_answer(line, registry)['status'] == 'literal_match':
                candidates.append((index, text, line, overlap))
        lines, texts, covered = [], [], set()
        while candidates and len(lines) < 4 and not terms <= covered:
            index, text, line, overlap = max(candidates, key=lambda item: (
                len(item[3] - covered), len(item[3]), -len(item[1]), -item[0]))
            if not overlap - covered:
                break
            candidates = [item for item in candidates if item[0] != index]
            if len('\n'.join(lines + [line])) > 4000:
                continue
            lines.append(line)
            texts.append(text)
            covered.update(overlap)
        answer = '\n'.join(lines)
        if terms <= covered and validate_grounded_answer(answer, registry)['status'] == 'literal_match':
            answers.append((frozenset(texts), answer))
    if not answers or any(texts != answers[0][0] for texts, _ in answers):
        return ABSTENTION
    return answers[0][1]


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
