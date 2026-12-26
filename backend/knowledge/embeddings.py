import math
import os
import requests
from core.ai_resources import local_post, short_call
from rest_framework.exceptions import ValidationError
from config.secret_manager import is_openai_configured,get_openai_api_key
from .retrieval_security import validate_embedding_batch, ordered_openai_vectors

DEFAULT_OLLAMA_MODEL = 'granite-embedding:278m'
# Models that silently drop text beyond this many tokens. Longer texts are embedded in parts.
TOKEN_LIMITS = {'granite-embedding': 512}


def token_estimate(text):
    """Deliberately high: Chinese, Japanese, Korean and digits cost about one token each."""
    return math.ceil(sum(.5 if c.isascii() and not c.isdigit() else 1 for c in text)) + 2


def windows(text, limit):
    """Split text into parts that fit, preferring spaces and sentence ends."""
    parts = []
    while token_estimate(text) > limit:
        cost, end = 2.0, 0
        for c in text:
            cost += .5 if c.isascii() and not c.isdigit() else 1
            if cost > limit:
                break
            end += 1
        cut = max(text.rfind(mark, end // 2, end) for mark in ' \n。！？')
        end = cut + 1 if cut > 0 else end
        parts.append(text[:end])
        text = text[end:]
    return [*parts, text] if text.strip() or not parts else parts


def _merge(vectors):
    """Average unit vectors so every part of a long text stays searchable."""
    if len(vectors) == 1:
        return vectors[0]
    units = [[x / (math.hypot(*v) or 1) for x in v] for v in vectors]
    mean = [sum(column) / len(units) for column in zip(*units, strict=True)]
    norm = math.hypot(*mean) or 1
    return [x / norm for x in mean]


# Embedding provider can be chosen independently of the future chat model.
def config():
    provider = os.getenv('EMBEDDING_PROVIDER', 'ollama').strip().lower()
    if provider == 'ollama':
        return provider, os.getenv('OLLAMA_EMBED_MODEL', DEFAULT_OLLAMA_MODEL)
    if provider == 'openai':
        return provider, os.getenv('OPENAI_EMBED_MODEL', 'text-embedding-3-small')
    raise ValidationError({'embedding': 'Invalid EMBEDDING_PROVIDER'})

def mapped():
    """Read this model from its file, so that its memory can be reclaimed. With 3.5 GB for Ollama the chat model does not fit beside it otherwise."""
    return {'options': {'use_mmap': True}} if '1' in (os.getenv('OLLAMA_EMBED_MAPPED', '0'), os.getenv('RAG_RESEARCH_COMPACT', '0')) else {}


def embed(texts, local_model=None):
    """``local_model`` replaces the configured one, for comparing texts that are not stored."""
    if not texts:
        return []
    provider, model = ('ollama', local_model) if local_model else config()
    try:
        if provider == 'ollama':
            base = os.getenv('OLLAMA_BASE_URL','http://host.docker.internal:11434').rstrip('/')
            limit = TOKEN_LIMITS.get(model.split(':')[0])
            groups = [windows(t, limit) if limit else [t] for t in texts]
            parts = [part for group in groups for part in group]
            with short_call():
                res = local_post(requests.post, base+'/api/embed', json=dict({'model': model, 'input': parts}, **mapped()), timeout=180)
                res.raise_for_status()
                vectors = res.json()['embeddings']
            if limit:
                found = iter(validate_embedding_batch(vectors, len(parts)))
                vectors = [_merge([next(found) for _ in group]) for group in groups]
        else:
            key = get_openai_api_key()
            if not key: raise ValidationError({'embedding': 'OPENAI_API_KEY is not configured'})
            res = requests.post('https://api.openai.com/v1/embeddings',
                headers={'Authorization':f'Bearer {key}'},
                json={'model':model,'input':texts}, timeout=180, allow_redirects=False)
            if not 200 <= res.status_code < 300:
                raise ValidationError({'embedding': 'Embedding provider returned a non-success status'})
            result = res.json()['data']
            vectors = ordered_openai_vectors(result, len(texts))
    except (requests.RequestException, KeyError, TypeError, ValueError):
        raise ValidationError({'embedding': 'Embedding request failed; check model availability and backend logs'}) from None
    try:
        return validate_embedding_batch(vectors, len(texts))
    except ValueError as exc:
        raise ValidationError({'embedding': str(exc)}) from None
