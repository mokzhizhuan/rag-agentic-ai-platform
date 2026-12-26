"""Finds the source statement that answers a question, without a language model.

Every part of a question becomes a need: what it is about, which property is asked, and
what kind of value would answer it. A statement (a sentence or one table cell) is
accepted only when all three fit. Words of the question that the statement does not
repeat must mean the same as what it says; that is measured on those words alone,
because whole sentences about one thing always look alike. A linked question needs one
statement per step, each about the thing the one before names for the first time.
Everything returned is copied from a source.
"""
import re
from dataclasses import dataclass, field
from datetime import date

from .conflicts import _DATE, _DATE_EN, _MONTHS, _values
from .entity_extraction import _OPENERS, mentions
from .evidence_text import _ATTRIBUTES, _QUALIFIERS, _QUESTION, attributes, codes, fold, sentences, terms
from .governance import suspicious

TYPED = .70          # Enough when only this kind of value was asked for, except for people, whose roles all look alike.
BRIDGE = .76         # Similarity at which different wording counts as the same property. Checked on word pairs in four languages.
RELATED = .55        # Enough when the statement also repeats part of the asked property and gives the asked kind of value.
MARGIN = .05         # Another statement this close is a rival, not a worse match.
MAX_LINKS = 2        # Connections followed: at most three statements in a chain.
MAX_STATEMENTS = 400

