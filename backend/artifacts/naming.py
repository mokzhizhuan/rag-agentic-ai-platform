"""Deterministic owner-facing filenames; never use them as storage paths."""
import re
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar


class FilenameError(ValueError):
    pass


# Restrict explicit names to portable single basenames. No path components,
# control characters, Windows device names or conflicting file extensions.
_RESERVED = re.compile(r'^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)', re.I)
_EXTENSIONS = {'zip', 'py', 'tsx', 'js', 'html', 'css', 'sql', 'json', 'yaml',
               'md', 'txt', 'csv', 'xlsx', 'docx', 'pdf', 'pptx', 'png', 'mp4'}


def validate_filename(value, extension=None):
    if not isinstance(value, str):
        raise FilenameError('Filename must be text.')
    value = unicodedata.normalize('NFC', value).strip()
    if not value or len(value) > 160 or any(0xD800 <= ord(c) <= 0xDFFF for c in value) or len(value.encode('utf-8')) > 180:
        raise FilenameError('Filename must be 1–160 characters and at most 180 UTF-8 bytes.')
    if (value.startswith('.') or value.endswith('.') or '..' in value or
            any(not (c.isalnum() or c in ' _-.()') for c in value) or
            any(part != part.strip() for part in value.split('.')) or
            _RESERVED.match(value)):
        raise FilenameError('Use a portable filename without paths, special characters or device names.')
    if extension:
        if extension not in _EXTENSIONS:
            raise FilenameError('Unsupported filename extension.')
        if '.' not in value:
            value += '.' + extension
        elif value.rsplit('.', 1)[-1].lower() != extension:
            raise FilenameError('Filename extension must match the selected output format.')
        if len(value) > 160 or len(value.encode('utf-8')) > 180:
            raise FilenameError('Filename is too long with its extension.')
    return value


def requested_filename(prompt):
    """Recognize a single explicit filename in a creation/naming directive."""
    # Do not infer names from reference material or examples later in a prompt.
    first = prompt.splitlines()[0][:500] if prompt else ''
    boundary = re.compile(r'\b(?:about|regarding|explaining|describing|discussing)\b', re.I)
    directive_end = len(first)
    quote = None
    escaped = False
    for index, character in enumerate(first):
        if escaped:
            escaped = False
            continue
        if character == '\\':
            escaped = True
            continue
        if quote:
            if character == quote:
                quote = None
            continue
        if character in '"\'`':
            quote = character
            continue
        match = boundary.match(first, index)
        if match:
            directive_end = index
            break
    directive = first[:directive_end]
    quoted = re.search(r'\b(?:named|filename\s*[:=]?|call(?:ed)?|save\s+as|name\s+(?:it|the file))\s*(["`\'])((?:(?!\1).){1,160})\1', directive, re.I)
    if quoted:
        try:
            name = validate_filename(quoted.group(2))
            if '.' in name and name.rsplit('.', 1)[-1].lower() in _EXTENSIONS:
                return name
        except FilenameError:
            pass
    match = re.search(
        r'\b(?:named|filename\s*[:=]?|call(?:ed)?|save\s+as|name\s+(?:it|the file))\s*'
        r'["`\']?([\w][\w.-]{0,149}\.(?:' + '|'.join(sorted(_EXTENSIONS)) + r'))(?=$|[\s"`\',;:!?]|\.(?:\s|$))', directive, re.I)
    if not match:
        match = re.match(r'\s*(?:please\s+)?(?:generate|create|write|build|produce)\s+(?:a\s+file\s+)?'
                         r'["`\']?([\w][\w.-]{0,149}\.(?:' + '|'.join(sorted(_EXTENSIONS)) + r'))(?=$|[\s"`\',;:!?]|\.(?:\s|$))', first, re.I)
    if match:
        try:
            return validate_filename(match.group(1))
        except FilenameError:
            return None
    return None


# Only remove format and instruction words at the beginning of a request.
# Topic words in the remaining subject (e.g. Python security) are preserved.
_FORMAT_PREFIX = r'(?:plain[- ]text|text|txt|markdown|pdf|word|docx|excel|xlsx|csv|json|yaml|python|sql|html|css|javascript|typescript|react|tsx|zip|image|video|powerpoint|pptx|md|py|js|png|mp4|\.[a-z0-9]+(?![a-z0-9]))'
_KIND_PREFIX = r'(?:file|document|report|script|program|spreadsheet|presentation|query|dashboard|summary|guide|archive|component)'
_ACTION = r'(?:create|generate|write|build|produce|make|design|prepare)'


