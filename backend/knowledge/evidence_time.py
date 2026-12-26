"""When a statement applies, and which day a question is about. Only dates that are written; nothing is guessed."""
import calendar
import re
from dataclasses import dataclass
from datetime import date

from .evidence_text import fold

_MONTHS = "january february march april may june july august september october november december".split()
_NAMES = "|".join(_MONTHS)
_WRITTEN = re.compile(
    rf"\b(?P<d1>\d{{1,2}})\s+(?P<m1>{_NAMES}),?\s+(?P<y1>\d{{4}})\b|\b(?P<m2>{_NAMES})\s+(?P<d2>\d{{1,2}}),?\s+(?P<y2>\d{{4}})\b|\b(?P<m3>{_NAMES})\s+(?P<y3>\d{{4}})\b"
    r"|(?<!\d)(?P<y4>(?:19|20)\d{2})\s?[-/年년]\s?(?P<m4>\d{1,2})(?:\s?[-/月월]\s?(?P<d4>\d{1,2})\s?[日일]?(?!\d)|\s?[月월])", re.I)
_YEAR = re.compile(r"(?<![\d-])(?P<y>(?:19|20)\d{2})(?![\d-])\s?[年년]?")
_PUBLISHED = re.compile(r"(?:publish|issu|announc|print|releas|sign|dated|(?:notice|list|order|letter|minutes|edition) of)\w*\s*(?:on\s+)?$", re.I), re.compile(r"^\s?(?:に|付けで|자로?|에)?\s?(?:公布|发布|发表|印发|発行|公表|発表|発布|발표|게시|공고|발행)")
_END = (re.compile(r"(?:until|till|through|expir\w*(?:\s+on)?|end\w*(?:\s+on)?|up to|no later than|\bto)\s*$|(?:至|到|截至|截止)\s?$", re.I),
        re.compile(r"^\s?(?:まで|限り|为止|止|到期|截止|까지|만료)"))
_START = re.compile(r"(?:from|since|as of|effective|starting|beginning|valid|in force)\s*(?:on\s+|from\s+)?$|(?:自|从|於|于)\s?$", re.I), re.compile(r"^\s?(?:起|开始|生效|施行|から|以降|より|に?施行|に?改[定訂]|改[定訂]|부터|시행|개정|에?\s?개정)")
_REPLACES = re.compile(r"\b(?:replac(?:es|ed|ing)|supersed(?:es|ed|ing)|instead of)\b|取代|代替|废止|に代わ|に替わ|を廃止|置き換え|대체|폐지", re.I)
_NOW = re.compile(r"\b(?:currently|at the moment|right now|nowadays|now)\b|现在|目前|当前|如今|現在|今は|지금|현재|요즘", re.I)
_CLAUSE = re.compile(r"(?:[^:：,，、.。]{0,24}[:：]|[^:：,，、.。]{0,16}[,，、]|\s?(?:起|から|부터))?\s*")
_ASIDE = re.compile(r"(?:\b(?:in|during|as of|as at|by|on|back in|for|until)\s+)?$", re.I), re.compile(r"^\s?(?:的时候|当时|那时|时|の時点では|の時点で|には|では|は|に|の|에는|에|의|당시)?\s?[，,、]?\s?")


@dataclass(frozen=True)
class Period:
    published: object = None
    start: object = None
    end: object = None


def written(text, years=False):
    """[(from, to, first day, last day)] of the dates in a text. A year alone counts only when asked for."""
    found = []
    for match in _WRITTEN.finditer(text):
        g = {k: v for k, v in match.groupdict().items() if v}
        part = lambda name: next((v for k, v in g.items() if k[0] == name), None)
        year, month, day = int(part("y")), part("m"), part("d")
        month = _MONTHS.index(month.lower()) + 1 if month.isalpha() else int(month)
        try:
            first = date(year, month, int(day or 1))
        except ValueError:
            continue
        found.append((*match.span(), first, first if day else date(year, month, calendar.monthrange(year, month)[1])))
    if years:
        for match in _YEAR.finditer(text):
            if not any(a <= match.start() < b for a, b, *_ in found):
                found.append((*match.span(), date(int(match["y"]), 1, 1), date(int(match["y"]), 12, 31)))
    return sorted(found)


def period(text):
    """Publication, first and last day of a statement, from the words beside each date. Other dates are part of the fact."""
    text, given = fold(text), {}
    for a, b, first, last in written(text, years=True):
        before, after, whole = text[max(0, a - 24):a], text[b:b + 12], (last - first).days < 300
        says = lambda pair: bool(pair[0].search(before) or pair[1].search(after))
        if says(_END):
            given.setdefault("end", last)
        elif says(_START):
            given.setdefault("start", first)
        elif whole and says(_PUBLISHED):
            given.setdefault("published", first)
    return Period(**given)


def asked(question):
    """(first day, last day) a question is about, or None for today."""
    dates = written(fold(question), years=True)
    return dates[0][2:] if len(dates) == 1 else None


def timeless(question):
    """The question without its date. Code decides which version applied then; a judge only decides what is being asked."""
    text = question
    if asked(question):
        a, b = written(fold(question), years=True)[0][:2]
        text = fold(question)
        text = text[:_ASIDE[0].search(text[:a]).start()] + " " + text[b + _ASIDE[1].match(text[b:]).end():]
    text = " ".join(_NOW.sub(" ", text).split()).strip(" ，,、")
    return re.sub(r"\s+([?？.。])", r"\1", text) if len(text) >= 4 else question


def plain(text):
    """A dated rule without the clause that dates it. The clause says when the rule applies, not what it says."""
    if period(text) == Period():
        return text
    dates = written(text, years=True)
    if dates[0][0] > 40:
        return text  # The date closes the sentence.
    rest = text[dates[-1][1]:]
    rest = rest[_CLAUSE.match(rest).end():].strip()
    return rest[:1].upper() + rest[1:] if len(rest) >= 6 else text


def applies(when, first, last):
    return (when.start or when.published or first) <= last and (when.end is None or when.end >= first)


def replaces(text, filename, when, other_filename):
    """Whether a passage says that it replaces another one, named by its date or file."""
    text = fold(text)
    for match in _REPLACES.finditer(text):
        near = text[max(0, match.start() - 60):match.end() + 80]
        stem = other_filename.rsplit(".", 1)[0].casefold()
        if len(stem) > 3 and stem in near.casefold() and other_filename != filename:
            return True
        if any(first in (when.published, when.start) for *_, first, _ in written(near)):
            return True
    return False