_CJK = re.compile(r"[一-鿿ぁ-ヿ가-힣]")
_NUMBER = re.compile(r"\d")
_ONE_CODE = r"(?<![A-Za-z0-9-])[A-Za-z]{1,12}-\d+(?![A-Za-z0-9])"
_CLASS = re.compile(rf"((?:(?![的是为由在])[一-鿿ァ-ヿ]){{1,10}}|[가-힣]{{1,8}}\s)?{_ONE_CODE}(号)?")
# What kind of value answers the question. The first match wins.
_KINDS = {kind: re.compile(pattern, re.I) for kind, pattern in (
    ("clock", r"\bwhat time\b|\bat what hour\b|几点|何時(?!間)|몇\s?시(?!간)"),
    ("date", r"\bwhen\b|\b(?:which|what) (?:year|month|day|date)\b|什么时候|何时|几月|几号|哪一?年|星期几|周几|いつ|何月|何年(?!間)|何曜日|언제|몇\s?월|몇\s?년도|무슨 요일"),
    ("age", r"\bhow old\b|多大(?:年纪|岁数|了)?[？?]?$|几岁|何歳|몇\s?살|나이"),
    ("temperature", r"\bhow (?:cold|hot|warm)\b|多冷|多热|几度|何度|몇\s?도"),
    ("time", r"\bhow (?:long|quickly|soon|early|late|often|frequently)\b(?!.{0,20}\b(?:km|kilomet|met(?:er|re)|miles?)\b)|\bhow many (?:seconds|minutes|hours|days|weeks|months)\b"
             r"|多久|多长时间|几(?:天|日|小时|分钟|周|个月|年)|(?:どの|どれ)くらいで(?!す)|(?:どの|どれ)くらいの(?:間|期間|頻度)|何(?:日|時間|分|週間|か月|ヶ月|年)間?"
             r"|얼마나\s?(?:빨리|오래|걸\S*|자주)|며칠|몇\s?(?:시간|분|일|주|개월|년)"),
    ("speed", r"\bhow fast\b|\bspeed\b|速度|多快|速さ|속도"),
    ("mass", r"\bhow heavy\b|\bweigh\w*\b|多重|重量|重さ|무게|중량"),
    ("length", r"\bhow (?:far|tall|wide|deep|high)\b|\bhow many (?:kilomet|met)\w+\b|多远|多高"),
    ("money", r"\bhow much\b.{0,60}\b(?:pay|costs?|charged?|price|fee)\b|\b(?:pay|costs?|price|fee|fare|rent)\b|多少钱|价格|费用|[费費]是多少|花.{0,6}钱"
              r"|いくら|料金|価格|値段|얼마.{0,8}(?:내|냅|지불|듭|드나)|돈이?\s?얼마|가격|요금(?!제)|비용|료는|비는\s?얼마"),
    ("people", r"\bhow many (?:people|persons)\b|(?:几|多少)(?:个|名|位)?人|何(?:人|名)|몇\s?(?:명|분(?=이|을|까지))"),
    ("person", r"\bwho(?:se|m)?\b|谁|哪位|誰|누구|누가"),
    ("place", r"\bwhere\b|哪里|哪儿|在哪|どこ|어디"),
    ("number", r"\bhow (?:many|much)\b|多少|几|いくつ|何|どのくらい|どれ(?:だけ|くらい)|얼마|몇"),
)}
_DURATION = r"\b(?:s|sec|seconds?|min|minutes?|h|hrs?|hours?|days?|weeks?|months?|years?)\b"
_KIND_IN_TEXT = {
    "clock": r"\d\s?(?:[ap]\.?m\b|:\d\d|点|时|時(?!間)|시(?!간))|\b(?:nine|ten|noon|midnight|o'clock)\b|[一二三四五六七八九十]点|[一二三四五六七八九十]時(?!間)|시에",
    "date": r"\b(?:" + "|".join(_MONTHS) + r"|(?:mon|tues|wednes|thurs|fri|satur|sun)days?)\b|(?<!\d)(?:19|20)\d{2}(?!\d)|\d\s?[月월日일号]|星期.|周[一二三四五六日]|.曜日|요일|:\d\d|\d\s?(?:[ap]m\b|点|時(?!間)|시(?!간))",
    "age": r"\d\s?(?:岁|歳|살)|\byears old\b|\baged? \d",
    "temperature": r"\d\s?(?:°|℃|度|도)|degrees",
    "people": r"\d[\d,]*\s?(?:人|名|位|명|people|persons?|passengers?|guests?|pupils?|students?|visitors?|employees|seats?)\b|\d[\d,]*\s?(?:人|名|位|명)",
    "speed": r"\d\s*(?:knots?|km/h|kph|mph|m/s|节|公里/小时|ノット|노트)|시속",
    "place": r"\b(?:in|at|on|from|near|to)\b|位于|在|号|楼|にあり|室|階|で|에\s?있|에서|호|층",
}
_COLUMNS = {   # What a table column is called when it holds this kind of value.
    "time": _DURATION + r"|time|秒|分|小时|時間|天|日|周|週|月|年|시간|분|초|일|주|개월|년|기간", "clock": r"time|opens?|closes?|时间|時刻|時間|시각|시간",
    "speed": r"km/h|mph|knots?|m/s|speed|速|속도", "date": r"date|day|month|year|日期|日付|年|月|日|날짜|월|일",
    "money": r"SGD|USD|EUR|JPY|KRW|CNY|GBP|[$€£¥₩]|price|cost|fee|rent|元|円|원|价|費|费|料|価格|가격|요금|료|비용",
    "mass": r"\b(?:g|kg|lb|t)\b|weight|重|무게|중량|公斤|キロ", "length": r"\b(?:mm|cm|m|km)\b|length|distance|range|height|width|距离|距離|米|公里|거리|길이|높이",
    "temperature": r"°|℃|temperature|温度|온도", "people": r"people|capacity|persons|人数|定員|정원|容纳|인원", "age": r"\bage\b|年龄|年齢|나이",
}
_AMOUNT = re.compile(r"\b(?:quantity|qty|count|stock|amount)\b|数量|個数|在庫|库存|수량|재고", re.I)
_COUNTER = re.compile(r"(?:几|何|몇\s?)([^\W\d_ぁ-ゖ])|\b(?:which|what|how many) ([a-z]{3,})\b", re.I)
_VAGUE = frozenset("个個つ개번명 kind type sort is are was does do did the much many company firm person people time else".split()) | set("个個つ개번명")
_NAME = re.compile(r"(?<![A-Za-z0-9-])[A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+)*(?![A-Za-z0-9])")
_NOT_NAMES = _OPENERS | {m.capitalize() for m in _MONTHS} | {"Mr", "Mrs", "Ms", "Dr", "Since", "Until", "Also", "Only", "Once"}
# Words that carry no property of their own.
_PLAIN = frozenset("""a an the is are was were be been being do does did can could should will would may might must of for to in on at by from with and or as it its this that these those there please
tell me about i we you my our your what which who whom whose when where why how much many long often soon quickly early late fast heavy far cold hot warm old take takes took get gets have has had need needs
company companies firm use uses using each every per one ones inside into out any some current currently now if so than then just""".split())
_NEUTRAL = {  # Words that only repeat which kind of value is wanted.
    "money": r"\b(?:pay\w*|cost\w*|spend\w*|buy\w*|purchase\w*|price\w*|charged?|money)\b|买|购|花|交|付|钱|要|買う?|払\w*|必要|だと|사려면|내나요|내야|돈이?|필요\w*|쓰면|\b(?:month|year|day)\b|[每毎][月年天日]|一天|매[달월년일]",
    "time": r"\btime\b|以内|이내|within|需要|时间|かかり\w*|時間|걸\w+|시간", "speed": r"\b(?:go|run|travel|move)\b|走る?|出|でき\w*", "date": r"\b(?:year|month|day|date)\b",
    "temperature": r"\btemperature\b|温度|온도", "length": r"\b(?:kilomet\w*|met(?:er|re)s?|long|tall|wide|deep|high|far)\b|长|高|远|宽|長さ|高さ|길이|높이",
    "people": r"\b(?:people|persons?)\b|人|名|명",
}
_IMPLIED = {"money": {"price"}, "mass": {"weight"}, "person": {"person", "maker", "supplier"}, "temperature": {"temperature"}, "people": {"capacity"}}
_EFFECTIVE = re.compile(r"\b(?:from|since|as of|effective|valid|dated|version|revised|updated|policy|rules?|regulation)\b|自.{0,16}起|起|生效|版|规定|から|以降|付|規定|改定|改訂|부터|시행|규정|개정", re.I)
# Says that two names mean the same thing, which connects them whatever was asked.
_IDENTITY = re.compile(r"\b(?:is|are) (?:model|type|also called|known as)\b|型号[是为]|型番は|又称|别名|別名|モデル名?は|모델명?은", re.I)
_LEAD = re.compile(  # A leading date or condition is not the subject.
    r"^(?:自|从|根据|按照)?[^，,、。：:]{0,24}?\d[^，,、。：:]{0,16}(?:起|以来|以降|から|부터|规定|規則では|規定では|규정(?:에 따르면)?|따르면)[：:，,、\s]*")
