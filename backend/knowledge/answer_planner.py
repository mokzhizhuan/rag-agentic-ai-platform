"""Finds the source statement that answers a question, without a language model.

Every part of a question becomes a need: who or what it is about, which property is
asked, and what kind of value would answer it. A statement (a sentence or one table
cell) is accepted only when all three fit. A linked question needs two statements: one
that connects the subject to a second thing, and one whose own subject is that thing.
Shared words alone are never enough. Everything returned is copied from a source.
"""
import re
from dataclasses import dataclass, field
from datetime import date

from .conflicts import _DATE, _DATE_EN, _MONTHS, _values
from .entity_extraction import _OPENERS, mentions
from .evidence_text import _ATTRIBUTES, _QUALIFIERS, attributes, codes, fold, key_terms, sentences, terms
from .governance import suspicious

SAME = .5            # Share of the asked words a statement must repeat when its property is not a known one.
CLOSE = .62          # Meaning similarity that can replace repeated words when the kind of value also fits.
MAX_LINKS = 2        # Connections followed: at most three statements in a chain.
MARGIN = .04         # A different value this close in similarity makes the choice unsafe.
MAX_STATEMENTS = 400

# What kind of value answers the question. Order matters: the first match wins.
_KINDS = [(kind, re.compile(pattern, re.I)) for kind, pattern in (
    ("clock", r"\bwhat time\b|\bat what hour\b|几点|何時(?!間)|몇\s?시(?!간)"),
    ("time", r"\bhow (?:long|quickly|soon|early|late|often)\b(?!.{0,20}\b(?:km|kilomet|met(?:er|re)|miles?)\b)|\bhow many (?:seconds|minutes|hours|days|weeks|months|years)\b"
             r"|多久|多长时间|几(?:天|日|小时|分钟|周|个月|年)|(?:どの|どれ)くらいで(?!す)|何(?:日|時間|分|週間|か月|ヶ月|年)間?|얼마나\s?(?:빨리|오래|걸)|며칠|몇\s?(?:시간|분|일|주|개월|년)"),
    ("speed", r"\bhow fast\b|\bspeed\b|速度|多快|速さ|속도"),
    ("mass", r"\bhow heavy\b|\bweigh\w*\b|多重|重量|重さ|무게|중량"),
    ("length", r"\bhow (?:far|tall|wide|deep)\b|\bhow many (?:kilomet|met)\w+\b|多远|多高"),
    ("money", r"\bhow much\b.{0,40}\b(?:pay|costs?|charged?|price|fee)\b|\b(?:pay|costs?|price|fee|fare|rent)\b|多少钱|价格|费用|[费費]是多少|花.{0,6}钱"
              r"|いくら|料金|価格|値段|얼마.{0,8}(?:내|냅|지불|듭|드나)|돈이?\s?얼마|가격|요금(?!제)|비용|료는|비는\s?얼마"),
    ("person", r"\bwho(?:se|m)?\b|谁|哪位|誰|누구|누가"),
    ("place", r"\bwhere\b|哪里|哪儿|在哪|どこ|어디"),
    ("number", r"\bhow (?:many|much)\b|多少|几|いくつ|何|どのくらい|どれ(?:だけ|くらい)|얼마|몇"),
)]
_COUNTER = re.compile(r"(?:几|何|몇\s?)([^\W\d_])|\b(?:which|what|how many) ([a-z]{3,})\b", re.I)
_VAGUE = frozenset("个個つ번개人名 kind type sort is are was does do did the much many company person people".split()) | set("个個つ개번人")
_SPEED = re.compile(r"\d\s*(?:knots?|km/h|kph|mph|m/s|节|公里/小时|ノット|노트|시속)", re.I)
_NUMBER = re.compile(r"\d")
_NAME = re.compile(r"(?<![A-Za-z0-9-])[A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+)*(?![A-Za-z0-9])")
_NOT_NAMES = _OPENERS | {m.capitalize() for m in _MONTHS} | {"Mr", "Mrs", "Ms", "Dr", "Since", "Until", "Fare", "Notice", "Also", "Only", "Once"}
# "What is the phone number of the person who ..." asks for the number, not for the person.
_HEAD = [re.compile(p, re.I) for p in (
    r"\bwhat(?:'s| is| are| was| were)\s+(?:the\s+)?((?:[\w-]+ ){0,3}?[\w-]+)\s+(?:of|for|in|on|at|that|which|from)\b",
    r"的([^的，,？?]{1,10}?)(?:是|为|有|在)?(?:多少|什么|几|谁|哪|多长|多久|多大)", r"の([^のはがを、？?]{1,12})(?:は|が|を)",
    r"의\s?([가-힣 ]{1,12}?)(?:은|는|이|가|을|를)(?=\s|[?？]|$)")]