def prompt_title(prompt):
    """Extract a short subject/purpose label without another inference call."""
    first = str(prompt or '').split('\n', 1)[0][:480]
    clauses = re.split(r'[.!?;:]\s+', first, maxsplit=2)
    for index, clause in enumerate(clauses[:2]):
        if index and not re.match(r'\s*(?:please\s+)?' + _ACTION + r'\b', clause, re.I):
            break
        value = re.sub(r'^\s*(?:please\s+)?' + _ACTION + r'\s+', '', clause, flags=re.I)
        value = re.split(r'\s+in\s+(?:a\s+)?(?:maximum|at most|exactly)\b|\s+(?:with|using)\s+(?:exactly|at most|only|the supplied|the following)\b|,\s*(?:not|rather than)\b', value, maxsplit=1, flags=re.I)[0]
        value = re.split(r'\s+(?:between\s+\d+\s+and\s+\d+\s+words?|(?:in\s+)?\d+\s*[-–—]\s*\d+\s+words?|(?:in\s+)?(?:exactly|at most|at least|maximum(?: of)?|minimum(?: of)?|under|up to|within)\s+\d+\s+words?|with\s+(?:exactly\s+)?(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+sections?)\b', value, maxsplit=1, flags=re.I)[0]
        value = re.sub(r'^(?:(?:a|an|the|short|brief|concise|detailed|technical)\s+)+', '', value, flags=re.I)
        # Drop format prefixes only if followed by another format or a kind.
        value = re.sub(r'^(?:' + _FORMAT_PREFIX + r'\s+)+(?=' + _KIND_PREFIX + r'\b)', '', value, flags=re.I)
        value = re.sub(r'^(?:' + _KIND_PREFIX + r'\s+)+(?=' + _KIND_PREFIX + r'\b)', '', value, flags=re.I)
        match = re.match(r'^(' + _KIND_PREFIX + r')\s+(?:containing|about|regarding|explaining|describing|discussing|for|to|that)\s+(.+)$', value, re.I)
        if match:
            kind, value = match.groups()
            value = re.sub(r'^(?:a|an|the)\s+', '', value, flags=re.I)
            # Purpose words are useful for reports and dashboards, not generic files.
            if kind.lower() in {'report', 'dashboard', 'summary', 'guide'} and not re.search(r'\b'+re.escape(kind)+r'\b', value, re.I):
                value += ' ' + kind
            # Common calculation requests: retain the thing being calculated.
            calc = re.fullmatch(r'calculat(?:e|es|ing)\s+(.+)', value, re.I)
            if calc:
                subject = calc.group(1)
                value = subject + ' calculator'
            elif kind.lower() == 'query':
                value = re.sub(r'^(?:retrieve|select|fetch|list|show)\s+', '', value, flags=re.I)
            elif kind.lower() == 'dashboard':
                monitor = re.fullmatch(r'monitoring\s+(.+)\s+dashboard', value, re.I)
                if monitor:
                    value = monitor.group(1) + ' monitoring dashboard'
        value = re.sub(r'^(?:a|an|the)\s+', '', value, flags=re.I)
        if re.fullmatch(r'(?:'+_FORMAT_PREFIX+r'|'+_KIND_PREFIX+r'|format|\s)+', value, re.I):
            continue
        words = re.findall(r'[^\W_]+(?:[-_][^\W_]+)*', value, flags=re.UNICODE)
        if words:
            return ' '.join(words[:6])[:90].strip()
    return 'Generated artifact'


_TITLE_TARGET = ContextVar('artifact_generated_title', default=None)


@contextmanager
def capture_generated_title(*, enabled=True):
    """Capture already-produced titles without changing the generator tuple API."""
    target = []
    token = _TITLE_TARGET.set(target if enabled else None)
    try:
        yield target
    finally:
        _TITLE_TARGET.reset(token)


def wants_generated_title():
    return _TITLE_TARGET.get() is not None


def record_generated_title(value):
    target = _TITLE_TARGET.get()
    if target is not None:
        title = _meaningful_title(value)
        if title:
            target[:] = [title[:200]]


def _meaningful_title(value):
    if not isinstance(value, str):
        return ''
    value = value.strip()
    if not value or len(value) > 200 or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value):
        return ''
    # Treat title metadata as untrusted text, not a path or an instruction.
    if any(c in value for c in '/\\') or '..' in value:
        return ''
    if re.match(r'^(?:please\s+)?' + _ACTION + r'\s+', value, re.I):
        value = prompt_title(value)
    value = re.sub(r'\s+(?:between\s+\d+\s+and\s+\d+\s+words?|(?:in\s+)?(?:exactly|at most|maximum(?: of)?|minimum(?: of)?)\s+\d+\s+words?)\b.*$', '', value, flags=re.I)
    if value.casefold() in {'', 'report', 'technical report', 'requested report', 'generated artifact',
                            'document', 'summary', 'presentation', 'project', 'untitled', 'data', 'title', 'file', 'artifact'}:
        return ''
    return value