_SUBJECT = re.compile(r"^(.+?)(?:的|由|位于|共?有|包含|是|为|在|每|会|最多|最少|可|能|需|须|保持|营业|の|には|では|は|が|(?<=[가-힣A-Za-z0-9])(?:에서는|에는|은|는|이|가|의|에)(?=\s))")
_PARTICLES = re.compile(r"(?<=[가-힣A-Za-z0-9])(?:에서는|에서|에는|으로|은|는|이|가|을|를|의|와|과|에|로)(?=\s|[?？.。]|$)|[はがをのにでとも](?=[^ぁ-ゖ]|$)|[的了吗呢里在是从]")
_ENDING = re.compile(r"(?:ています|ていますか|されます|します|ましたか|ますか|です(?:か|ね)?|합니다|합니까|습니다|습니까|입니다|입니까|됩니다|됩니까|나요|까)\W*$")


@dataclass
class Need:
    text: str
    codes: set
    names: list
    attributes: set
    kind: str
    counter: str
    qualifiers: set
    when: object = None
    target: set = field(default_factory=set)      # The property to answer; other properties describe a link.
    rest: str = ""                                # The question without its subject and the words for the kind of value.


@dataclass
class Statement:
    text: str
    row: dict
    header: str = ""
    label: str = ""
    doubtful: bool = False    # Text recognition was not sure of it.

    def __post_init__(self):
        self.folded, self.codes = fold(self.text), codes(self.text)
        # In "the delivery truck Marigold" the words before the name say what it is, not what is stated about it.
        self.attributes = attributes(self.header or re.sub(r"\b[Tt]he (?:[a-z]+ ){1,3}(?=[A-Z][a-z])", " ", self.text))
        self.names, self.subject = _names(self.text), _subject(self.folded)
        self.values, self.terms, self.date = _values(self.folded), terms(self.header or self.text), _effective(self.folded)


