"""Find statements in different documents that cannot both hold.

A rule-based comparison of numbers, units, dates and negation. It reports a
disagreement and both sources; it never decides which source is right.
"""
import re
from decimal import Decimal

from .entity_extraction import mentions
from .evidence_text import attributes, codes, fold, sentences, terms

MAX_SENTENCES = 60
_UNITS = {
    "time": [(1, r"days?|日間?|天|일"), (7, r"weeks?|週間?|周|주"), (30, r"months?|か月|ヶ月|个月|개월"),
             (365, r"years?|年間?|년")],
    "clock": [(1, r"seconds?|secs?|秒|초"), (60, r"minutes?|mins?|分钟?|分間?|분"), (3600, r"hours?|小时|時間|시간")],
    "mass": [(1, r"grams?|g|克|グラム|그램"), (1000, r"kilograms?|kgs?|公斤|千克|キロ(?:グラム)?|킬로그램"),
             (Decimal("453.592"), r"pounds?|lbs?|磅|ポンド|파운드")],
    "length": [(1, r"millimet(?:er|re)s?|mm|毫米"), (10, r"centimet(?:er|re)s?|cm|厘米"), (1000, r"met(?:er|re)s?|m|米|メートル|미터"),
               (1000000, r"kilomet(?:er|re)s?|km|公里|キロメートル|킬로미터")],
    "share": [(1, r"%|percent|パーセント|퍼센트")],
}
_CURRENCY = {"SGD": r"SGD|S\$|新元|シンガポールドル|싱가포르\s?달러", "USD": r"USD|US\$|美元|米ドル|미국?\s?달러|dollars?",
             "EUR": r"EUR|€|euros?|欧元|ユーロ|유로", "JPY": r"JPY|円|日元|엔", "KRW": r"KRW|₩|원|韩元|ウォン", "CNY": r"CNY|RMB|人民币|元",
             "GBP": r"GBP|£"}
_NUMBER = r"(?<![\w.-])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\d.-])(?<![A-Za-z]-)\d+(?:\.\d+)?"
_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_DATE = re.compile(r"(?<!\d)(\d{4})\s?[-/年년]\s?(\d{1,2})\s?[-/月월]\s?(\d{1,2})\s?[日일]?(?!\d)")
_MONTHS = "january february march april may june july august september october november december".split()
_DATE_EN = re.compile(rf"\b(?:(\d{{1,2}})\s+({'|'.join(_MONTHS)})|({'|'.join(_MONTHS)})\s+(\d{{1,2}}),?)\s+(\d{{4}})\b", re.I)
_YEAR = re.compile(r"(?<![\d-])(?:19|20)\d{2}(?![\d-])")
_NEGATED = re.compile(r"\b(?:not|no|never|cannot|without|isn't|doesn't|won't|can't)\b|不(?!同)|没有|未|無(?!料)|ない|ません|しておりません|않|없|아니|못", re.I)


def _boundary(pattern):
    # ASCII units need a word end; CJK units may be followed directly by a particle.
    return rf"(?:{pattern})(?![A-Za-z])"


_MEASURES = [(kind, Decimal(factor), re.compile(rf"({_NUMBER})\s*{_boundary(pattern)}", re.I))
             for kind, units in _UNITS.items() for factor, pattern in units]
_MONEY = [(code, re.compile(rf"(?:{pattern})\s*({_NUMBER})|({_NUMBER})\s*{_boundary(pattern)}", re.I))
          for code, pattern in _CURRENCY.items()]


def _values(text):
    """{kind: (comparable value, unit, literal number)} for the first value of each kind."""
    text = re.sub(r"\b(" + "|".join(_WORDS) + r")\b", lambda m: _WORDS[m.group().lower()], text, flags=re.I)
    found = {}
    match = _DATE.search(text)
    if match:
        found["date"] = tuple(map(int, match.groups())), "date", match.group()
    elif match := _DATE_EN.search(text):
        day, month, other, late, year = match.groups()
        found["date"] = (int(year), _MONTHS.index((month or other).lower()) + 1, int(day or late)), "date", match.group()
    plain = _DATE_EN.sub(" ", _DATE.sub(" ", text))
    for code, pattern in _MONEY:
        if (match := pattern.search(plain)) and "money" not in found:
            number = Decimal((match.group(1) or match.group(2)).replace(",", ""))
            found["money"] = number, code, number
    for kind, factor, pattern in _MEASURES:
        for match in pattern.finditer(plain):
            number = Decimal(match.group(1).replace(",", ""))
            if kind == "time" and factor == 365 and 1900 <= number <= 2100:
                continue  # "2025年" names a year, not a duration.
            found.setdefault(kind, (number * factor, str(factor), number))
            break
    return found


def _statement(row, text):
    folded = fold(text)
    names = {m["key"]: m["label"] for m in mentions(text)}
    values = _values(folded)
    numeric = set(re.findall(r"\d+", folded))
    return dict(row=row, text=text, names=names, codes=codes(text), values=values, attributes=attributes(text),
                negated=bool(_NEGATED.search(folded)),
                topic={t for t in terms(text) if t not in numeric and t not in _WORDS and not re.fullmatch(r"not?|never|cannot", t)},
                years=sorted(set(_YEAR.findall(folded))))


def _overlap(a, b):
    return len(a & b) / max(1, min(len(a), len(b)))


def _compare(a, b):
    """Kinds of disagreement between two statements about the same thing."""
    shared = set(a["names"]) & set(b["names"])
    # Two different named things never contradict each other.
    if not shared and a["names"] and b["names"] or a["codes"] and b["codes"] and not a["codes"] & b["codes"]:
        return []
    same_attribute = bool(a["attributes"] & b["attributes"])
    if a["attributes"] and b["attributes"] and not same_attribute:
        return []
    overlap = _overlap(a["topic"], b["topic"])
    about = (shared and same_attribute) or overlap >= .6
    if not about:
        return []
    found = []
    for kind in a["values"].keys() & b["values"].keys():
        (left, unit, number), (right, other, count) = a["values"][kind], b["values"][kind]
        if kind == "date":
            if left != right:
                found.append("date")
        elif kind == "money" and unit != other:
            # Different amounts in different currencies may well be the same price.
            if number == count:
                found.append("unit")
        elif left != right:
            found.append("unit" if number == count else "value")
    if not found and a["negated"] != b["negated"] and overlap >= .6:
        found.append("negation")
    return found


def find(rows, limit=3):
    """Compare statements from different documents. Returns at most ``limit`` disagreements."""
    statements = [_statement(row, s) for row in rows for s in sentences(row["text"])][:MAX_SENTENCES]
    result, seen = [], set()
    for i, a in enumerate(statements):
        for b in statements[i + 1:]:
            pair = frozenset((a["text"], b["text"]))
            if a["row"]["document_id"] == b["row"]["document_id"] or pair in seen:
                continue
            for kind in _compare(a, b)[:1]:
                seen.add(pair)
                result.append(dict(
                    kind=kind, statements=[dict(chunk_id=s["row"]["chunk_id"], document_id=s["row"]["document_id"],
                                                filename=s["row"]["filename"], text=s["text"][:600]) for s in (a, b)],
                    # Different years can mean an older and a newer version, not an error.
                    years=sorted(set(a["years"] + b["years"])) if a["years"] != b["years"] else []))
                if len(result) >= limit:
                    return result
    return result