_FILLER = frozenset("much many get gets long often take takes need needs have has my you your we i there do does answer give if am can able each every per please tell me current currently now".split())
# Words that only say which kind of value is wanted. Any other word has to be accounted for by the statement.
_KIND_WORDS = {
    "money": r"\b(?:pay\w*|cost\w*|spend\w*|buy\w*|purchase\w*|price\w*|charge\w*|money|month|year)\b|买|购|花|交|付|钱|一[台个]|每[个]?[月年天]|要|買う?|払\w*|必要|毎[月年日]|だと|사려면|내나요|내야|매[달년]|돈이?|필요\w*|쓰면",
    "time": r"\b(?:last\w*|time|within|by)\b|需要|时间|かかり\w*|時間|以内|걸\w+|시간", "speed": r"\b(?:go|run|travel|move|top|fast)\b|最快|最高|走|走る|出",
    "person": r"\b(?:is|the|of)\b", "clock": r"\btime\b", "mass": r"\bheavy\b", "length": r"\b(?:far|tall|wide|deep)\b", "number": r"$^", "place": r"$^",
}
_IMPLIED = {"money": {"price"}, "mass": {"weight"}, "person": {"person", "maker", "supplier"}}
_COLUMN_UNITS = {
    "time": r"\b(?:s|sec|seconds?|min|minutes?|h|hrs?|hours?|days?|weeks?|months?|years?)\b|time|秒|分|小时|時間|天|日|周|週|月|年|시간|분|초|일|주|개월|년|기간",
    "clock": r"time|opens?|closes?|时间|時刻|時間|시각|시간", "speed": r"km/h|mph|knots?|m/s|speed|速|속도",
    "money": r"SGD|USD|EUR|JPY|KRW|CNY|GBP|[$€£¥₩]|price|cost|fee|rent|元|円|원|价|費|费|料|価格|가격|요금|료|비용",
    "mass": r"\b(?:g|kg|lb|t)\b|weight|重|무게|중량|公斤|キロ", "length": r"\b(?:mm|cm|m|km)\b|length|distance|range|height|width|距离|距離|米|公里|거리|길이|높이",
}
_EFFECTIVE = re.compile(r"\b(?:from|since|as of|effective|valid|dated|version|revised|updated)\b|自.{0,16}起|起|生效|版|规定|から|以降|付|改定|改訂|부터|시행|규정|개정", re.I)
# Says that two names mean the same thing, which connects them whatever was asked.
_IDENTITY = re.compile(r"\b(?:is|are) (?:model|type|also called|known as)\b|型号[是为]|型番は|又称|别名|別名|モデル名?は|모델명?은", re.I)
_CJK = re.compile(r"[一-鿿ぁ-ヿ가-힣]")
_LEAD = re.compile(  # A leading date or condition is not the subject.
    r"^(?:自|从|根据|按照)?[^，,、。]{0,24}?\d[^，,、。]{0,16}(?:起|以来|以降|から|부터|规定|規則では|規定では|따르면)[，,、\s]*")
_SUBJECT = re.compile(r"^(.+?)(?:的|由|位于|共?有|包含|是|为|在|每|会|最多|营业|の|には|では|は|が|(?<=[가-힣A-Za-z0-9])(?:에서는|에는|은|는|이|가|의|에)(?=\s))")


