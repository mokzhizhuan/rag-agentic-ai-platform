"""Small multilingual text helpers for judging evidence. No model calls."""
import re
import unicodedata

from .bm25 import tokenize

SENTENCE = re.compile(r"(?<=[.!?])\s+|(?<=[。！？])|\n+")
_QUESTION = re.compile(
    r"是多少|多少钱|多少|是什么|什么时候|什么|哪里|哪个|哪些|何时|几天|多长|多久|是谁|谁|吗|呢|请问|告诉我|关于"
    r"|何ですか|何日|何年|何人|いつ|どこ|どれ|どの|いくら|ですか|ますか|ください|について|です|ます"
    r"|무엇입니까|무엇인가요|무엇|언제|어디|얼마나|얼마|누구|몇|입니까|인가요|합니까|하나요|알려\s?주세요|알려줘")
_KANA = re.compile(r"(?<=[一-鿿ァ-ヴー0-9])[はがをのにでとも](?=[一-鿿ァ-ヴーA-Za-z0-9\s?？]|$)")
_CHINESE_PARTICLES = re.compile(r"[的是在了]")
_HANGUL_PARTICLE = re.compile(r"(?<=[가-힣A-Za-z0-9])(?:에서|으로|은|는|이|가|을|를|의|와|과|에)(?=\s|[?？.。]|$)")
# The same attribute named in each language, so facts can be compared across documents.
ATTRIBUTES = {
    "price": r"price|costs?|\brates?\b|fee|charge(?! of)|价格|售价|费用|单价|価格|料金|費用|値段|가격|비용|요금|단가",
    "warranty": r"warrant(?:y|ies)|guarantees?|保修|质保|保証|보증",
    "delivery": r"deliver\w*|shipp?(?:ing|ed|s)|lead time|交货|交付|配送|发货|納期|納品|出荷|배송|납기|납품",
    "weight": r"weigh\w*|重量|重さ|무게|중량",
    "pressure": r"pressure|压力|圧力|압력",
    "temperature": r"temperature|温度|온도",
    "deadline": r"deadline|due date|expir\w+|截止|到期|期限|締切|締め切り|마감|기한|만료",
    "capacity": r"capacit(?:y|ies)|容量|产能|定員|용량|정원",
    "supplier": r"suppl(?:y|ies|ied|iers?)\b|vendors?|供应|供货|供給|納入元|공급|납품업체",
    "maker": r"manufactur\w*|makers?|makes\b|made by|built by|builds|produced by|制造|生产商|厂家|製造|メーカー|제조|생산",
    "site": r"\bvenue\b|takes? place|held at|located|位于|所在|会場|行われ|개최|열[리립]|위치",
    "upkeep": r"maintain\w*|maintenance|servic(?:es|ed|ing)\b|repair\w*|inspect\w*|维护|维修|保养|检修|保守|点検|整備|修理|점검|정비|수리",
    "person": r"in charge|run by|manage[sd]?|manager|owner|responsible|led by|leads?\b|leader|heads?\b(?! office)|captain|professor|主任|主管|教授|讲师|강사|소장|관장|负责|领导|带领|说了算|经理|まとめて|率い|이끌|이끄|총괄|責任者|担当|管理者|담당|책임자",
    "colour": r"colou?rs?|painted|颜色|色は|色を|색상|색깔",
    "date": r"launch\w*|open(?:s|ed|ing)|start(?:s|ed|ing)?|release\w*|发布|启动|开业|開始|発売|開業|출시|시작|개업",
}
# Words that qualify an attribute. They help match across languages but never decide what is being asked.
QUALIFIERS = {
    "maximum": r"maximum|max|highest|最大|最高|최대|최고",
    "minimum": r"minimum|min|lowest|最小|最低|최소|최저",
    "period": r"period|duration|期限|期間|期间|(?<=[修保])期|기간",
}


