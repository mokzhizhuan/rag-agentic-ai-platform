"""Bounded staged generation and validation for long source files and reports.

No generated code is executed. Fail closed on missing end marker, huge output,
invalid Python/JSON, or empty sections. Provider may still produce semantic bugs.
"""
import ast
import json
import re
from chat.providers import stream_generate, ChatCompletionError, ChatOutputLimitError
from config.text_providers import HOSTED_TEXT_PROVIDERS
from artifacts.progress import report_progress  # PHASE77_SECTION_PROGRESS_V1

class LongformError(ValueError):
    pass

class LongformOutputLimitError(LongformError):
    pass


END = '<<<ARTIFACT_END>>>'
MORE = '<<<ARTIFACT_CONTINUE>>>'


def _ask(prompt, provider, *, system, limit=36000, output_tokens=None):
    chunks = []
    size = 0
    options = {} if output_tokens is None else {'output_tokens': output_tokens, 'require_complete': True}
    try:
        for item in stream_generate(prompt, [], [], provider, system_override=system, **options):
            size += len(item)
            if size > limit:
                raise LongformError('Model response exceeded a safe per-step limit. Try a smaller target.')
            chunks.append(item)
    except ChatOutputLimitError as exc:
        raise LongformOutputLimitError('Model reached its output-token limit.') from exc
    except ChatCompletionError as exc:
        if provider == 'openrouter':
            raise LongformError(f'{exc}.') from exc
        raise LongformError('Model response was incomplete.') from exc
    result = ''.join(chunks).rstrip()
    if not result:
        raise LongformError('The model returned an empty response.')
    return result


def _remove_fences(text):
    return re.sub(r'^```[^\n]*\n|\n```\s*$', '', text.strip('\n\r'))


def _extract_piece(raw):
    x = raw.rstrip()
    # Some models wrap the entire output in a fenced block.
    # Strip the closing fence before checking for markers.
    x = re.sub(r'\n```\s*$', '', x).rstrip()
    if x.endswith(END):
        return _remove_fences(x[:-len(END)]).rstrip('\r\n'), True
    if x.endswith(MORE):
        return _remove_fences(x[:-len(MORE)]).rstrip('\r\n'), False
    raise LongformError('Model did not provide a completion marker. The incomplete file was not saved.')


def _parse_code_plan(raw, max_units):
    """Parse a model-supplied plan without accepting unstructured prose or code."""
    candidate = _remove_fences(raw.strip())
    choices = [candidate]
    # Extract exactly one balanced-looking JSON object from explanatory wrappers.
    # JSONDecoder still validates the full object and rejects invalid/truncated JSON.
    begin = candidate.find('{')
    if begin >= 0:
        try:
            parsed, end_offset = json.JSONDecoder().raw_decode(candidate[begin:])
            choices.append(candidate[begin:begin + end_offset])
        except json.JSONDecodeError:
            pass
    for payload in choices:
        try:
            plan = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if not isinstance(plan, dict):
            continue
        units = plan.get('units')
        if not isinstance(units, list) or not 1 <= len(units) <= max_units:
            continue
        normalized = []
        for unit in units:
            if not isinstance(unit, dict):
                break
            name = unit.get('name')
            responsibility = unit.get('responsibility')
            if not isinstance(name, str) or not isinstance(responsibility, str):
                break
            name = name.strip()[:100]
            purpose = responsibility.strip()[:500]
            if not name or not purpose:
                break
            # For Python, unit names may be function/class names or descriptive
            # test-unit labels. Keep all names short and safe for prompt usage.
            if '\n' in name or '\r' in name:
                break
            normalized.append((name, purpose))
        if len(normalized) != len(units):
            continue
        imports = plan.get('imports', '')
        if not isinstance(imports, str):
            imports = ''
        return imports.strip()[:1200], normalized
    raise ValueError('Missing or malformed JSON plan with valid units')