def _names(text):
    """Capitalised or quoted names, without a sentence opener. Other CJK names are found through the subject."""
    found = []
    for match in _NAME.finditer(text):
        words = match.group().split()
        while words and words[0] in _NOT_NAMES:
            words.pop(0)
        if words and not (match.start() == 0 and len(words) == 1 and len(match.group().split()) == 1):
            found.append(" ".join(words))
    return found + [m["label"] for m in mentions(text) if m["kind"] == "title"]


def _subject(text):
    """What a Chinese, Japanese or Korean sentence starts with, or an empty string."""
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


def _head_kind(text):
    """"What is the phone number of the person who ..." asks for the number, not for the person."""
    match = re.search(r"\bwhat(?:'s| is| are| was| were)\s+(?:the\s+)?((?:[\w-]+ ){0,3}?[\w-]+)\s+(?:of|for|in|on|at|that|which|from)\b", text, re.I)
    return next((k for k, p in _KINDS.items() if k != "person" and p.search(match.group(1))), "") if match else None


def understand(text):
    folded = fold(text)
    kind = next((name for name, pattern in _KINDS.items() if pattern.search(folded)), "")
    if kind == "person" and (head := _head_kind(folded)) is not None:
        kind = head
    counter = next((a or b for a, b in _COUNTER.findall(folded) if (a or b).casefold() not in _VAGUE), "").casefold()
    year, day = re.search(r"(?<![\d-])((?:19|20)\d{2})(?![\d-])", folded), _DATE.search(folded)
    try:
        when = date(*map(int, day.groups())) if day else date(int(year.group(1)), 12, 31) if year else None
    except ValueError:
        when = None
    need = Need(text=text, codes=codes(text), names=_names(text), attributes=attributes(text), kind=kind, counter=counter,
                qualifiers={n for n, p in _QUALIFIERS.items() if n != "period" and p.search(folded)}, when=when)
    need.target = _target(folded, need.attributes)
    rest = folded
    for name in need.names:
        # In "the Orchid plan" and "the truck Marigold" the word beside the name only says what kind of thing it is.
        rest = re.sub(rf"\bthe {re.escape(name)} [a-z]+\b|\bthe [a-z]+ {re.escape(name)}\b|{re.escape(name)}", " ", rest, flags=re.I)
    rest = _without_codes(rest)
    if kind:
        rest = _KINDS[kind].sub(" ", rest) if _CJK.search(folded) else rest
        rest = re.sub(_NEUTRAL.get(kind, "$^"), " ", rest, flags=re.I)
    need.rest = rest
    if kind == "number" and not need.attributes and (re.search(r"\bhow much (?:is|are|was|were)\b(?!.*\bof\b)", folded, re.I) or "얼마" in folded and len(_words(rest).split()) <= 1):
        need.kind = "money"  # "How much is a bracket?" asks for its price, not for how many there are.
    return need


_VALUE = re.compile(r"\S*\d\S*[가-힣]\S*(?=\s|$)|\d[\d,.]*\s?(?:分钟|小时|个月|公斤|公里|新元|グラム|キログラム|リットル|時間|か月|ヶ月|[GMKT]B|kg|km|cm|mm|[元円日天周週月年分秒时時点升米本枚台名人度%回巻個个])?以?内?")


# Asks for an explanation rather than one fact. Only these are worth a language model when no statement fits.
_OPEN = re.compile(r"\bhow (?:do|does|did|can|should|to|is|are)\b|\bwhy\b|\bwhat (?:does|do|did|happens|should)\b|\b(?:explain|describe|summari[sz]e|overview|tell me about|say about|steps?|compare|differences?)\b"
                   r"|如何|怎么|怎样|为什么|说明|概述|总结|介绍|步骤|区别|どうやって|どのよう|なぜ|説明|概要|手順|まとめて|違い|어떻게|왜|설명|요약|절차|차이", re.I)


def is_open(question):
    folded = fold(question)
    return bool(_OPEN.search(folded)) and not any(p.search(folded) for p in _KINDS.values())


def _without_codes(text):
    """Remove codes together with the word that says what kind of thing they are, unless that word names a property."""
    def keep(match):
        word = (match.group(1) or "").strip()
        return " " + " ".join(m.group() for n in attributes(word) for m in _ATTRIBUTES[n].finditer(word)) + " "
    text = re.sub(rf"\b([a-z]+) (?={_ONE_CODE})", lambda m: " " if m.group(1).casefold() not in _PLAIN and not attributes(m.group(1)) else m.group(), text, flags=re.I)
    return _CLASS.sub(keep, text)


