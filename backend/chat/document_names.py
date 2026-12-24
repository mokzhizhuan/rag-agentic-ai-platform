"""Notice when a question names one of the user's own documents."""
import re
from pathlib import PurePath

_NOUNS = {'document', 'documents', 'doc', 'docs', 'file', 'files', 'pdf', 'report', 'spreadsheet', 'workbook'}
_FILLER = {'the', 'a', 'an', 'of', 'in', 'on', 'for', 'to', 'and', 'or', 'is', 'my', 'our', 'this', 'that', 'with', 'about', 'from'}


def _words(text):
    return re.findall(r'[^\W_]+', text.casefold())


def _same(word, other):
    """Treat 'benchmark' and 'benchmarking' as the same word."""
    return word == other or (min(len(word), len(other)) >= 5 and (word.startswith(other) or other.startswith(word)))


def names_document(question, filenames):
    """True for a file's full name, or for wording like 'the <words from its name> document'."""
    asked = _words(question)
    text = ' ' + ' '.join(asked) + ' '
    # The words just before each 'document', 'file' and so on, back to the nearest filler word.
    phrases = []
    for position, word in enumerate(asked):
        if word in _NOUNS:
            start = position
            while start and position - start < 6 and asked[start - 1] not in _FILLER:
                start -= 1
            if start < position and start and asked[start - 1] in ('the', 'this', 'that', 'my', 'our'):
                phrases.append(asked[start:position])
    for filename in filenames:
        name, stem = _words(filename), _words(PurePath(filename).stem)
        if not stem:
            continue
        if f" {' '.join(name)} " in text:
            return True
        # One short word such as "notes" is too common to count on its own.
        if len(stem) > 1 and f" {' '.join(stem)} " in text:
            return True
        # Chinese and Japanese do not put spaces between words.
        if len(stem) == 1 and len(stem[0]) >= 4 and not stem[0].isascii() and stem[0] in text:
            return True
        if any(all(any(_same(word, part) for part in stem) for word in phrase) for phrase in phrases):
            return True
    return False