def _read_json_plan(prompt, provider, extension, max_units=16):
    """Plan code with bounded retries for smaller local models.

    Do not fabricate a hardcoded plan: every accepted plan still comes from the
    chosen AI model and must conform to the same schema.
    """
    basic = (
        f'Plan ONE .{extension} file for the following request. '
        'Return ONLY compact valid JSON, with keys "imports" (string) and '
        '"units" (array of objects with "name" and "responsibility" strings). '
        f'Use 2 to {max_units} units; group related small functions if appropriate. '
        'Include requested tests as a final test unit. '
        'Use short names and descriptions. No code or Markdown.\nREQUEST:\n' + prompt
    )
    retries = [
        basic,
        ('Your previous plan was not valid JSON or was cut off. Return a SMALLER, '
         'complete JSON object with exactly the keys "imports" and "units". '
         'Each unit has "name" and "responsibility" string fields. '
         'Use 2-4 compact units while preserving the core requirements and tests. '
         'Do not include prose or fences.\nREQUEST:\n' + prompt),
        ('Return ONLY a compact JSON source-file plan. All JSON punctuation must '
         'be complete. Use 1-3 well-scoped units; include tests if requested. '
         'Keys: "imports", "units"; unit keys: "name", "responsibility". '
         'Do not output code.\nREQUEST:\n' + prompt),
    ]
    last_issue = 'unknown error'
    for attempt, message in enumerate(retries):
        try:
            raw = _ask(
                message, provider,
                system='You plan code files. Reply with one complete valid JSON object only.',
                limit=12000,
            )
            return _parse_code_plan(raw, max_units)
        except (LongformError, ValueError, KeyError, TypeError) as exc:
            last_issue = type(exc).__name__
            report_progress(f'Code plan retry {attempt + 1} of {len(retries)}', 10)
    raise LongformError(
        'The AI did not return a usable code plan after 3 attempts. '
        'For local Ollama models, verify OLLAMA_MAX_TOKENS is at least 2048 '
        f'in the generation worker environment (last error: {last_issue}). '
        'No file was saved.'
    )


def _strip_code(raw):
    value = raw.strip()
    match = re.fullmatch(r'```[^\n]*\n(.*?)\n```', value, flags=re.S)
    return (match.group(1) if match else value).rstrip() + '\n'


def _validate_and_repair_python(raw, provider, *, system, context, limit=26000, attempts=3, check=None):
    """Try syntactic repair of one generated unit without executing any code.

    Repair uses the previous draft and precise SyntaxError diagnostic so the model
    can correct an f-string/quote rather than starting a different implementation.
    All attempts are bounded and independently parsed before acceptance.
    """
    candidate = _strip_code(raw)
    for attempt in range(attempts):
        try:
            validate_source(candidate, 'py')
            if check is not None:
                check(candidate)
            return candidate
        except (LongformError, SyntaxError) as exc:
            diagnostic = str(exc)
            if attempt == attempts - 1:
                raise LongformError(
                    f"Unable to repair generated Python {context} after {attempts} checks: {diagnostic}"
                ) from exc
            candidate = _strip_code(_ask(
                'Repair this Python source, preserving its intended public API, names, '
                'classes, and functionality. Fix the indicated problem; also correct any '
                'other obvious syntax errors. Output only the COMPLETE replacement Python '
                'source for THIS ONE UNIT. Do not add Markdown fences, commentary, or '
                'new unrelated definitions. Do not truncate the output.\n'
                f'UNIT: {context}\nERROR: {diagnostic}\n'
                'SOURCE TO REPAIR:\n' + candidate,
                provider, system=system, limit=limit,
            ))
    raise AssertionError('unreachable')


def _top_level_definitions(source):
    """Names owned by this source fragment. No generated code is executed."""
    tree = ast.parse(source)
    return [node.name for node in tree.body
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))]


def _validate_unique_fragment(source, *, previously_owned, expected=None, reserved=None):
    """Stop cross-unit symbol overwrites before appending a generated fragment."""
    names = _top_level_definitions(source)
    repeated_inside = sorted({name for name in names if names.count(name) > 1})
    overlaps = sorted(set(names) & set(previously_owned))
    if repeated_inside or overlaps:
        raise LongformError('Duplicate top-level definitions: ' + ', '.join(repeated_inside + overlaps))
    if reserved:
        overlaps_reserved = sorted(set(names) & set(reserved))
        if overlaps_reserved:
            raise LongformError('Header defined planned unit names: ' + ', '.join(overlaps_reserved))
    if expected is not None:
        if expected not in names:
            raise LongformError(f'Expected {expected!r}, got {names!r}')
        # Class and function units must be self-contained and must not claim
        # ownership of an additional planned class or shared helper function.
        extras = sorted(set(names) - {expected})
        if extras:
            raise LongformError(f'Unit {expected!r} also defined unrelated names: {extras!r}')
    return names