def _words(text):
    """Content words only, as one phrase, without values and their units."""
    if _CJK.search(text):
        text = _ENDING.sub(" ", _QUESTION.sub(" ", _VALUE.sub(" ", text)))
        text = re.sub(r"[「」『』《》]|\d[\d,.]*|里面|其中|公司|企业|会社|企業|회사|업체|产品|製品|商品|제품|상품|其(?=[一-鿿])", " ", text)
        text = _PARTICLES.sub(" ", text).translate(str.maketrans("，。？！、；：,.?!;:（）()", " " * 17))
        # Single characters and pure hiragana are grammar here, not content.
        return " ".join(w for w in text.split() if len(w) > 1 and not re.fullmatch(r"[ぁ-ゖ]+|있\S*|없\S*", w))
    text = re.sub(r"\d[\d,.]*\s?(?:[a-z]{1,3}\b|%|°)?", " ", text.casefold())
    return " ".join(w for w in re.findall(r"[a-z][a-z'-]*", text) if w not in _PLAIN and w not in _MONTHS and len(w) > 1)


def _stem(word):
    word = re.sub(r"ies$", "y", word)
    word = re.sub(r"(?<=[a-z]{3})(?:ings?|ed|es|s|ly|ers?|ors?)$", "", word)
    return word[:5]


def _remainder(asked, stated):
    """What each side says that the other does not: (question words, statement words)."""
    if not _CJK.search(asked + stated):
        a, b = asked.split(), stated.split()
        left, right = {_stem(w) for w in a}, {_stem(w) for w in b}
        return " ".join(w for w in a if _stem(w) not in right), " ".join(w for w in b if _stem(w) not in left)
    for size in range(min(len(asked), len(stated), 24), 1, -1):
        start = 0
        while start + size <= len(asked):
            part = asked[start:start + size]
            if " " not in part and _CJK.search(part) and part in stated:
                asked, stated = asked.replace(part, " "), stated.replace(part, " ")
            start += 1
    return tuple(" ".join(w for w in text.split() if len(w) > 1 or not _CJK.search(w)) for text in (asked, stated))


def statements(rows):
    """Sentences and table cells of these passages. Instruction-like sentences are left out."""
    found = []
    for row in rows:
        source = (row.get("chunk_metadata") or {}).get("source") or {}
        unsure = source.get("doubtful") or ()
        for text, header, label, doubtful in table_cells(source) or [(t, "", "", any(w in t for w in unsure)) for t in (" ".join(s.split()) for s in sentences(row["text"]))]:
            if len(text) <= 600 and not suspicious(text):
                found.append(Statement(text, row, header, label, doubtful))
        if len(found) >= MAX_STATEMENTS:
            break
    return found[:MAX_STATEMENTS]


def table_cells(source):
    """One readable line per cell, "row label — column: value", or None when this is not a table row."""
    headers, values = source.get("headers"), source.get("cells")
    if not headers or not values:
        return None
    unsure = set(source.get("doubtful_cells") or ())
    pairs = [(str(h), str(v), i in unsure) for i, (h, v) in enumerate(zip(headers, values)) if h and v]
    if len(pairs) < 2:
        return None
    label = pairs[0][1]
    other = pairs[1][1] if not _NUMBER.search(pairs[1][1]) and len(pairs) > 2 else ""
    return [(f"{label} ({other}) — {h}: {v}" if other and v != other else f"{label} — {h}: {v}", h, f"{label}\n{other}".strip(), doubt or pairs[0][2])
            for h, v, doubt in pairs[1:]]


_GRAMMAR = re.compile(r"[的在是有由能可最需几哪谁多应要会每はがをのにでとも?？、，。,]|(?:에|은|는|이|가|을|를|의|와|과)(?=\s)")


