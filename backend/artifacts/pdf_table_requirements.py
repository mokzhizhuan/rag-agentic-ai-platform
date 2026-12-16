"""PDF-only output contract for tables explicitly requested by the user.

Only inspects generated Markdown; it never executes model content or modifies
another output format. The renderer remains the authority for table layout.
"""
import re


_TABLE_REQUEST = re.compile(r'\b(?:table|tables|tabular|matrix)\b', re.I)
_SEPARATOR = re.compile(r'^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$')
_WORD = re.compile(r'[a-z][a-z0-9_-]*', re.I)
_STOP = {'a', 'an', 'the', 'include', 'add', 'create', 'with', 'for', 'and',
         'of', 'to', 'in', 'at', 'on', 'this', 'that', 'should', 'be', 'as'}


def table_requested(prompt):
    """Explicit tabular deliverable, not an implied need inferred from topic."""
    return bool(_TABLE_REQUEST.search(str(prompt)))


def count_tables(body):
    """Count genuine Markdown table blocks accepted by document_quality._blocks.

    Avoid treating prose containing pipes or a plain bulleted list as a table.
    """
    from .document_quality import _blocks
    return sum(1 for block in _blocks(str(body))
               if block[0] == 'table' and len(block[1]) >= 3
               and len(block[1][0]) >= 2
               and all(any(str(cell).strip() for cell in row)
                       for row in block[1][1:]))


def _target_section(sections, prompt):
    """Match table subject to a section title; ignore generic words like 'table'."""
    terms = []
    for match in re.finditer(r'\b(?:[a-z][a-z0-9-]*\s+){0,5}(?:table|matrix)\b',
                             str(prompt).lower()):
        prefix = match.group(0).rsplit(' ', 1)[0]
        terms.extend(w for w in _WORD.findall(prefix) if w not in _STOP)
    # Also consider keywords in section headings, rather than hardcoding domains.
    scores = []
    for index, section in enumerate(sections):
        heading = str(section.get('heading', '')).lower()
        words = set(_WORD.findall(heading))
        score = 3 * sum(t in words for t in terms)
        score += 2 if {'table', 'assessment', 'comparison', 'matrix'} & words else 0
        score -= 3 if {'conclusion', 'summary', 'references', 'appendix'} & words else 0
        scores.append(score)
    if not scores:
        raise ValueError('No report sections available for the requested table.')
    return max(range(len(scores)), key=lambda i: (scores[i], -i))


def ensure_pdf_tables(prompt, sections, provider, *, ask, constraint_prompt=None,
                      report_title='', max_report_words=None):
    """Preserve existing tables or restore a missing explicitly requested one.

    `ask` is the caller's existing bounded model adapter. At most two extra
    requests are made, and no generated artifact is saved on recovery failure.
    """
    constraints = prompt if constraint_prompt is None else constraint_prompt
    if not table_requested(constraints) or any(count_tables(s.get('body', '')) for s in sections):
        return sections
    idx = _target_section(sections, constraints)
    original = str(sections[idx].get('body', '')).strip()
    heading = str(sections[idx].get('heading', '')).strip()
    if not original or not heading:
        raise ValueError('Cannot restore a table without a substantive section.')
    remaining_word_budget = None
    if max_report_words is not None:
        retained = [str(report_title)]
        for index, section in enumerate(sections):
            retained.append(str(section.get('heading', '')))
            if index != idx:
                retained.append(str(section.get('body', '')))
        remaining_word_budget = max_report_words - len(' '.join(retained).split())
    prompt_text = (
        'Revise only this report section to satisfy the user\'s explicitly requested table.\n'
        'Keep its existing factual content and qualifications. Turn relevant listed items '
        'into a REAL Markdown table with a header row, a delimiter row using |---|---|, '
        'and data rows. At least two columns and two data rows are required. '
        'Preserve any specified number of items, risk severities, field names, and '
        'mitigations from the user request and existing draft. Do not invent findings, '
        'measurements, citations, or unprovided facts. Keep the section introduction '
        'short and keep all other important content. Do not use code fences.\n'
        f'FULL USER REQUEST:\n{str(prompt)[:3500]}\n'
        f'SECTION HEADING: {heading}\n'
        f'EXISTING SECTION BODY:\n{original[:9500]}'
    )
    if remaining_word_budget is not None:
        prompt_text += (
            f'\nThe replacement section body must fit the remaining word budget of '
            f'{max(0, remaining_word_budget)} words. Do not exceed it.'
        )
    for _attempt in range(2):
        try:
            candidate = str(ask(prompt_text, provider,
                                system=('You write safe, document-grounded report sections. '
                                        'Return ONLY a complete Markdown section body with a '
                                        'properly formatted Markdown table.'),
                                limit=12000)).strip()
        except ValueError:
            prompt_text = (
                'Your previous response was incomplete. Return the COMPLETE section body '
                'again with the requested valid Markdown table.\n' + prompt_text
            )[:15000]
            continue
        candidate = re.sub(r'^```(?:markdown|md)?\s*\n|\n```\s*$', '', candidate,
                           flags=re.I).strip()
        within_budget = (remaining_word_budget is None or
                         len(candidate.split()) <= remaining_word_budget)
        sufficient_body = (remaining_word_budget is not None or len(candidate) >= 100)
        if sufficient_body and count_tables(candidate) and within_budget:
            result = list(sections)
            result[idx] = {**sections[idx], 'body': candidate}
            return result
        prompt_text = (
            'Your prior response omitted a valid Markdown table or exceeded the remaining word budget. '
            'Return the COMPLETE section body again, including the literal '
            'Markdown header separator, for example:\n'
            '| Field | Description |\n|---|---|\n| Item A | Explanation |\n'
            '| Item B | Explanation |\n'
            'Use the requested subject and preserve all relevant existing facts. '
            + (f'The body must be no more than {remaining_word_budget} words to fit the remaining word budget.\n'
               if remaining_word_budget is not None else '\n') +
            prompt_text
        )[:15000]
    raise ValueError('The PDF request requires a table, but the model did not '
                     'return a valid Markdown table after two repair attempts. '
                     'No PDF was saved.')