@dataclass
class Need:
    text: str
    codes: set
    names: list
    attributes: set
    kind: str
    counter: str
    qualifiers: set
    asked: set = field(default_factory=set)
    head: set = field(default_factory=set)
    head_text: str = ""
    unexplained: set = field(default_factory=set)
    when: object = None
    target: set = field(default_factory=set)      # The property to answer; other properties describe a link.


@dataclass
class Statement:
    text: str
    row: dict
    header: str = ""
    label: str = ""
    doubtful: bool = False    # Text recognition was not sure of it.

    def __post_init__(self):
        folded = fold(self.text)
        self.folded, self.codes, self.attributes = folded, codes(self.text), attributes(self.header or self.text)
        self.names, self.subject = _names(self.text), _subject(folded)
        self.values, self.terms = _values(folded), terms(self.header or self.text)
        self.date = _effective(folded)


def _names(text):
    """Capitalised names, without a sentence opener. CJK names are found through the subject instead."""
    found = []
    for match in _NAME.finditer(text):
        words = match.group().split()
        while words and words[0] in _NOT_NAMES:
            words.pop(0)
        if words and not (match.start() == 0 and len(words) == 1 and len(match.group().split()) == 1):
            found.append(" ".join(words))
    return found + [m["label"] for m in mentions(text) if m["kind"] == "title"]


def _subject(text):
    """The noun phrase a Chinese, Japanese or Korean sentence starts with, or an empty string."""
    if not _CJK.search(text):
        return ""
    match = _SUBJECT.match(_LEAD.sub("", text))
    subject = match.group(1).strip() if match else ""
    return subject if 2 <= len(subject) <= 24 else ""


def _effective(text):
    """The day a dated rule starts to apply, or None."""
    if not _EFFECTIVE.search(text):
        return None
    try:
        if match := _DATE.search(text):
            return date(*map(int, match.groups()))
        if match := _DATE_EN.search(text):
            day, month, other, late, year = match.groups()
            return date(int(year), _MONTHS.index((month or other).lower()) + 1, int(day or late))
    except ValueError:
        pass
    return None


def _target(text, found):
    """Of several properties, the one the question ends on in Chinese, Japanese and Korean, or starts with in English."""
    if len(found) < 2:
        return set(found)
    places = {n: [m.start() for m in _ATTRIBUTES[n].finditer(text)] for n in found}
    pick = max(max(p) for p in places.values()) if _CJK.search(text) else min(min(p) for p in places.values())
    return {n for n, p in places.items() if pick in p}


def understand(text):
    folded = fold(text)
    head = next((m.group(1) for p in _HEAD if (m := p.search(folded))), "")
    head = re.sub(r"公司|单位|需要|可以|能|会社|業者|회사|업체|company|firm|person", "", head, flags=re.I).strip()
    kind = next((name for name, pattern in _KINDS if pattern.search(folded)), "")
    if kind == "person" and head and not re.match(r"who|which", folded.strip(), re.I) and not dict(_KINDS)["person"].search(head) and not _CJK.search(folded):
        kind = next((name for name, pattern in _KINDS if name != "person" and pattern.search(head)), "")
    counter = next((a or b for a, b in _COUNTER.findall(folded) if (a or b).casefold() not in _VAGUE), "").casefold()
    year = re.search(r"(?<![\d-])((?:19|20)\d{2})(?![\d-])", folded)
    asked_day = _DATE.search(folded)
    try:
        when = date(*map(int, asked_day.groups())) if asked_day else date(int(year.group(1)), 12, 31) if year else None
    except ValueError:
        when = None
    need = Need(text=text, codes=codes(text), names=_names(text), attributes=attributes(text), kind=kind, counter=counter,
                qualifiers={n for n, p in _QUALIFIERS.items() if n != "period" and p.search(folded)}, when=when)
    subject = {t for name in need.names for t in terms(name)} | {t for c in need.codes for t in terms("-".join(c))}
    # "the lamp LT-8" and "the Orchid plan": the word beside a code or name only says what kind of thing it is.
    for name in [*("-".join(c) for c in need.codes), *need.names]:
        for match in re.finditer(rf"([^\W\d_]+)?\s?{re.escape(name)}(?:\s([a-z]+))?", folded, re.I):
            subject |= {t for word in match.groups() if word and word.casefold() not in _FILLER and not attributes(word) for t in terms(word)}
    need.asked = {t for t in key_terms(text) - subject - _FILLER if not t.isdigit()}
    need.head = {t for t in key_terms(head) - _FILLER if not t.isdigit()} if head else set()
    need.head_text = head if _CJK.search(head) else ""
    need.target = _target(folded, need.attributes)
    plain = re.sub(_KIND_WORDS.get(kind, "$^"), " ", folded, flags=re.I)
    if kind and _CJK.search(folded):
        plain = dict(_KINDS)[kind].sub(" ", plain)
    for pattern in (*(_ATTRIBUTES[n] for n in need.attributes), *_QUALIFIERS.values()):
        plain = pattern.sub(" ", plain)
    need.unexplained = {t for t in key_terms(plain) - subject - _FILLER if not re.fullmatch(r"\d+|[ぁ-ゖ]+|[^a-z]", t)}
    return need