def _same_thing(subject, question):
    """Whether a CJK subject is what the question names. "货车金盏花" may be asked as "金盏花", but not as another "货车"."""
    subject, question = subject.casefold(), question.casefold()
    if subject in question:
        return True
    for size in range(len(subject) - 1, 1, -1):
        for start in range(len(subject) - size + 1):
            part, at = subject[start:start + size], question.find(subject[start:start + size])
            if at < 0 or size * 2 < len(subject):
                continue
            before, after = question[:at].rstrip(), question[at + size:].lstrip()
            # Where the subject says more, the question must not say something else instead.
            if (start == 0 or not before or not re.search(r"[一-鿿ぁ-ヿ가-힣A-Za-z0-9]$", before) or re.search(r"[のはがをにでともや]$", before)) and (
                    start + size == len(subject) or not after or _GRAMMAR.match(after)):
                return True
    return False


def _about(need, s):
    """Whether this statement is about what the question is about."""
    question = fold(need.text).casefold()
    if need.codes:
        return bool(need.codes & s.codes) if s.header else need.codes <= s.codes
    if s.header:
        stems = {_stem(w) for w in re.findall(r"[a-z]+", question)}
        return any(len(part) >= 2 and not part.isdigit() and (
            part.casefold() in question if _CJK.search(part) else {_stem(w) for w in re.findall(r"[a-z]+", part.casefold())} <= stems and re.search("[a-z]", part, re.I))
                   for part in s.label.split("\n"))
    if need.names:
        return all(n.casefold() in s.folded.casefold() for n in need.names)
    if _CJK.search(s.folded):
        return bool(s.subject) and _same_thing(s.subject, fold(need.text))
    if not s.names:
        return True
    # No name in the question: what comes before the first name has to be what the question is about.
    lead = {_stem(w) for w in _words(s.folded[:s.folded.casefold().find(s.names[0].casefold())]).split()}
    asked = {_stem(w) for w in re.findall(r"[a-z]+", question)}
    return bool(lead) and len(lead & asked) >= .6 * len(lead)


def _counted(need, s):
    """Whether the thing the question counts, or asks "which" of, is what the statement gives."""
    if not need.counter:
        return False
    if s.header:
        return need.counter.rstrip("s") in s.header.casefold()
    return bool(re.search(rf"\d\s?{re.escape(need.counter)}" if _CJK.search(need.counter) else rf"\b{re.escape(need.counter.rstrip('s'))}", s.folded.casefold()))


def _kind_fits(need, s):
    kind = need.kind
    if s.header:
        value = s.text.rsplit(": ", 1)[-1]
        if kind in _COLUMNS:
            return bool(re.search(_COLUMNS[kind], s.header, re.I))
        return not _NUMBER.search(value) if kind == "person" else bool(_NUMBER.search(value)) if kind == "number" and re.search(r"\bhow (?:many|much)\b|多少|いくつ|몇|얼마", need.text, re.I) else True
    if need.counter and kind in ("number", "") and not _counted(need, s):
        return False
    if kind == "place" and "どこ" in need.text and need.target & s.attributes:
        return True  # In Japanese "where" also asks which company.
    if kind in _KIND_IN_TEXT:
        return bool(re.search(_KIND_IN_TEXT[kind], s.folded, re.I))
    if kind in ("money", "mass", "length"):
        return kind in s.values
    if kind == "time":
        return bool({"time", "clock"} & s.values.keys())
    if kind == "person":  # A number is no person, unless the statement also names a role.
        return bool(s.attributes & _IMPLIED["person"]) or not _NUMBER.search(re.sub(_ONE_CODE, " ", s.folded))
    if kind == "number":
        return bool(_NUMBER.search(re.sub(r"[A-Za-z]{1,12}-\d+", " ", _DATE_EN.sub(" ", _DATE.sub(" ", s.folded)))))
    return True


def _said(s, kind=""):
    """What a statement says about its subject, without the person it names when a person is asked for."""
    if s.header:
        return re.sub(r"[（(][^（）()]{1,12}[）)]", " ", s.header)
    said = s.folded
    if kind == "person" and (match := re.match(r"(.+?)(?:は|是|(?<=[가-힣])[은는](?=\s))", said[len(s.subject):])):
        return _without_codes(match.group(1))
    for name in [*s.names, s.subject]:
        said = re.sub(re.escape(name), " ", said, flags=re.I) if name else said
    return _without_codes(said)