def _is_test_unit(name, purpose):
    combined = (name + ' ' + purpose).lower()
    return (name.lower().startswith(('unittest_', 'testsuite', 'test_suite'))
            or 'test suite' in combined or 'unittest' in combined)


def _validate_test_fragment(source, *, previously_owned):
    """Allow multiple test classes, but no repeated implementation classes."""
    names = _validate_unique_fragment(source, previously_owned=previously_owned)
    if not names:
        raise LongformError('Test unit contains no definitions.')
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if not node.name.startswith('Test'):
                raise LongformError(f'Test unit generated unrelated class {node.name!r}')
            bases = [ast.unparse(base) for base in node.bases]
            if not any(b == 'TestCase' or b.endswith('.TestCase') for b in bases):
                raise LongformError(f'Test class {node.name!r} must subclass unittest.TestCase')
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith('test_'):
                raise LongformError(f'Test unit generated unrelated function {node.name!r}')
    return names


def _generate_python_by_units(prompt, provider, max_chars):
    imports_hint, units = _read_json_plan(prompt, provider, 'py', max_units=18)
    system = ('Write complete, executable Python source text only, without markdown fences, '
              'end markers, placeholders, omissions, or explanatory prose. '
              'No external actions are executed. Keep definitions independently syntactically valid.')
    header_prompt = (
        'Generate ONLY the opening module docstring, required imports, constants, and '
        'small shared helper functions for one Python module. Do NOT create the planned '
        'classes yet. Only import packages available in ordinary Python unless the user '
        'explicitly requests dependencies. Avoid top-level execution.\n'
        f'HEADER REQUIREMENTS: {imports_hint}\n'
        f'PLANNED UNITS: {json.dumps(units)}\nUSER REQUEST:\n{prompt}'
    )
    header_raw = _ask(header_prompt, provider, system=system, limit=16000)
    reserved = {name for name, _ in units if name.isidentifier()}
    header = _validate_and_repair_python(
        header_raw, provider, system=system, context='module header', limit=18000,
        check=lambda value: _validate_unique_fragment(
            value, previously_owned=(), reserved=reserved),
    )
    output = header.rstrip() + '\n\n'
    owned = set(_top_level_definitions(header))
    completed = []
    for idx, (name, purpose) in enumerate(units):
        is_test = _is_test_unit(name, purpose)
        unit_prompt = (
            f'Generate ONLY implementation unit {idx+1}/{len(units)} named {name!r}.\n'
            f'PURPOSE: {purpose}\n'
            + ('For this TEST SUITE create one or more unittest.TestCase subclasses '
               'named TestSomething, covering the completed utility classes. '
               'Do not create the placeholder suite name or redefine utilities.\n' if is_test else '')
            + 'Output a FULL Python class/function or group of complete definitions. '
            'For tests, prefer unittest.TestCase declarations without running tests at import time. '
            'Never repeat imports or already completed classes. '
            'Do not produce a __main__ block unless it is explicitly part of this unit. '
            'Use other units by name where relevant.\n'
            f'PREVIOUSLY COMPLETED UNITS: {json.dumps(completed)}\n'
            f'COMMON HEADER:\n{header[-3500:]}\n'
            f'ORIGINAL REQUEST:\n{prompt}'
        )
        def _check_unit(candidate):
            if is_test:
                return _validate_test_fragment(candidate, previously_owned=owned)
            if name.isidentifier():
                _validate_unique_fragment(candidate, previously_owned=owned, expected=name)
            else:
                names = _validate_unique_fragment(candidate, previously_owned=owned)
                if not names:
                    raise LongformError('Unit does not contain a complete Python definition')

        # If full-unit syntax repair fails, regenerate a compact complete unit.
        # Never mechanically close strings or save a partial definition.
        try:
            candidate = _validate_and_repair_python(
                _ask(unit_prompt + '\nAim for 30-90 lines. Avoid multiline docstrings.',
                     provider, system=system, limit=18000),
                provider, system=system, context=f'unit {idx+1} ({name})',
                limit=18000, attempts=2, check=_check_unit,
            )
        except LongformError as original_error:
            compact_prompt = (
                (f'Write compact unittest.TestCase classes for test unit {name!r}. '
                 'Use separate TestCase subclasses named TestSomething. Do not redefine '
                 'utility classes or helpers.\n' if is_test else
                 f'Write ONE complete and compact Python definition named {name!r}.\n')
                + f'RESPONSIBILITY: {purpose}\n'
                'Target 30-65 lines, short one-line docstrings, full working methods. '
                'Do not use multiline triple-quoted strings, placeholders, '
                'Markdown, TODOs, or unrelated definitions. Close all strings '
                'and brackets. Output only finished Python source.\n'
                f'OTHER UNITS: {json.dumps(completed)}\nREQUEST: {prompt}'
            )
            try:
                candidate = _validate_and_repair_python(
                    _ask(compact_prompt, provider, system=system, limit=13000),
                    provider, system=system,
                    context=f'compact fallback unit {idx+1} ({name})',
                    limit=13000, attempts=2, check=_check_unit,
                )
            except LongformError as fallback_error:
                raise LongformError(
                    f'Unit {idx+1} ({name}) failed normal and compact generation. '
                    f'Normal: {original_error}. Compact: {fallback_error}'
                ) from fallback_error
        # Validate names again before assembly; this is defensive even if a
        # later change accidentally skips the check callback during repair.
        new_names = _check_unit(candidate)
        owned.update(_top_level_definitions(candidate))
        output += candidate.rstrip() + '\n\n'
        if len(output) > max_chars:
            raise LongformError('Generated source exceeds the configured size limit; no file was saved.')
        completed.append(name)
    validate_source(output, 'py')
    # Reject duplicated definitions, which can silently overwrite prior units.
    tree = ast.parse(output)
    names = [n.name for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise LongformError('Generated Python repeats definitions: ' + ', '.join(duplicates[:8]))
    return output.rstrip() + '\n'


def generate_long_code(prompt, provider, extension, *, max_parts=9, max_chars=210000):
    """Generate planned Python units, or validate a complete one-shot non-Python file.

    No undocumented special completion marker is required. Code is NOT executed.
    """
    if extension == 'py':
        return _generate_python_by_units(prompt, provider, max_chars)
    system = ('Produce one complete source file, without Markdown fences, sentinel tokens, '
              'preambles, or omitted sections. Output only file contents.')
    source = _strip_code(_ask(
        f'Generate one complete .{extension} file. If the request is too large for '
        'a reliable single file, prefer concise working functionality rather than '
        'unfinished output.\nREQUIREMENTS:\n' + prompt,
        provider, system=system, limit=min(max_chars, 36000),
    ))
    validate_source(source, extension)
    return source


def validate_source(source, extension):
    if not source.strip():
        raise LongformError('Generated file is empty.')
    if extension == 'py':
        try:
            ast.parse(source)
        except SyntaxError as exc:
            raise LongformError(f'Generated Python has a syntax error at line {exc.lineno}: {exc.msg}') from exc
    elif extension == 'json':
        try:
            json.loads(source)
        except json.JSONDecodeError as exc:
            raise LongformError(f'Invalid JSON at line {exc.lineno}: {exc.msg}') from exc
    elif extension in {'js','tsx','html','css','sql','yaml','md','txt'}:
        # No execution or misleading claim that the output compiles.
        if '\x00' in source:
            raise LongformError('Generated source contains a null byte.')



def _report_word_bounds(prompt):
    """Explicit whitespace-delimited word limits, including numeric ranges."""
    maxima = [int(number) - (kind.lower() == 'under')
              for kind, number in re.findall(
                  r'\b(maximum(?: of)?|at most|no more than|under|up to|limit(?: to)?|within|exactly)\s+(\d{1,4})\s+words?\b', prompt, re.I)]
    minima = [int(x) for x in re.findall(r'\b(?:exactly|at least|minimum(?: of)?)\s+(\d{1,4})\s+words?\b', prompt, re.I)]
    ranges = re.findall(r'\b(\d{1,4})\s*[-\u2013\u2014]\s*(\d{1,4})\s+words?\b', prompt, re.I)
    ranges += re.findall(r'\bbetween\s+(\d{1,4})\s+and\s+(\d{1,4})\s+words?\b', prompt, re.I)
    for low, high in ranges:
        minima.append(int(low))
        maxima.append(int(high))
    minimum, maximum = max(minima, default=0), min(maxima, default=None)
    if maximum is not None and (maximum < 1 or minimum > maximum):
        raise LongformError('Invalid or conflicting document word limits.')
    return minimum, maximum


def report_word_limit(prompt):
    return _report_word_bounds(prompt)[1]


def _check_report_length(prompt, value, *, reserved_words=0):
    count = len(value.split())
    minimum, maximum = _report_word_bounds(prompt)
    minimum = max(0, minimum - reserved_words)
    maximum = None if maximum is None else maximum - reserved_words
    if maximum is not None and maximum < 0:
        raise LongformError('Word budget is too small for the document template.')
    if count < minimum or (maximum is not None and count > maximum):
        raise LongformError('Requested document word count was not satisfied.')


_SECTION_COUNTS = dict(zip(
    'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen'.split(),
    range(1, 17)))


def _requested_section_count(prompt):
    match = re.search(r'\bexactly\s+(\d{1,3}|' + '|'.join(_SECTION_COUNTS) +
                      r')\s+(?:numbered\s+)?sections?\b', prompt, re.I)
    if not match:
        return None
    value = match.group(1).lower()
    return int(value) if value.isdigit() else _SECTION_COUNTS[value]


def _explicit_section_names(prompt, count):
    """Use an explicit consecutive numbered outline when the request supplies one."""
    if count is None:
        return None
    match = re.search(r'\bexactly\s+(?:\d{1,3}|' + '|'.join(_SECTION_COUNTS) +
                      r')\s+(?:numbered\s+)?sections?\s*:\s*\n', prompt, re.I)
    if not match:
        return None
    headings = []
    for line in prompt[match.end():].splitlines():
        item = re.fullmatch(r'\s*(\d+)[.)]\s+(.+?)\s*', line)
        if not item:
            break
        if int(item.group(1)) != len(headings) + 1:
            raise LongformError('Explicit report outline must be consecutively numbered.')
        headings.append(f'{item.group(1)}. {item.group(2)}')
    if len(headings) != count:
        raise LongformError('Explicit report outline does not match requested section count.')
    return headings


def is_short_report(prompt):
    if _requested_section_count(prompt) is not None:
        return False
    minimum, maximum = _report_word_bounds(prompt)
    if minimum > 200 or (maximum is not None and maximum > 200):
        return False
    limit = report_word_limit(prompt)
    return (limit is not None and limit <= 200) or bool(re.search(r'\b(?:short|brief|concise|one[- ]paragraph)\s+(?:\w+\s+)?(?:report|document|summary|overview|briefing|memo)\b', prompt, re.I))


def _complete_prose(value):
    # Completion metadata is the primary check. Punctuation is a conservative
    # additional heuristic for prose; structured tables and fenced code differ.
    text = value.strip()
    if not text or '\x00' in text or text.count('```') % 2:
        return False
    last = text.splitlines()[-1].strip()
    return bool(re.search(r'[.!?]["\'’”)*\]]*$', last) or last.endswith('|') or last == '```')


def generate_short_report(prompt, provider, *, constraint_prompt=None, reserved_words=0):
    constraints = prompt if constraint_prompt is None else constraint_prompt
    minimum, maximum = _report_word_bounds(constraints)
    minimum = max(0, minimum - reserved_words)
    maximum = None if maximum is None else maximum - reserved_words
    limit = maximum if maximum is not None else max(120, minimum)
    if limit < 1:
        raise LongformError('Word budget is too small for the document template.')
    if limit > 200:
        raise LongformError('Word target exceeds the bounded short-document generation budget.')
    report_progress("Generating short document", 15)
    feedback = ''
    from .naming import wants_generated_title, record_generated_title
    named = wants_generated_title()
    title_instruction = ('Optionally start with one metadata line ARTIFACT_TITLE: followed by a short descriptive title (3–6 words, no extension), then a newline and the document. The metadata line is not part of the document or its word count. Do not include instruction words in the title. ' if named else '')
    # No outline or extra sections. Validate the whole returned body.
    length = (f'exactly {limit} words' if minimum == limit else
              f'between {minimum} and {limit} words' if minimum else f'at most {limit} words')
    for attempt in range(2):
        try:
            value = _ask(
                f'Write one complete concise document, {length} total. '
                'Use only facts supplied in the request when it asks for facts only. '
                'Do not add speculative configuration, measurements or citations. '
                'Finish every sentence. ' + title_instruction + 'Return the requested document body with no other commentary.\n' + feedback + 'REQUEST:\n' + prompt,
                provider, system='Write concise complete documents. Preserve supplied facts.',
                limit=8000, output_tokens=(256 if limit <= 120 else 512) + (32 if named else 0))
            title = ''
            if named:
                match = re.match(r'^ARTIFACT_TITLE:[ \t]*([^\r\n]{1,200})\r?\n', value)
                if match:
                    title = match.group(1)
                    value = value[match.end():].lstrip('\r\n')
                if re.search(r'(?m)^ARTIFACT_TITLE:', value):
                    raise LongformError('Invalid document title metadata.')
            feedback = f'Previous draft had {len(value.split())} words. Correct the length and finish the prose.\n'
            _check_report_length(constraints, value, reserved_words=reserved_words)
            if len(value.split()) > limit or not _complete_prose(value):
                raise LongformError('Short document length or completion validation failed.')
            record_generated_title(title)
            report_progress("Short document validated — assembling file", 90)
            return value.strip() + '\n'
        except LongformError:
            if attempt == 1:
                raise
            if not feedback:
                feedback = 'Previous response was incomplete. Return a complete, concise draft.\n'
    raise AssertionError('unreachable')


def _section_word_budget(remaining_min, remaining_max, slots):
    """Flexible section bounds, with a hard reservation for later sections.

    The final section absorbs the remaining document constraint. The complete
    document is still checked against the original minimum/maximum; no padding
    or truncation is used to manufacture a passing result.
    """
    average_min = (remaining_min + slots - 1) // slots
    if remaining_max is None:
        return max(1, average_min), None, max(1, average_min)
    reserve = 2
    if remaining_max < reserve * slots:
        raise LongformError('Word budget is too small for the remaining report sections.')
    if slots == 1:
        low = max(reserve, remaining_min)
        high = remaining_max
        return low, high, (low + high) // 2
    average_max = remaining_max // slots
    low = max(reserve, min(8, average_min // 2))
    high = min(remaining_max - reserve * (slots - 1), average_max + max(3, average_max // 2))
    low = min(low, high)
    target = min(high, max(low, (average_min + average_max) // 2))
    return low, high, target


def _read_report_outline(raw, *, allow_wrapped):
    candidate = _remove_fences(raw)
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        if not allow_wrapped or '{' not in candidate:
            raise
        payload = candidate[candidate.index('{'):]
        plan, end = json.JSONDecoder().raw_decode(payload)
        tail = payload[end:]
        if '{' in tail or '}' in tail:
            raise ValueError('Ambiguous report outline') from None
        return plan


def generate_report_sections(prompt, provider, *, max_sections=16, require_table=False,
                             constraint_prompt=None):
    """
    Generate long Word/PDF reports in bounded sections.

    An oversized section is retried independently.
    Previously generated sections are preserved in memory.
    No generated content is executed.
    """
    sys = (
        "You write precise, well-structured technical reports. "
        "For outlines, return valid JSON only. "
        "Never invent measurements, citations, or external facts."
    )

    from .document_quality import (
        DocumentQualityError, markdown_heading_levels, normalize_sections,
        plain_heading, section_heading_key,
    )
    constraints = prompt if constraint_prompt is None else constraint_prompt
    minimum, maximum = _report_word_bounds(constraints)
    count = _requested_section_count(constraints)
    if count is not None and not 1 <= count <= max_sections:
        raise LongformError('Requested section count exceeds the supported range.')
    explicit = _explicit_section_names(constraints, count)

    def validate_names(names):
        if not isinstance(names, list) or not 1 <= len(names) <= max_sections:
            raise ValueError('Invalid outline')
        if count is not None and len(names) != count:
            raise ValueError('Incorrect section count')
        if any(not isinstance(name, str) or len(name) > 150 or
               '\n' in name or '\r' in name for name in names):
            raise ValueError('Invalid section heading type or length')
        names = [plain_heading(name) for name in names]
        keys = [section_heading_key(name) for name in names]
        if any(not key for key in keys) or len(set(keys)) != len(keys):
            raise ValueError('Empty, numeric-only or duplicate section heading')
        return names

    if explicit is not None:
        try:
            explicit = validate_names(explicit)
        except ValueError as exc:
            raise LongformError('Invalid explicit report outline.') from exc

    report_progress("Planning report outline", 12)
    hosted_report = provider in HOSTED_TEXT_PROVIDERS
    outline_tokens = 768 if hosted_report else 512
    retry_feedback = ''
    for attempt in range(3):
        budget_too_small = False
        try:
            if explicit is not None:
                request = ('Return ONLY one JSON object with a descriptive string "title" '
                           'for the report. The user supplied the section headings; do not '
                           'generate or change them.\nREQUEST:\n' + prompt)
            else:
                requirement = (f"Use exactly {count} sections. " if count is not None else
                               f"Use 1 to {max_sections} sections, proportional to requested length. ")
                request = ('Create an outline for the requested report. '
                           'Return one JSON object with "title" and "sections". '
                           '"sections" must be an array of unique descriptive string headings, '
                           'not numbers, objects or repeated names. ' + requirement +
                           'Do not include section bodies or Markdown fences.\nREQUEST:\n' + prompt)
            if attempt:
                request = ('Correct the invalid previous outline. Return valid JSON only. ' +
                           retry_feedback + '\n' + request)
            raw = _ask(request, provider, system=sys, limit=8000, output_tokens=outline_tokens)
            plan = _read_report_outline(raw, allow_wrapped=hosted_report)
            if not isinstance(plan, dict) or not isinstance(plan.get('title'), str):
                raise ValueError('Invalid title')
            title = plain_heading(plan['title'])
            if not title or len(title) > 130 or '\n' in title or '\r' in title:
                raise ValueError('Invalid title')
            names = explicit if explicit is not None else validate_names(plan['sections'])
            overhead = len(' '.join([title] + names).split())
            remaining_max = None if maximum is None else maximum - overhead
            remaining_min = max(0, minimum - overhead)
            if remaining_max is not None and remaining_max < 2 * len(names):
                budget_too_small = True
                raise ValueError('Outline leaves too little room for section bodies.')
            break
        except (LongformError, ValueError, KeyError, TypeError) as exc:
            if attempt == 2:
                if isinstance(exc, LongformOutputLimitError):
                    raise LongformError('The report outline reached the model output limit after 3 attempts.') from exc
                raise LongformError('Model returned an invalid report outline after 3 attempts.') from exc
            if hosted_report and isinstance(exc, LongformOutputLimitError):
                outline_tokens = min(2048, outline_tokens + 512)
            retry_feedback = (
                'Shorten the report title or generated headings to leave enough words '
                'for every section body; keep all user-supplied headings unchanged.'
                if budget_too_small else ''
            )

    report_progress(f"Outline ready — {len(names)} sections", 15)
    sections = []

    for index, heading in enumerate(names, start=1):
        report_progress(f"Generating section {index} of {len(names)}: {str(heading)[:75]}", 15 + ((index-1) * 75 // len(names)))
        last_error = None
        body = None

        # Use a flexible range rather than enforcing equal-length sections.
        slots = len(names) - index + 1
        section_min, section_max, target = _section_word_budget(remaining_min, remaining_max, slots)
        previous_words = None
        output_tokens = 1024 if hosted_report else 768
        # Retry the current section, not the whole report. Tell the model what
        # was wrong with its previous attempt, including the measured count.
        for attempt in range(3):
            reduce_tokens = False
            if section_max is None:
                word_target = max(section_min, [300, 200, 120][attempt])
                length_instruction = f"Approximately {word_target} words; do not exceed the target by more than 20%."
            else:
                word_target = target
                length_instruction = (f"Between {section_min} and {section_max} words "
                                      f"in the section body, aiming for {word_target}. "
                                      "Do not exceed the maximum.")
            feedback = ''
            if last_error is not None:
                measured = f' The previous draft had {previous_words} words.' if previous_words is not None else ''
                feedback = (f"Previous attempt failed validation: {last_error}.{measured} "
                            "Correct only this section using supplied facts; do not pad or invent details.\n")

            section_prompt = (
                f"Write section {index} of {len(names)}.\n"
                f"SECTION TITLE: {heading}\n"
                f"TARGET LENGTH: {length_instruction}\n"
                + feedback +
                "Use substantive, relevant paragraphs. "
                "Be concise and avoid repetition. "
                "Do not write other sections or repeat the section title. "
                "Do not include Markdown fences. "
                "Never fabricate measurements, test results "
                "or source citations. For facts-only requests do not add unsupported project details.\n"
                f"REPORT OUTLINE: {json.dumps(names)}\n"
                f"ORIGINAL REQUEST:\n{prompt}"
            )

            try:
                candidate = _ask(
                    section_prompt,
                    provider,
                    system=(
                        "You are a technical report author. "
                        "Write only the requested section body."
                    ),
                    limit=9000,
                    output_tokens=output_tokens,
                )

                previous_words = len(candidate.split())
                if maximum is None and len(candidate.strip()) < 100:
                    raise LongformError("Generated section was too short.")
                if not _complete_prose(candidate):
                    raise LongformError("Generated section appears incomplete.")
                _, checked = normalize_sections(title, [{'heading': heading, 'body': candidate}],
                                                allow_compact=maximum is not None)
                candidate = checked[0]['body']
                if (maximum is None and len(candidate) < 60) or not _complete_prose(candidate):
                    raise LongformError("Normalized section is too short or incomplete.")
                if section_heading_key(candidate.splitlines()[0]) == section_heading_key(heading):
                    raise LongformError("Section body repeats its heading.")
                if count is not None and any(level <= 2 for level in markdown_heading_levels(candidate)):
                    raise LongformError("Section body contains an unexpected top-level heading.")
                words = len(candidate.split())
                previous_words = words
                if words < max(1, section_min):
                    raise LongformError("Generated section did not satisfy its word budget.")
                if section_max is not None and words > section_max:
                    reduce_tokens = True
                    raise LongformError("Generated section did not satisfy its word budget.")
                body = candidate
                break

            except (LongformError, DocumentQualityError) as exc:
                last_error = exc
                if hosted_report and isinstance(exc, LongformOutputLimitError):
                    output_tokens = min(2048, output_tokens + 512)
                elif reduce_tokens:
                    output_tokens = max(384, output_tokens - 256)

        if body is None:
            raise LongformError(
                f"Section {index}/{len(names)} "
                f"({heading}) failed after 3 attempts: "
                f"{last_error}"
            )

        sections.append({
            "heading": heading,
            "body": body,
        })
        used = len(body.split())
        remaining_min = max(0, remaining_min - used)
        if remaining_max is not None:
            remaining_max -= used
        report_progress(f"Completed section {index} of {len(names)}", 15 + (index * 75 // len(names)))

    if require_table:
        from .pdf_table_requirements import ensure_pdf_tables
        try:
            sections = ensure_pdf_tables(
                prompt, sections, provider, constraint_prompt=constraints,
                ask=lambda *args, **kwargs: _ask(*args, **kwargs, output_tokens=768),
                report_title=title, max_report_words=maximum)
        except ValueError as exc:
            raise LongformError(str(exc)) from exc

    try:
        title, sections = normalize_sections(title, sections, allow_compact=maximum is not None)
    except DocumentQualityError as exc:
        raise LongformError(str(exc)) from exc
    if count is not None and (len(sections) != count or any(
            any(level <= 2 for level in markdown_heading_levels(section['body'])) for section in sections)):
        raise LongformError('Report does not satisfy its requested section structure.')
    if any(not _complete_prose(section['body']) for section in sections):
        raise LongformError('Report includes an incomplete section.')
    _check_report_length(constraints, ' '.join([title] + [s['heading'] + ' ' + s['body'] for s in sections]))
    report_progress("All sections generated — assembling document", 92)
    return title, sections