def _title_words(title):
    return re.findall(r'[^\W_]+', unicodedata.normalize('NFC', title), flags=re.UNICODE)[:10]


def _display_word(word):
    # Preserve acronyms and established mixed-case names such as RAG, IoT, Keycloak.
    if word.islower():
        initial = word[:1].upper()
        if all(character.isalnum() or character in ' _-.()' for character in initial):
            return initial + word[1:]
    return word


def _source_word(word):
    lowered = unicodedata.normalize('NFC', word.lower())
    if all(character.isalnum() for character in lowered):
        return lowered
    return word


def display_title(value):
    words = _title_words(value)
    return ' '.join(_display_word(word) for word in words) or 'Generated Artifact'


def _content_title(binary, extension):
    """Read only bounded existing text; never execute generated source."""
    if extension not in {'md', 'py', 'tsx', 'js', 'html'} or not binary:
        return ''
    text = binary[:8192].decode('utf-8-sig', errors='replace')
    if extension == 'md':
        match = re.match(r'^\s*#\s+([^\r\n]+)', text)
        return _meaningful_title(match.group(1)) if match else ''
    if extension == 'html':
        match = re.search(r'<title\b[^>]*>([^<>\r\n]+)</title>', text, re.I)
        return _meaningful_title(match.group(1)) if match else ''
    if extension == 'py' and len(binary) <= 210000:
        # A single public top-level symbol is useful; ambiguous modules use the prompt.
        import ast
        try:
            tree = ast.parse(binary.decode('utf-8-sig'))
        except (SyntaxError, UnicodeError, ValueError, RecursionError):
            return ''
        names = [node.name for node in tree.body if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                 and not node.name.startswith('_') and node.name not in {'main', 'run', 'app', 'test'}]
        if len(names) == 1:
            return re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', names[0])
    if extension == 'tsx':
        # Only prefer an explicitly named default component, not a helper.
        match = re.search(r'^\s*export\s+default\s+(?:async\s+)?function\s+([A-Z][A-Za-z0-9_]*)\s*\(', text, re.M)
        if match and match.group(1) not in {'App', 'Component', 'Main'}:
            return match.group(1)
    return ''


def generated_filename(prompt, extension, *, supplied='', binary=b'', title=''):
    if supplied:
        return validate_filename(supplied, extension)
    explicit = requested_filename(prompt)
    if explicit and explicit.lower().endswith('.' + extension):
        return validate_filename(explicit, extension)
    title = _meaningful_title(title) or _content_title(binary, extension) or prompt_title(prompt)
    words = _title_words(title)
    if extension in {'py', 'sql', 'json', 'yaml', 'js', 'css', 'html'}:
        stem = '_'.join(_source_word(word) for word in words)
    elif extension == 'tsx':
        stem = ''.join(_display_word(word) for word in words)
    else:
        stem = ' '.join(_display_word(word) for word in words)
    stem = stem[:90].rstrip(' _-') or 'Generated Artifact'
    while len(stem.encode('utf-8')) > 138:
        stem = stem[:-1].rstrip(' _-')
    if _RESERVED.match(stem):
        stem = 'Artifact ' + stem
    return validate_filename(stem, extension)


def available_filename(filename, exists):
    """Choose an owner-visible name; callers serialize allocation and saving.

    `exists` checks the owner's filenames case-insensitively. Storage keys
    are independent. Keep source-file variants identifier-friendly.
    """
    filename = validate_filename(filename)
    stem, extension = filename.rsplit('.', 1)
    if not exists(filename):
        return filename
    for number in range(2, 1002):
        suffix = (f'_{number}' if extension.lower() in
                  {'py', 'tsx', 'js', 'sql', 'css', 'html', 'json', 'yaml'}
                  else f' ({number})')
        tail = suffix + '.' + extension
        base = stem
        while len(base + tail) > 160 or len((base + tail).encode('utf-8')) > 180:
            base = base[:-1].rstrip(' .')
        if not base:
            raise FilenameError('Filename cannot be safely numbered.')
        candidate = validate_filename(base + tail, extension.lower())
        if not exists(candidate):
            return candidate
    raise FilenameError('Too many files with this name. Choose another filename.')