def _judge(need, found, similar, path=()):
    """[(score, statement)] for the statements that state the asked property, best first."""
    settled = set().union(*(s.attributes for s in path)) if path else set()
    accepted, open_pairs = [], []
    for s in found:
        mine = {n for n, p in _QUALIFIERS.items() if n != "period" and p.search(s.folded)}
        if not _kind_fits(need, s) or need.qualifiers and mine and not need.qualifiers & mine:
            continue
        target = need.target - settled
        known = target & s.attributes
        if path and target and not known and not s.attributes - settled:
            target = set()  # The property may be worded differently here; its words still have to be matched below.
        if not known and (s.attributes - settled) and (target or need.kind and not s.attributes & _IMPLIED.get(need.kind, set())):
            stated_other = True  # It states a known property, and that is not the one asked for.
        else:
            stated_other = False
        asked = need.rest
        for name in need.attributes & (known | settled):
            asked = _ATTRIBUTES[name].sub(" ", asked)
        for pattern in _QUALIFIERS.values():
            asked = pattern.sub(" ", asked) if pattern.search(s.folded) else asked
        asked = _words(asked)
        for earlier in path:
            asked = _remainder(asked, _words(earlier.folded))[0]
        if s.header:
            asked = _remainder(asked, _words(s.label.replace("\n", " ").casefold()))[0]
        elif s.subject:
            asked = _remainder(asked, s.subject)[0]
        said = _words(_said(s, need.kind))
        left, right = _remainder(asked, said)
        left = _KINDS["number"].sub(" ", left).strip() if _CJK.search(left) else left
        if s.header and need.kind == "number" and _AMOUNT.search(s.header) and not need.target:
            accepted.append((2.0, s))
        elif stated_other and (left or not _counted(need, s)):
            continue
        elif not left or left.casefold() == need.counter and _counted(need, s):
            # Every word is accounted for. A table column must also be named, because a row holds many values.
            if known or left != asked or (need.kind in _COLUMNS if s.header else need.kind or need.counter):
                accepted.append((3.0 if known else 2.0, s))
        else:
            opening = _words(s.folded[:min((s.folded.find(n) for n in s.names if n in s.folded), default=0)])
            repeats = (left != _remainder(asked, opening)[0] or _counted(need, s)) and bool(need.kind or need.counter)
            right = right or " ".join(_words(_said(p)) for p in path)
            if right:
                # In English every open word has to be matched, so one good match cannot carry an unrelated word.
                parts = left.split() if not _CJK.search(left) and len(left.split()) <= 3 else [left]
                foreign = bool(_CJK.search(left)) != bool(_CJK.search(right))  # Known words are only listed per language.
                # A row with one fitting column, whose name says nothing more, leaves little to confuse.
                alone = s.header and need.kind in _COLUMNS and len(right.split()) == 1 and sum(o.row is s.row and _kind_fits(need, o) for o in found) == 1
                least = RELATED if alone else TYPED if foreign and known else BRIDGE if known or target and not foreign else RELATED if repeats else TYPED if need.kind in _KIND_IN_TEXT or need.kind in ("money", "mass", "length", "time") else BRIDGE
                open_pairs.append((s, [(part, right) for part in parts], bool(known), least))
            elif repeats:
                accepted.append((1.5, s))  # The statement adds nothing but the value to what the question repeats.
    if open_pairs:
        scores = iter(similar([pair for _, pairs, _, _ in open_pairs for pair in pairs]))
        for s, pairs, known, least in open_pairs:
            closest = min(next(scores, 0.0) for _ in pairs)
            if closest >= least:
                accepted.append((1 + known + closest, s))
    return sorted(accepted, key=lambda a: -a[0])


def _value(s):
    """Something comparable, to see whether two statements give the same answer."""
    if s.header:
        return s.text.rsplit(": ", 1)[-1].casefold().replace(",", "")
    values = {k: v[:2] if k == "money" else v[0].normalize() for k, v in s.values.items() if k != "date"}
    return repr(sorted(values.items())) if values else " ".join(sorted(s.terms))


def _differ(a, b):
    """Whether two accepted statements give different values for the same thing."""
    if _value(a) == _value(b):
        return False
    if a.header and b.header:
        return a.header == b.header
    if a.header or b.header:
        cell, other = (a, b) if a.header else (b, a)
        return bool(other.values) and bool(_NUMBER.search(_value(cell))) and _value(cell) not in re.findall(r"[\d.]+", other.folded.replace(",", ""))
    if a.values.keys() & b.values.keys():
        return True
    # Other countable things: the same sentence with another number.
    strip = lambda s: re.sub(r"\d[\d,.]*", "#", s.folded)
    return strip(a) == strip(b)


