"""Bounded, deterministic retrieval for explicit structured project-fact requests.

Only the supported grammar is routed here. Other objectives retain the existing
agent workflow. Evidence is data: recognize complete positive fact statements,
never interpret instructions or infer a value from semantic similarity alone.
"""
import re
from decimal import Decimal

MAX_SEARCHES = 4  # initial combined search, then at most three focused searches
MAX_PASSAGES = 2 * MAX_SEARCHES
FIELDS = {
    'database': 'database', 'database technology': 'database',
    'authentication service': 'authentication', 'authentication': 'authentication',
    'equipment unit price': 'price', 'equipment cost per unit': 'price',
    'verification code': 'code',
}
LABELS = {'database': 'Database', 'authentication': 'Authentication service',
          'price': 'Equipment unit price', 'code': 'Verification code'}
TERMS = {'database': 'database technology', 'authentication': 'authentication service',
         'price': 'equipment cost per unit', 'code': 'verification code'}
FOCUSED = {'database': 'Which database does {project} use?',
           'authentication': 'Which authentication service does {project} use?',
           'price': 'How much does each equipment unit cost for {project}?',
           'code': 'What is the verification code for {project}?'}
OBJECTIVE = re.compile(r"Search my knowledge base for (Project [A-Za-z0-9_-]{1,60})['’]s (.+?)[.?]?", re.I)
PROJECT = re.compile(r'\bProject [A-Za-z0-9_-]+', re.I)
PRODUCT = r'[A-Za-z0-9][A-Za-z0-9_+.-]{0,63}(?: with [A-Za-z0-9][A-Za-z0-9_+.-]{0,63})?'
PRICE = r'([0-9]{1,9}(?:\.[0-9]{1,2})?) (Singapore dollars|SGD|US dollars|USD|euros|EUR)'


def classify(objective):
    """Return (project, ordered unique fields), or None for legacy routing."""
    m = OBJECTIVE.fullmatch(objective.strip())
    if not m:
        return None
    project, requested = m.groups()
    parts = re.split(r'\s*,\s*(?:and\s+)?|\s+and\s+', requested.casefold())
    if not 1 <= len(parts) <= 3 or any(p not in FIELDS for p in parts):
        return None
    fields = tuple(FIELDS[p] for p in parts)
    if len(set(fields)) != len(fields):
        return None
    return project, fields


def initial_query(plan):
    project, fields = plan
    return project + ' ' + ', '.join(TERMS[f] for f in fields)


def focused_query(plan, field):
    return FOCUSED[field].format(project=plan[0])


def allowed_queries(plan):
    return [initial_query(plan)] + [focused_query(plan, f) for f in plan[1]]


def facts(project, content):
    """Yield explicit fact values; require same-project, positive statements.

    A standalone project header or an explicit project fact establishes scope
    for following bare facts. Mixed-project passages are never accepted.
    """
    if {p.casefold() for p in PROJECT.findall(content)} != {project.casefold()}:
        return
    # Handle the existing normalized Atlas header followed by an explicit fact.
    prefix = re.escape(project)
    content = re.sub(r'^'+prefix+r'\s+[—–-]\s+Equipment Inventory\s+(?='+prefix+r'\b)', '', content, flags=re.I)
    scoped = False
    parts = re.split(r'(?<=[.!?])\s+|\r?\n', content.strip())
    for i, raw in enumerate(parts):
        raw = raw.strip()
        if not raw:
            continue
        if i == len(parts)-1 and len(content) >= 800 and not raw.endswith('.'):
            continue  # do not accept a possibly truncated terminal fact
        clause = raw.removesuffix('.')
        if re.fullmatch(prefix+r'(?:\s+[—–-]\s+Equipment Inventory)?', clause, re.I):
            scoped = True
            continue
        explicit = bool(re.match(prefix+r'(?:\s|[’\']s\s)', clause, re.I))
        patterns = [
            ('database', prefix+r' uses ('+PRODUCT+r') as its database'),
            ('database', prefix+r"['’]s database is ("+PRODUCT+r')'),
            ('authentication', prefix+r"['’]s authentication service is ("+PRODUCT+r')'),
            ('authentication', prefix+r' uses ('+PRODUCT+r') for authentication'),
            ('code', prefix+r"['’]s verification code is ([A-Za-z0-9_-]{1,80})"),
            ('price', prefix+r"['’]s equipment unit price is "+PRICE),
        ]
        if scoped:
            patterns += [('database', r'(?:The )?database(?: is|:) ('+PRODUCT+r')'),
                         ('authentication', r'(?:The )?authentication service(?: is|:) ('+PRODUCT+r')'),
                         ('code', r'(?:The )?verification code(?: is|:) ([A-Za-z0-9_-]{1,80})'),
                         ('price', r'Each equipment unit costs '+PRICE)]
        for field, pattern in patterns:
            m = re.fullmatch(pattern, clause, re.I)
            if not m:
                continue
            if field == 'price':
                amount, currency = m.groups()
                currency = {'singapore dollars':'SGD','us dollars':'USD','euros':'EUR'}.get(currency.casefold(), currency.upper())
                value = f'{currency} {format(Decimal(amount).normalize(), "f")}'
            else:
                value = m.group(1)
                if any(w in {'not','no','none','unknown','unavailable','tbd','null','false','unspecified','pending','n/a'} for w in value.casefold().split()):
                    continue
            if explicit:
                scoped = True
            yield field, value
            break
        else:
            # Do not carry a bare-fact scope across unrelated prose.
            scoped = False


def coverage(plan, evidence):
    project, fields = plan
    found = {f:{} for f in fields}
    for index, passage in enumerate(evidence, 1):
        for field, value in facts(project, passage['text']):
            if field in found:
                found[field].setdefault(value.casefold(), (value, index))
    return found


def next_query(plan, tasks, evidence):
    if not tasks:
        return initial_query(plan)
    if len(tasks) >= MAX_SEARCHES:
        return None
    found = coverage(plan, evidence)
    done = {t['task'] for t in tasks}
    for field in plan[1]:
        query = focused_query(plan, field)
        if not found[field] and query not in done:
            return query
    return None


def answer(plan, evidence):
    found = coverage(plan, evidence)
    lines = [plan[0]+':']
    for field in plan[1]:
        values = list(found[field].values())
        if len(values) == 1:
            value, citation = values[0]
            lines.append(f'{LABELS[field]}: {value} [{citation}].')
        elif values:
            citations = ' '.join(f'[{i}]' for i in sorted({i for _, i in values}))
            lines.append(f'{LABELS[field]}: conflicting retrieved statements {citations}; unable to verify a single value.')
        else:
            lines.append(f'{LABELS[field]}: insufficient supported evidence in the retrieved passages.')
    return '\n'.join(lines)


def progress(plan, evidence):
    found = coverage(plan, evidence)
    return {'retrieval_requested': len(found),
            'retrieval_covered': sum(len(v) == 1 for v in found.values()),
            'retrieval_conflicts': sum(len(v) > 1 for v in found.values())}