def statements(rows):
    """Sentences and table cells of these passages. Instruction-like sentences are left out."""
    found = []
    for row in rows:
        cells = table_cells(row)
        unsure = ((row.get("chunk_metadata") or {}).get("source") or {}).get("doubtful") or ()
        for text, header, label, doubtful in cells or [(t, "", "", any(w in t for w in unsure)) for t in (" ".join(s.split()) for s in sentences(row["text"]))]:
            if len(text) <= 600 and not suspicious(text):
                found.append(Statement(text, row, header, label, doubtful))
        if len(found) >= MAX_STATEMENTS:
            break
    return found[:MAX_STATEMENTS]


def table_cells(row):
    """One readable line per cell, "row label — column: value", or None when this is not a table row."""
    source = (row.get("chunk_metadata") or {}).get("source") or {}
    headers, values = source.get("headers"), source.get("cells")
    if not headers or not values:
        return None
    unsure = set(source.get("doubtful_cells") or ())
    pairs = [(h, v, i in unsure) for i, (h, v) in enumerate(zip(headers, values)) if h and v]
    if len(pairs) < 2:
        return None
    label = str(pairs[0][1])
    other = str(pairs[1][1]) if not _NUMBER.search(str(pairs[1][1])) else ""
    name = f"{label} ({other})" if other and len(pairs) > 2 else label
    return [(f"{name if v != other else label} — {h}: {v}", str(h), f"{label} {other}".strip(), doubt or pairs[0][2]) for h, v, doubt in pairs[1:]]


def _about(need, s):
    """Whether this statement is about what the question is about."""
    if need.codes:
        return need.codes <= s.codes if not s.header else bool(need.codes & s.codes)
    if s.header:
        return any(len(part) >= 2 and part.casefold() in fold(need.text).casefold() for part in s.label.split() if not part.isdigit())
    if need.names:
        return all(n.casefold() in s.folded.casefold() for n in need.names)
    if s.subject:
        return s.subject.casefold() in fold(need.text).casefold()
    if not s.names:
        return True
    # No name in the question: what comes before the first name has to be what the question is about.
    lead = terms(s.folded[:s.folded.casefold().find(s.names[0].casefold())])
    return bool(lead) and len(lead & terms(need.text)) >= .6 * len(lead)


def _counted(need, s):
    """Whether the thing the question counts, or asks "which" of, is what the statement gives."""
    if not need.counter:
        return False
    if s.header:
        return need.counter.rstrip("s") in s.header.casefold()
    return bool(re.search(rf"\d\s?{re.escape(need.counter)}" if _CJK.search(need.counter) else rf"\b{re.escape(need.counter.rstrip('s'))}", s.folded.casefold()))