def _settle(need, found):
    """One answer, an older and a newer version, or a disagreement. found: [(score, statement)], best first."""
    top, best = found[0]
    different, seen = [], {_value(best)}
    for score, s in found[1:]:
        if (score >= top - MARGIN or s.attributes & best.attributes) and _value(s) not in seen and _differ(best, s):
            seen.add(_value(s))
            different.append(s)
    if not different:
        return dict(status="direct", use=[best], older=[])
    group = [best, *different]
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
        return name if len(name) >= 2 and name.casefold() not in asked and name != first.subject and not (
            first.subject and name in first.subject) else ""
    # Only what the statement starts with is what it is about.
    named = [*second.names[:1], *("-".join(c) for c in second.codes)]
    if not named:
        return ""
    name = min(named, key=lambda n: second.folded.casefold().find(n.casefold()) % 10_000)
    return name if name.casefold() in first.folded.casefold() and name.casefold() not in asked else ""


def _asks_for(need, s):
    """Whether the question mentions the relation this statement describes, such as its supplier."""
    if (need.attributes - need.target or need.attributes) & s.attributes or _IDENTITY.search(s.folded):
        return True
    asked = _words(need.rest)
    return _remainder(asked, _words(_said(s)))[0] != asked


def subjects(question, pool):
    """Different things one question asks the same about, such as two rooms and their capacity."""
    folded = fold(question)
    named = ["-".join(c) for c in sorted(codes(question))] or _names(question)
    if len(named) < 2:
        found = {s.subject for s in pool if s.subject and s.subject.casefold() in folded.casefold()}
        named = [n for n in found if not any(n != other and n in other for other in found)]
    return sorted(named, key=lambda n: folded.casefold().find(n.casefold())) if 2 <= len(named) <= 4 else []


def resolve(need, pool, similar, expand=lambda text: []):
    """Answer one need from these statements.

    similar([(text, text)]) -> list of similarities. expand(text) -> further
    authorized passages related to a statement, for the next step of a link.
    """
    if not pool:
        return dict(status="subject_missing", use=[], older=[])
    about = [s for s in pool if _about(need, s)]
    if not about:
        known = any(need.codes & s.codes or any(n.casefold() in s.folded.casefold() for n in need.names) for s in pool)
        return dict(status="attribute_missing" if known or not (need.codes or need.names) else "subject_missing", use=[], older=[])
    found = dict(use=[], older=[], about=True)
    direct = _judge(need, about, similar)
    if direct:
        sure = [d for d in direct if not d[1].doubtful]
        return _settle(need, sure) if sure else dict(found, status="uncertain")
    # A link: each further statement is about a thing the one before names for the first time.
    join = lambda last, options: [(s, name) for s in options if s.text != last.text and not s.header and not s.doubtful and (name := _join(need, last, s))]
    paths = [([s], []) for s in about if not s.header and not s.doubtful and _asks_for(need, s)]
    partial, chains = bool(paths), []
    for _ in range(MAX_LINKS):
        longer = []
        for path, names in paths:
            linked = [(s, n) for s, n in join(path[-1], pool) or join(path[-1], statements(expand(path[-1].text))) if s not in path and n not in names]
            fits = {id(s): score for score, s in _judge(need, [s for s, _ in linked], similar, path)}
            for s, name in linked:
                if id(s) in fits:
                    chains.append((fits[id(s)], path, s, [*names, name]))
                elif _asks_for(need, s):
                    longer.append(([*path, s], [*names, name]))
        if chains or not longer:
            break
        paths = longer[:20]
    if not chains:
        return dict(found, status="broken_link" if partial else "attribute_missing")
    chains.sort(key=lambda c: -c[0])
    if len({tuple(c[3]) for c in chains}) > 1:
        return dict(found, status="ambiguous")
    settled = _settle(need, [(c[0], c[2]) for c in chains])
    return dict(settled, status="linked" if settled["status"] == "direct" else settled["status"], through=chains[0][1], links=chains[0][3])
