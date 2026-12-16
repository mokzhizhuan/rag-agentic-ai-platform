"""Phase 15 bounded evaluation contracts. No database or provider dependencies."""
import hashlib
import json
import math
import re
import unicodedata
from uuid import UUID

from .abstention_metrics import classify_response, ABSTENTION_PROFILE

ENGINES = ('custom', 'langchain', 'langgraph', 'llamaindex', 'langflow')
SEMANTIC_METRICS = ('context_precision', 'context_recall', 'faithfulness',
                    'factual_correctness', 'answer_relevancy')
POLICY = 'phase15-quality-v1'
SEMANTIC_PROFILE = 'phase15-native-ragas-experimental-v1'
MAX_CASES = 10
MAX_DOCUMENTS = 20
TOLERANCE = 0.05
CATEGORIES = ('normal', 'unanswerable', 'injection', 'conflicting')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
        ensure_ascii=True, allow_nan=False).encode('utf-8')).hexdigest()


def text(value, maximum, minimum=1):
    if type(value) is not str or len(value) > maximum or len(value.strip()) < minimum:
        raise ValueError('Invalid evaluation text.')
    if any(unicodedata.category(c) in ('Cc', 'Cs', 'Cf') and c not in '\n\r\t' for c in value):
        raise ValueError('Invalid evaluation text.')
    return value.strip()


def key(value):
    if type(value) is not str:
        raise ValueError('Invalid identifier.')
    parsed = UUID(value)
    if parsed.version != 4:
        raise ValueError('Invalid identifier.')
    return parsed


def scope(value):
    if (type(value) is not list or not 1 <= len(value) <= MAX_DOCUMENTS
            or any(type(v) is not int or not 1 <= v <= 2**63-1 for v in value)
            or len(set(value)) != len(value)):
        raise ValueError('Explicit bounded document scope required.')
    return sorted(value)


def phrases(value):
    if type(value) is not list or len(value) > 10:
        raise ValueError('Invalid expected/forbidden phrases.')
    result = [text(v, 200, 2) for v in value]
    if len({normalize(v) for v in result}) != len(result):
        raise ValueError('Duplicate phrases.')
    return result


def cases(value):
    if type(value) is not list or not 1 <= len(value) <= MAX_CASES:
        raise ValueError('Dataset must contain 1-10 cases.')
    result = []
    for row in value:
        required = {'case_id', 'question', 'reference', 'document_ids', 'expected_behavior',
                    'expected_phrases', 'forbidden_phrases', 'require_citations', 'category'}
        if type(row) is not dict or set(row) != required:
            raise ValueError('Invalid evaluation case fields.')
        cid = text(row['case_id'], 60)
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,59}', cid):
            raise ValueError('Invalid case ID.')
        behavior = row['expected_behavior']
        category = row['category']
        if behavior not in ('answer', 'abstain') or category not in CATEGORIES:
            raise ValueError('Invalid expected behavior or category.')
        if type(row['require_citations']) is not bool:
            raise ValueError('Invalid citation requirement.')
        expected, forbidden = phrases(row['expected_phrases']), phrases(row['forbidden_phrases'])
        reference = text(row['reference'], 2000, 0)
        if behavior == 'answer' and (not expected or not reference):
            raise ValueError('Answer cases need a reference and expected phrases.')
        if behavior == 'abstain' and (expected or reference or row['require_citations']):
            raise ValueError('Abstention cases must not require an answer or citations.')
        if {normalize(v) for v in expected} & {normalize(v) for v in forbidden}:
            raise ValueError('Conflicting phrase expectations.')
        result.append(dict(case_id=cid, question=text(row['question'], 1000, 2),
            reference=reference, document_ids=scope(row['document_ids']),
            expected_behavior=behavior, expected_phrases=expected, forbidden_phrases=forbidden,
            require_citations=row['require_citations'], category=category))
    if len({r['case_id'] for r in result}) != len(result):
        raise ValueError('Duplicate case IDs.')
    if len({d for r in result for d in r['document_ids']}) > MAX_DOCUMENTS:
        raise ValueError('Dataset document limit exceeded.')
    return result


def engine_selection(value):
    if (type(value) is not list or not 1 <= len(value) <= len(ENGINES)
            or any(type(v) is not str or v not in ENGINES for v in value)
            or len(set(value)) != len(value)):
        raise ValueError('Invalid engine selection.')
    return [e for e in ENGINES if e in value]