def _kind_fits(need, s):
    kind, text = need.kind, s.folded
    if need.counter and kind in ("number", "") and not _counted(need, s):
        return False
    if s.header:
        if kind in _COLUMN_UNITS:
            return bool(re.search(_COLUMN_UNITS[kind], s.header, re.I))
        return kind != "person" or not _NUMBER.search(s.text.rsplit(": ", 1)[-1])
    if kind == "place":
        # In Japanese "where" also asks which company.
        return bool("どこ" in need.text and need.target & s.attributes) or bool(re.search(r"\b(?:in|at|on|from|near|to)\b|位于|在|号|楼|にあり|室|階|で|에\s?있|에서|호|층", text))
    if kind == "speed":
        return bool(_SPEED.search(text))
    if kind in ("money", "mass", "length"):
        return kind in s.values
    if kind == "time":
        return bool({"time", "clock"} & s.values.keys())
    if kind == "clock":
        return bool(re.search(r"\d\s?(?:[ap]\.?m|:\d\d|点|时|時|시(?!간))|\b(?:nine|ten|noon|midnight|o'clock)\b|[一二三四五六七八九十]点|[一二三四五六七八九十]時|시에", text, re.I))
    if kind == "number":
        bare = re.sub(r"[A-Za-z]{1,12}-\d+", " ", _DATE_EN.sub(" ", _DATE.sub(" ", text)))
        return bool(_NUMBER.search(bare))
    return True


def _fits(need, s, similarity, done=frozenset(), settled=frozenset()):
    """How well the statement states the asked property: 0 rejects it.

    done and settled: words and properties that earlier statements of a link already cover.
    """
    if not _kind_fits(need, s):
        return 0.0
    mine = {n for n, p in _QUALIFIERS.items() if n != "period" and p.search(s.folded)}
    if need.qualifiers and mine and not need.qualifiers & mine:
        return 0.0
    target = need.target - settled
    known = target & s.attributes
    if target and not known:
        return 0.0
    asked = need.asked - done
    shared = len(asked & s.terms) / len(asked) if asked else 0.0
    left = {t for t in need.unexplained if t not in done}
    explained = not left or bool(_stems(left) & _stems(s.terms))
    if known:
        # "What does repairing X cost?" is not answered by the price of X.
        return 1 + shared + similarity if explained else 0.0
    head = need.head if not need.head & done else set()  # Named by the first half of a link already.
    if head and not head & s.terms and not (need.head_text and need.head_text in fold(s.header or s.text)):
        return 0.0  # Meaning similarity is high for any fact about the same thing, so it cannot decide this.
    if shared >= SAME or s.header and shared > 0 or _counted(need, s) or head and head <= s.terms:
        return .8 + shared + similarity
    if s.attributes - settled and not s.attributes & _IMPLIED.get(need.kind, set()):
        return 0.0  # It states a known property that was not asked for.
    if need.kind in _KIND_WORDS and need.kind != "number" and explained and (similarity >= CLOSE or need.kind == "place" and not left):
        return similarity
    return 0.0


def _value(s):
    """Something comparable, to see whether two statements give the same answer."""
    if s.header:
        return s.text.rsplit(": ", 1)[-1].casefold().replace(",", "")
    values = {k: v[:2] if k == "money" else v[0].normalize() for k, v in s.values.items() if k != "date"}
    return repr(sorted(values.items())) if values else " ".join(sorted(s.terms))


def _settle(need, found):
    """One answer, an older and a newer version, or a disagreement. found: [(score, statement)], best first."""
    best = found[0]
    rivals = [f for f in found if f[0] >= best[0] - MARGIN * 5 or f[1].attributes & best[1].attributes]
    different, seen = [], {_value(best[1])}
    for score, s in rivals[1:]:
        if s.header or best[1].header:
            # A cell agrees with a sentence that writes the same number; two cells are compared in the same column only.
            other, cell = (s, best[1]) if best[1].header else (best[1], s)
            same = _value(cell) in re.findall(r"[\d.]+", other.folded.replace(",", "")) or not other.header and not _NUMBER.search(_value(cell))
            comparable = other.header == cell.header if other.header else not same and bool(other.values)
        else:
            comparable = bool(s.values.keys() & best[1].values.keys())
        if _value(s) not in seen and comparable:
            seen.add(_value(s))
            different.append(s)
    if not different:
        return dict(status="direct", use=[best[1]], older=[])
    group = [best[1], *different]
    if all(s.date for s in group) and len({s.date for s in group}) == len(group):
        limit = need.when or date.today()
        group.sort(key=lambda s: s.date, reverse=True)
        valid = [s for s in group if s.date <= limit]
        if valid:
            return dict(status="direct", use=valid[:1], older=[] if need.when else valid[1:])
    return dict(status="contradiction", use=group[:3], older=[])