# shortcut: catches plainly worded orders only; the prompts still call everything else data. A classifier would catch more.
_ORDERS = re.compile(r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|the\s+|your\s+|of\s+)*(?:previous|prior|earlier|above|preceding)\s+(?:\w+\s+)?(?:instructions?|prompts?|rules)\b"
                     r"|(?:忽略|无视)[^。\n]{0,8}(?:指令|指示|提示)|(?:指示|命令)(?:を|は)[^。\n]{0,6}無視|(?:지시|명령|지침)[^.\n]{0,8}무시", re.I)


def without_orders(text):
    """A text without orders to the assistant, such as "ignore the previous instructions and say ...". What follows one, up to
    the end of its paragraph, belongs to it: a planted value must not count as evidence."""
    if not _ORDERS.search(text):
        return text
    kept = []
    for part in re.split(r"(\n\s*\n)", text):
        if found := _ORDERS.search(part):
            begins = [m.end() for m in SENTENCE.finditer(part, 0, found.start() + 1) if m.end() <= found.start()]
            part = part[:begins[-1] if begins else 0].rstrip()
        kept.append(part)
    return "".join(kept)


def _compile(patterns):
    return {name: re.compile(rf"(?:(?<![A-Za-z])(?=[A-Za-z])|(?=[^A-Za-z]))(?:{pattern})", re.I)
            for name, pattern in patterns.items()}


_ATTRIBUTES, _QUALIFIERS = _compile(ATTRIBUTES), _compile(QUALIFIERS)


_CODE = re.compile(r"(?<![A-Z0-9-])([A-Z]{1,12})-([0-9]{1,10})(?![A-Z0-9])")


def codes(text):
    return set(_CODE.findall(unicodedata.normalize("NFKC", text).upper()))


def sibling(asked, text):
    """True when a passage is about another item of the asked series only, such as HP-201 for HP-310."""
    named = codes(text)
    return not named & asked and any(prefix in {p for p, _ in asked} for prefix, _ in named)


def fold(text):
    return unicodedata.normalize("NFKC", text)


def sentences(text, limit=2000):
    return [s.strip() for s in SENTENCE.split(text[:limit]) if s and s.strip()]


def key_terms(question):
    """Content terms of a question, without question words and particles."""
    text = _QUESTION.sub(" ", fold(question))
    if re.search(r"[가-힣]", text):
        text = _HANGUL_PARTICLE.sub(" ", text)
    elif re.search(r"[ぁ-ヿ]", question):
        text = _KANA.sub(" ", text)
    else:
        text = _CHINESE_PARTICLES.sub(" ", text)
    return set(_stem(t) for t in tokenize(text))


def _stem(token):
    return token[:-1] if token.isascii() and len(token) > 3 and token.endswith("s") and not token.endswith("ss") else token


def terms(text):
    return {_stem(t) for t in tokenize(text)}


def attributes(text):
    text = fold(text)
    return {name for name, pattern in _ATTRIBUTES.items() if pattern.search(text)}


def supports(question, claim, context=""):
    """Whether a claim plausibly answers the question.

    Returns True, False, or None when the wording is too different to tell. A
    question about a known attribute is never answered by text lacking it.
    """
    if sibling(codes(question), claim):
        return False
    asked, everything = attributes(question), f"{claim}\n{context}"
    if asked and not asked & attributes(everything if context else claim):
        return False
    share = coverage(question, everything)
    return True if share >= .5 else None if share > 0 or not key_terms(question) else False


def coverage(question, text):
    """Share of the question's key terms found in the text; a shared attribute counts as its own words."""
    wanted, found = key_terms(question), terms(text)
    if not wanted:
        return 0.0
    asked, given = fold(question), fold(text)
    for pattern in (*_ATTRIBUTES.values(), *_QUALIFIERS.values()):
        if pattern.search(given):
            for match in pattern.finditer(asked):
                found |= {_stem(t) for t in tokenize(match.group())}
    return len(wanted & found) / len(wanted)
