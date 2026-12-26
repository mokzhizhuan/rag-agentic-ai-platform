"""Deterministic entity extraction. No model calls; precision over recall."""
import re
import unicodedata

MAX_ENTITIES = 64
# Shared by unrelated documents, so they would create meaningless links.
GENERIC = frozenset("""SGD USD EUR GBP JPY CNY KRW AUD CAD CHF HKD MYR IDR THB INR NZD TWD VND PHP
PDF DOCX XLSX CSV TXT HTML JSON XML YAML PNG JPG JPEG GIF ZIP URL HTTP HTTPS API FAQ TBD TBC ETA
AND THE FOR NOT ALL ANY YES MON TUE WED THU FRI SAT SUN JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC""".split())
_OPENERS = frozenset("""The A An This That These Those When Where What Which Who Why How If In On At By For From
To Of And Or But As Is Are Was Were It Its Our Your Their Each Every All Any No Please Note See Ask After Before
During With Without Under Over Use Using Compare Does Do Did Can Could Should Will Would""".split())
_CODE = re.compile(r"(?<![A-Za-z0-9-])[A-Z]{2,12}-[0-9]{1,10}(?![A-Za-z0-9])")
_ACRONYM = re.compile(r"(?<![A-Za-z0-9-])[A-Z]{3,12}(?![A-Za-z0-9-])")
_NAME = re.compile(r"(?<![A-Za-z0-9])[A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+)+(?![A-Za-z0-9])")
_TITLE = re.compile(r"「([^「」\n]{2,40})」|『([^『』\n]{2,40})』|《([^《》\n]{2,40})》")
_KATAKANA = re.compile(r"[ァ-ヴー]{5,30}")
# Unquoted names are accepted only next to a word that marks an organisation or project.
# Function characters end a Chinese name, because the script has no word boundaries.
_HAN = r"[^\W\d_a-zA-Zぁ-ヿ가-힣的是在由和与及或被把向从对了请问该本此这那各每为有将给到者个]"
_CHINESE = re.compile(rf"{_HAN}{{2,8}}?(?:有限公司|公司|集团|大学|医院|银行|研究所|研究院|工厂|项目|计划|平台|系统)")
_JAPANESE = re.compile(r"株式会社[一-鿿ァ-ヴー]{2,12}|[一-鿿ァ-ヴー]{2,12}(?:株式会社|工業|製作所|大学|銀行|研究所|工場|計画)")
_KOREAN = re.compile(r"주식회사\s?[가-힣]{2,10}|(?<![가-힣])[가-힣]{2,10}\s?(?:프로젝트|주식회사|그룹|대학교|은행|연구소|공장|산업|전자|센터|시스템)")
_PARTICLE = re.compile(r"(?:에서|으로|은|는|이|가|을|를|의|와|과|에)$")
_NOT_NAMES = frozenset("""我们公司 你们公司 他们公司 一家公司 贵公司 整个系统 所有系统 管理系统 当前项目 新项目 工作计划
우리 회사 모든 시스템 전체 시스템 해당 프로젝트 이번 프로젝트 관리 시스템 新工場 本工場""".replace("\n", " ").split("  "))
_ALIAS = re.compile(r"[ \t]?[(（]([^()（）\n]{2,60})[)）]")


def _fold(text):
    """NFKC text plus, when characters map one by one, each position in the original."""
    folded, where = [], []
    for index, char in enumerate(text):
        piece = unicodedata.normalize("NFKC", char)
        folded.append(piece)
        where.extend([index] * len(piece))
    whole = unicodedata.normalize("NFKC", text)
    return whole, where + [len(text)] if "".join(folded) == whole else None


def _find(text):
    for match in _CODE.finditer(text):
        yield match.start(), match.end(), match.group(), "code"
    for match in _ACRONYM.finditer(text):
        if match.group() not in GENERIC:
            yield match.start(), match.end(), match.group(), "acronym"
    for match in _NAME.finditer(text):
        start, words = match.start(), list(re.finditer(r"\S+", match.group()))
        while words and words[0].group() in _OPENERS:
            words.pop(0)
        if len(words) >= 2:
            yield start + words[0].start(), start + words[:6][-1].end(), " ".join(w.group() for w in words[:6]), "name"
    for match in _TITLE.finditer(text):
        group = next(i for i, value in enumerate(match.groups(), 1) if value)
        yield match.start(group), match.end(group), match.group(group).strip(), "title"
    for match in _KATAKANA.finditer(text):
        yield match.start(), match.end(), match.group(), "name"
    for pattern in (_CHINESE, _JAPANESE, _KOREAN):
        for match in pattern.finditer(text):
            label = match.group()
            if label.startswith("주식회사"):
                label = _PARTICLE.sub("", label)
            if label not in _NOT_NAMES:
                yield match.start(), match.start() + len(label), label, "name"


def mentions(text):
    """Up to MAX_ENTITIES unique entities, in order, with their first position in the text.

    ``alias_of`` is set only when the document itself writes ``Name (Other name)``.
    """
    text = text[:20000]
    folded, where = _fold(text)
    result, spans = {}, []
    # At one position the longest reading wins, so "Tanaka Industrial" is not also "Tanaka".
    for start, end, label, kind in sorted(set(_find(folded)), key=lambda m: (m[0], -m[1], m[3] != "title")):
        if len(label) < 2 or any(a <= start and end <= b for a, b, *_ in spans):
            continue
        spans.append((start, end, label, kind))
        result.setdefault(label.casefold()[:120], dict(
            key=label.casefold()[:120], label=label[:120], kind=kind, alias_of="",
            start=where[start] if where else None, end=where[end - 1] + 1 if where else None))
    for start, end, label, kind in spans:
        match = _ALIAS.match(folded, end + (folded[end:end + 1] in "」』》"))
        other = match and match.group(1).strip()
        inside = [s for s in spans if match and match.start(1) <= s[0] and s[1] <= match.end(1)]
        if not match or kind == "code" or not (inside or _is_name(other)):
            continue
        key = (inside[0][2] if inside else other).casefold()[:120]
        if key == label.casefold()[:120] or len(inside) > 1:
            continue
        row = result.setdefault(key, dict(
            key=key, label=other[:120], kind="alias", alias_of="",
            start=where[match.start(1)] if where else None, end=where[match.end(1) - 1] + 1 if where else None))
        row["alias_of"] = label.casefold()[:120]
    return list(result.values())[:MAX_ENTITIES]


def _is_name(text):
    """Bracketed text that can stand alone as a name: one CJK word, not a remark or a number."""
    return bool(re.fullmatch(r"[一-鿿ァ-ヴー]{2,12}|[가-힣]{2,12}", text or ""))


def extract(text):
    """Return up to MAX_ENTITIES unique (key, label, kind) in order of appearance."""
    return [(m["key"], m["label"], m["kind"]) for m in mentions(text)]