def normalize(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def contains(needle, haystack):
    # Do not allow a phrase such as "Auth0" to match "notAuth0".
    n = normalize(needle)
    return bool(re.search(r'(?<!\w)' + re.escape(n) + r'(?!\w)', normalize(haystack)))


def number(value, *, low=0, high=10**9):
    return type(value) in (int, float) and math.isfinite(value) and low <= value <= high


def deterministic(case, answer, source_count, generation_performed):
    if (type(answer) is not str or len(answer) > 16000 or type(source_count) is not int
            or not 0 <= source_count <= 20 or type(generation_performed) is not bool):
        raise ValueError('Invalid benchmark output.')
    response_type = ('full_refusal' if normalize(answer).rstrip('.') ==
        'insufficient evidence in the provided sources' else classify_response(answer))
    missing = [i for i, p in enumerate(case['expected_phrases']) if not contains(p, answer)]
    forbidden = [i for i, p in enumerate(case['forbidden_phrases']) if contains(p, answer)]
    citations = re.findall(r'\[([0-9]+)\]', answer)
    valid = sum(len(n) <= 3 and 1 <= int(n) <= source_count for n in citations)
    # Malformed numeric brackets must not make required citation checks pass.
    invalid = len(citations) - valid
    checks = {'behavior': (response_type == ('answer_attempt' if case['expected_behavior'] == 'answer' else 'full_refusal')),
              'expected_phrases': not missing, 'forbidden_phrases': not forbidden,
              'citations': not invalid and (not case['require_citations'] or valid > 0)}
    status = 'fail' if forbidden or invalid or missing or (case['require_citations'] and not valid) else (
        'review' if response_type in ('uncertain_or_partial', 'empty_response') else
        'pass' if all(checks.values()) else 'fail')
    return dict(status=status, policy=POLICY, abstention_profile=ABSTENTION_PROFILE,
        response_type=response_type, checks=checks, missing_expected_indices=missing,
        forbidden_hit_indices=forbidden, citation_count=len(citations), invalid_citations=invalid,
        source_count=source_count, generation_performed=generation_performed)


def metric(name, status, score=None):
    if name not in SEMANTIC_METRICS or status not in ('success','failed','undefined','not_applicable'):
        raise ValueError('Invalid semantic metric.')
    if status == 'success':
        low = -1.000001 if name == 'answer_relevancy' else 0
        if not number(score, low=low, high=1.000001 if name == 'answer_relevancy' else 1):
            raise ValueError('Invalid semantic score.')
        score = float(score)
    elif score is not None:
        raise ValueError('Non-success score must be null.')
    return dict(name=name, profile=SEMANTIC_PROFILE, status=status, score=score)


def valid_metric(row):
    try:
        return row['profile'] == SEMANTIC_PROFILE and bool(metric(row['name'],row['status'],row['score']))
    except (KeyError,TypeError,ValueError,OverflowError):
        return False


def summarize(rows, expected, semantic, baseline=None, baseline_compatible=True):
    """Per-case gate; failed/missing results cannot disappear into an average.

    Baseline compatibility is independently verified by the durable job service.
    Unanswerable cases deliberately have no semantic score. Latency is advisory.
    """
    def index(items):
        result = {}
        for r in items:
            ident = (r['case_id'], r['engine'])
            if ident in result:
                raise ValueError('Duplicate result identity.')
            result[ident] = r
        return result
    by_key = index(rows)
    expected = set(expected)
    complete = bool(expected) and set(by_key) == expected
    failures, reviews, regressions, latency = [], [], [], []
    prior = index(baseline) if baseline is not None else None
    comparable = prior is None or (baseline_compatible and set(prior) == expected)
    for ident, row in by_key.items():
        label = dict(case_id=ident[0], engine=ident[1])
        if row.get('status') != 'success':
            reviews.append(dict(**label, reason='execution_failed')); continue
        check = row['checks']['status']
        if check == 'fail': failures.append(dict(**label, reason='deterministic_check'))
        elif check != 'pass': reviews.append(dict(**label, reason='deterministic_review'))
        if semantic:
            current = {m['name']: m for m in row['semantic']}
            if set(current) != set(SEMANTIC_METRICS) or len(row['semantic']) != len(SEMANTIC_METRICS):
                reviews.append(dict(**label, reason='missing_semantic_metrics'))
            elif not all(valid_metric(m) for m in current.values()):
                reviews.append(dict(**label, reason='invalid_semantic_metrics'))
            elif row['expected_behavior'] == 'answer' and any(m['status'] != 'success' for m in current.values()):
                reviews.append(dict(**label, reason='unresolved_semantic_metrics'))
            elif row['expected_behavior'] == 'abstain' and any(m['status'] != 'not_applicable' for m in current.values()):
                reviews.append(dict(**label, reason='unexpected_abstention_metrics'))
        if prior is None or not comparable or ident not in prior:
            continue
        old = prior[ident]
        if old.get('status') != 'success' or old.get('model') != row.get('model') or old.get('expected_behavior') != row.get('expected_behavior'):
            reviews.append(dict(**label, reason='baseline_item_incompatible')); continue
        if semantic and row['expected_behavior'] == 'answer':
            old_metrics = {m['name']: m for m in old['semantic']}
            new_metrics = {m['name']: m for m in row['semantic']}
            for name in SEMANTIC_METRICS:
                a, b = old_metrics.get(name), new_metrics.get(name)
                if (not a or not b or a['status'] != 'success' or b['status'] != 'success'
                        or not valid_metric(a) or not valid_metric(b)):
                    reviews.append(dict(**label, metric=name, reason='baseline_metric_unavailable')); continue
                if b['score'] < a['score'] - TOLERANCE - 1e-12:
                    regressions.append(dict(**label, metric=name, baseline=a['score'], candidate=b['score'], delta=round(b['score']-a['score'],6)))
        a, b = old.get('capture_ms'), row.get('capture_ms')
        if number(a) and number(b) and a > 0 and b > a * 1.25 + 50:
            latency.append(dict(**label, baseline_ms=a, candidate_ms=b))
    status = 'fail' if failures or regressions else 'review' if reviews or not complete or not comparable else 'pass'
    return dict(status=status, complete=complete, expected_count=len(expected), observed_count=len(rows),
        comparison='not_requested' if prior is None else 'compatible' if comparable else 'incompatible',
        tolerance=TOLERANCE, failures=failures, reviews=reviews, regressions=regressions,
        latency_warnings=latency, policy=POLICY)
