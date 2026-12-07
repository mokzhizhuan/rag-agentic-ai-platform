"""Closed read-only registry. Model arguments never contain owner or document scope."""
from dataclasses import dataclass
from types import MappingProxyType
import math

@dataclass(frozen=True)
class ToolSpec:
    argument: str
    maximum: int
    description: str

TOOLS = MappingProxyType({
    'calculator': ToolSpec('expression', 200, 'Arithmetic only: + - * / % and parentheses.'),
    'knowledge_search': ToolSpec('question', 1000, 'Search the authenticated owner’s indexed documents.'),
})

class InvalidDecision(ValueError):
    pass

def validate_arguments(name, arguments):
    if not isinstance(name, str) or name not in TOOLS:
        raise InvalidDecision('Unknown tool.')
    spec = TOOLS[name]
    if type(arguments) is not dict or set(arguments) != {spec.argument}:
        raise InvalidDecision('Invalid tool arguments.')
    value = arguments[spec.argument]
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= spec.maximum:
        raise InvalidDecision('Invalid tool argument.')
    return {spec.argument: value.strip()}

def dispatch(name, arguments, owner):
    """Only the trusted controller may call this with a server-bound owner."""
    args = validate_arguments(name, arguments)
    from ..tools import calculate, knowledge_search
    if name == 'calculator':
        return calculate(args['expression'])
    from knowledge.embeddings import config
    if config()[0] != 'ollama':
        raise ValueError('Advanced knowledge search requires local embeddings.')
    return knowledge_search(args['question'], owner)

def normalize_output(name, output):
    if name == 'calculator':
        if not isinstance(output, str) or len(output) > 100 or not output.strip():
            raise ValueError('Invalid calculator output.')
        return output
    if name != 'knowledge_search' or not isinstance(output, list):
        raise ValueError('Invalid retrieval output.')
    result = []
    for p in output[:2]:
        if not isinstance(p, dict):
            raise ValueError('Invalid passage.')
        doc, index, page = p.get('document_id'), p.get('chunk_index'), p.get('page')
        score = p.get('similarity')
        if (type(doc) is not int or doc <= 0 or type(index) is not int or index < 0
            or (page is not None and (type(page) is not int or page < 0))
            or type(score) not in (int,float) or not -1 <= score <= 1 or not math.isfinite(score)
            or not isinstance(p.get('text'), str) or not isinstance(p.get('filename'), str)):
            raise ValueError('Invalid passage.')
        result.append(dict(document_id=doc, chunk_index=index, page=page,
                           similarity=score, filename=p['filename'][:150], text=p['text'][:800]))
    return result