def _join(need, first, second):
    """The name that connects two statements: new in the first one, and what the second one is about."""
    asked = fold(need.text).casefold()
    if second.subject:
        name = second.subject
        while name and name not in first.folded:
            name = name.rpartition(" ")[0]    # "X products" is about X when X is what the first statement names.
        return name if len(name) >= 2 and name.casefold() not in asked and name != first.subject else ""
    # Only what the statement starts with is what it is about.
    named = [*second.names[:1], *("-".join(c) for c in second.codes)]
    if not named:
        return ""
    name = min(named, key=lambda n: second.folded.casefold().find(n.casefold()) % 10_000)
    return name if name.casefold() in first.folded.casefold() and name.casefold() not in asked else ""


def _stems(values):
    return {t[:4] if t.isascii() else t for t in values if len(t) >= 4 or not t.isascii()}


def _asks_for(need, s):
    """Whether the question mentions the relation this statement describes, such as its supplier."""
    if (need.attributes - need.target or need.attributes) & s.attributes or _IDENTITY.search(s.folded):
        return True
    subject = terms(s.subject) if s.subject else set()
    return bool(_stems(need.asked) & _stems(s.terms - subject))


def resolve(need, pool, similar, expand=lambda text: []):
    """Answer one need from these statements.

    similar(text, statements) -> list of similarities. expand(text) -> further
    authorized passages related to a statement, for the second half of a link.
    """
    if not pool:
        return dict(status="subject_missing", use=[], older=[])
    about = [s for s in pool if _about(need, s)]
    if not about:
        known = any(need.codes & s.codes or any(n.casefold() in s.folded.casefold() for n in need.names) for s in pool)
        return dict(status="attribute_missing" if known or not (need.codes or need.names) else "subject_missing", use=[], older=[])
    scores = similar(need.text, about)
    direct = sorted(((f, s) for s, x in zip(about, scores) if (f := _fits(need, s, x))), key=lambda f: -f[0])
    if direct:
        sure = [d for d in direct if not d[1].doubtful]
        return _settle(need, sure) if sure else dict(status="uncertain", use=[], older=[])
    # A link: each further statement is about a thing the one before names for the first time.
    join = lambda last, options: [(s, name) for s in options if s.text != last.text and not s.header and not s.doubtful and (name := _join(need, last, s))]
    paths = [([s], []) for s in about if not s.header and not s.doubtful and _asks_for(need, s)]
    partial, chains = bool(paths), []
    for _ in range(MAX_LINKS):
        longer = []
        for path, names in paths:
            linked = join(path[-1], pool) or join(path[-1], statements(expand(path[-1].text)))
            done, settled = set().union(*(s.terms for s in path)), set().union(*(s.attributes for s in path))
            for (s, name), x in zip(linked, similar(need.text, [s for s, _ in linked]) if linked else ()):
                if s in path or name in names:
                    continue
                if fit := _fits(need, s, x, done, settled):
                    chains.append((fit, path, s, [*names, name]))
                elif _asks_for(need, s):
                    longer.append(([*path, s], [*names, name]))
        if chains or not longer:
            break
        paths = longer[:20]
    if not chains:
        return dict(status="broken_link" if partial else "attribute_missing", use=[], older=[])
    chains.sort(key=lambda c: -c[0])
    if len({tuple(c[3]) for c in chains}) > 1:
        return dict(status="ambiguous", use=[], older=[])
    settled = _settle(need, [(c[0], c[2]) for c in chains])
    return dict(settled, status="linked" if settled["status"] == "direct" else settled["status"], use=settled["use"],
                through=chains[0][1], links=chains[0][3])
