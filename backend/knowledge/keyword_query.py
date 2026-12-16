"""Bounded lexical fallback; terms are parameters, never raw tsquery syntax."""
import re

KEYWORD_POLICY = 'strict-then-content-or-v1'
_STOP = set('a an the is are was were be been being do does did can could would should will shall may might which what who whom whose when where why how of for to in on at by from with and or as it its this that these those please tell me about use uses using'.split())


def content_terms(question):
    terms = re.findall(r'[^\W_]+', question.lower(), flags=re.UNICODE)
    return list(dict.fromkeys(t for t in terms if t not in _STOP and 2 <= len(t) <= 80))[:12]
