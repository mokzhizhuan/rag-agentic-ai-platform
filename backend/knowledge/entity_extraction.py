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
During With Without Under Over Use Using""".split())
_CODE = re.compile(r"(?<![A-Za-z0-9-])[A-Z]{2,12}-[0-9]{1,10}(?![A-Za-z0-9])")
_ACRONYM = re.compile(r"(?<![A-Za-z0-9-])[A-Z]{3,12}(?![A-Za-z0-9-])")
_NAME = re.compile(r"(?<![A-Za-z0-9])[A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+)+(?![A-Za-z0-9])")
_TITLE = re.compile(r"「([^「」\n]{2,40})」|『([^『』\n]{2,40})』|《([^《》\n]{2,40})》")
_KATAKANA = re.compile(r"[ァ-ヴー]{5,30}")


def extract(text):
    """Return up to MAX_ENTITIES unique (key, label, kind) in order of appearance."""
    text = unicodedata.normalize("NFKC", text[:20000])
    found = [(m.start(), m.group(), "code") for m in _CODE.finditer(text)]
    found += [(m.start(), m.group(), "acronym") for m in _ACRONYM.finditer(text) if m.group() not in GENERIC]
    for match in _NAME.finditer(text):
        words = match.group().split()
        while words and words[0] in _OPENERS:
            words.pop(0)
        if len(words) >= 2:
            found.append((match.start(), " ".join(words[:6]), "name"))
    found += [(m.start(), next(g for g in m.groups() if g).strip(), "title") for m in _TITLE.finditer(text)]
    found += [(m.start(), m.group(), "name") for m in _KATAKANA.finditer(text)]
    result = {}
    for _, label, kind in sorted(found):
        if len(label) >= 2:
            result.setdefault(label.casefold(), (label[:120], kind))
    return [(key[:120], label, kind) for key, (label, kind) in list(result.items())[:MAX_ENTITIES]]
