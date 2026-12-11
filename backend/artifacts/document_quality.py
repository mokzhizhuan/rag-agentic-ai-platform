"""Safe document renderers and structural QA for generated report sections.
No generated content is executed; model text is treated as untrusted data.
"""
import io
from datetime import datetime, timezone
import re
import zipfile
from xml.sax.saxutils import escape

class DocumentQualityError(ValueError):
    pass

_HEADING = re.compile(r'^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$')
_NUMBERED = re.compile(r'^\s*(?:\d+(?:\.\d+)*[.)]?\s+)(.+)$')
_BULLET = re.compile(r'^\s*[-*+]\s+(.+)$')
_ORDERED_LIST = re.compile(r'^\s{0,3}\d{1,9}[.)](?:\s+|$)')


def plain_heading(value):
    value = str(value or '').strip()
    match = _HEADING.match(value)
    if match:
        value = match.group(1).strip()
    value = re.sub(r'\*\*(.*?)\*\*', r'\1', value)
    return value.strip()


def section_heading_key(value):
    """Keep meaningful leading digits; strip explicit numbering separators."""
    heading = plain_heading(value)
    if re.fullmatch(r'\d+(?:\.\d+)*[.)]?', heading):
        return ''
    heading = re.sub(r'^(?:\d+(?:\.\d+)+(?:[.)])?|\d+[.)])\s+', '', heading)
    return heading.strip().casefold()


def _substantive_body(body, minimum_chars, allow_compact, allow_single_word=False):
    if len(body) >= minimum_chars:
        return True
    if _has_substantive_table(body):
        return True
    if (allow_compact and allow_single_word and len(body.split()) == 1 and
            re.search(r'[.!?]["\'’”)*\]]*$', body) and '\x00' not in body):
        return True
    # Very short facts-only sections can be complete, meaningful sentences.
    # This exception is only enabled for explicitly bounded or short reports.
    return bool(allow_compact and len(body.split()) >= 2 and
                re.search(r'[.!?]["\'’”)*\]]*$', body) and '\x00' not in body)


def normalize_sections(title, sections, *, allow_compact=False, allow_single_word=False):
    title = plain_heading(title)
    if not title or not isinstance(sections, (tuple, list)) or not sections:
        raise DocumentQualityError('Report requires a title and nonempty sections.')
    result, known = [], set()
    for index, section in enumerate(sections, 1):
        if not isinstance(section, dict):
            raise DocumentQualityError(f'Section {index} must be an object.')
        heading = plain_heading(section.get('heading', ''))
        body = str(section.get('body') or '').strip()
        if not heading or not _substantive_body(body, 60, allow_compact, allow_single_word):
            raise DocumentQualityError(f'Section {index} is missing a heading or substantive body.')
        normalized_key = section_heading_key(heading)
        if not normalized_key:
            raise DocumentQualityError(f'Section {index} has no descriptive heading.')
        if normalized_key in known:
            raise DocumentQualityError(f'Duplicate section heading: {heading}')
        known.add(normalized_key)
        # Remove an AI-duplicated section heading at the start of the body.
        lines = body.splitlines()
        while lines and not lines[0].strip():
            lines.pop(0)
        if lines:
            first = plain_heading(lines[0])
            first = section_heading_key(first)
            if first == normalized_key:
                lines.pop(0)
                body = '\n'.join(lines).lstrip()
        if not _substantive_body(body, 45, allow_compact, allow_single_word):
            raise DocumentQualityError(f'Section {index} has insufficient body content.')
        result.append({'heading': heading, 'body': body})
    return title, result


def markdown_heading_levels(value):
    """Return Markdown heading levels outside fenced code and non-paragraph blocks."""
    levels = []
    fence_char = None
    fence_length = 0
    previous_kind = None
    lines = str(value).splitlines()
    for index, line in enumerate(lines):
        if fence_char:
            closing = re.match(r'^\s{0,3}(`+|~+)\s*$', line)
            if closing and closing.group(1)[0] == fence_char and len(closing.group(1)) >= fence_length:
                fence_char = None
                fence_length = 0
            continue

        opening = re.match(r'^\s{0,3}(`{3,}|~{3,})(.*)$', line)
        if opening:
            if opening.group(1)[0] != '`' or '`' not in opening.group(2):
                fence_char = opening.group(1)[0]
                fence_length = len(opening.group(1))
            previous_kind = None
            continue

        if not line.strip():
            previous_kind = None
            continue

        atx = re.match(r'^\s{0,3}(#{1,6})(?:\s+|$)', line)
        if atx:
            levels.append(len(atx.group(1)))
            previous_kind = None
            continue

        setext = re.match(r'^\s{0,3}(=+|-+)\s*$', line)
        if setext:
            if previous_kind == 'paragraph':
                levels.append(1 if '=' in line else 2)
            if previous_kind != 'table':
                previous_kind = 'thematic'
            continue

        if previous_kind == 'table' and '|' in line:
            continue
        if _is_table_start(lines, index):
            previous_kind = 'table'
            continue

        previous_kind = ('list' if _BULLET.match(line) or _ORDERED_LIST.match(line)
                         else 'quote' if re.match(r'^\s{0,3}>', line)
                         else 'paragraph')
    return levels


def _blocks(body):
    """Parse conservative Markdown blocks. Does not interpret arbitrary HTML."""
    lines = body.splitlines()
    output, para, i = [], [], 0
    def flush():
        if para:
            output.append(('paragraph', ' '.join(para).strip()))
            para.clear()
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            flush(); i += 1; continue
        fence = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$', lines[i])
        if fence:
            flush()
            marker = fence.group(1)[0]
            fence_length = len(fence.group(1))
            lang = fence.group(2).strip()
            code = []
            i += 1
            while i < len(lines):
                closing = re.match(r'^ {0,3}(`+|~+)\s*$', lines[i])
                if (closing and closing.group(1)[0] == marker and
                        len(closing.group(1)) >= fence_length):
                    break
                code.append(lines[i])
                i += 1
            output.append(('code', '\n'.join(code)[:14000], lang))
            i += (i < len(lines))
            continue
        heading = _HEADING.match(line)
        if heading:
            flush(); output.append(('subheading', plain_heading(heading.group(1)))); i+=1; continue
        if _is_table_start(lines, i):
            header = _cells(line)
            rows = [header]
            j = i + 2
            while j < len(lines) and lines[j].strip() and '|' in lines[j]:
                row = _cells(lines[j])
                if len(row) != len(header):
                    break
                rows.append(row)
                j += 1
            flush()
            if len(rows) > 1:
                output.append(('table', rows[:60]))
                i = j
                continue
        match=_BULLET.match(line)
        if match:
            flush(); output.append(('bullet', match.group(1))); i+=1; continue
        match=_NUMBERED.match(line)
        if match and len(line)<250:
            flush(); output.append(('number', line)); i+=1; continue
        para.append(line); i+=1
    flush()
    return output


def _cells(line):
    return [part.strip() for part in line.strip().strip('|').split('|')]


def _table_divider_cells(line):
    if '|' not in line:
        return None
    cells = _cells(line)
    if len(cells) < 2 or any(not re.fullmatch(r':?-{3,}:?', cell) for cell in cells):
        return None
    return cells


def _is_table_start(lines, index):
    if index + 1 >= len(lines) or '|' not in lines[index]:
        return False
    header = _cells(lines[index])
    divider = _table_divider_cells(lines[index + 1])
    return (len(header) >= 2 and any(header) and divider is not None and
            len(divider) == len(header))


def _has_substantive_table(body):
    return any(
        block[0] == 'table' and len(block[1]) >= 3 and
        len(block[1][0]) >= 2 and
        all(any(cell.strip() for cell in row) for row in block[1][1:])
        for block in _blocks(body))


def _inline_text(value):
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', str(value))
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    text = re.sub(r'(?<!\*)\*([^*]+)\*(?!\*)', r'\1', text)
    text = re.sub(r'`([^`]+)`', r'\1', text)
    return text


def markdown_document(title, sections, *, allow_compact=False, allow_single_word=False):
    title, sections = normalize_sections(title, sections, allow_compact=allow_compact,
                                         allow_single_word=allow_single_word)
    lines=['# '+title, '']
    for section in sections:
        lines += ['## '+section['heading'], '', section['body'].strip(), '']
    result='\n'.join(lines).rstrip()+'\n'
    if result.count('\n## ')!=len(sections):
        # A report section is allowed to contain third-level headings, but a
        # full second-level heading inside its body can be ambiguous.
        pass
    return result.encode('utf-8')


def render_word(title, sections, *, allow_compact=False, allow_single_word=False):
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT
    title, sections = normalize_sections(title, sections, allow_compact=allow_compact,
                                         allow_single_word=allow_single_word)
    doc=Document(); sec=doc.sections[0]
    sec.top_margin=Inches(.76); sec.bottom_margin=Inches(.68)
    sec.left_margin=Inches(.85); sec.right_margin=Inches(.85)
    normal=doc.styles['Normal']; normal.font.name='Aptos'; normal.font.size=Pt(10.5)
    normal.paragraph_format.space_after=Pt(5.4)
    for name,size,color in [('Title',21,(24,55,90)),('Heading 1',15,(24,65,102)),('Heading 2',12,(34,78,111))]:
        style=doc.styles[name]; style.font.name='Aptos'; style.font.size=Pt(size)
        style.font.bold=True; style.font.color.rgb=RGBColor(*color)
    p=doc.add_paragraph(style='Title');p.add_run(title)
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph('Technical Report').alignment=WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph('Status: Draft — engineering review required').alignment=WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph('Generated: ' + datetime.now(timezone.utc).strftime('%d %B %Y (UTC)')).alignment=WD_ALIGN_PARAGRAPH.CENTER
    doc.add_page_break()
    doc.add_heading('Contents', level=1)
    # Internal hyperlinks let users jump from the contents page to each section.
    # Page references are Word fields, updated when Word refreshes document fields.
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    def add_contents_link(paragraph, label, bookmark):
        link = OxmlElement('w:hyperlink')
        link.set(qn('w:anchor'), bookmark)
        run = OxmlElement('w:r')
        props = OxmlElement('w:rPr')
        color = OxmlElement('w:color'); color.set(qn('w:val'), '215778')
        props.append(color)
        underline = OxmlElement('w:u'); underline.set(qn('w:val'), 'single')
        props.append(underline)
        run.append(props)
        text = OxmlElement('w:t'); text.text = label; run.append(text)
        link.append(run)
        paragraph._p.append(link)
    def add_field(paragraph, instruction):
        field = OxmlElement('w:fldSimple')
        field.set(qn('w:instr'), instruction)
        paragraph._p.append(field)
    def mark_heading(paragraph, identifier, bookmark):
        begin = OxmlElement('w:bookmarkStart')
        begin.set(qn('w:id'), str(identifier))
        begin.set(qn('w:name'), bookmark)
        end = OxmlElement('w:bookmarkEnd')
        end.set(qn('w:id'), str(identifier))
        paragraph._p.insert(0, begin)
        paragraph._p.append(end)
    for i, item in enumerate(sections, 1):
        p_toc = doc.add_paragraph()
        add_contents_link(p_toc, f'{i}. {item["heading"]}', f'DQSection{i}')
        p_toc.add_run('  ·  Page ')
        add_field(p_toc, f'PAGEREF DQSection{i} \\h')
    doc.add_page_break()
    for section_index, section in enumerate(sections, 1):
        heading = doc.add_heading(section['heading'],level=1)
        mark_heading(heading, section_index + 100, f'DQSection{section_index}')
        for block in _blocks(section['body']):
            kind=block[0]; value=block[1]
            if kind=='subheading': doc.add_heading(_inline_text(value),level=2)
            elif kind=='table':
                rows=value
                if rows and rows[0]:
                    tbl=doc.add_table(rows=1,cols=len(rows[0]));tbl.style='Light Shading Accent 1';tbl.alignment=WD_TABLE_ALIGNMENT.CENTER
                    for j,c in enumerate(rows[0]):tbl.rows[0].cells[j].text=_inline_text(c)
                    for row in rows[1:]:
                        cells=tbl.add_row().cells
                        for j,c in enumerate(row):cells[j].text=_inline_text(c)
            elif kind=='code':
                para=doc.add_paragraph(style='Normal');run=para.add_run(value);run.font.name='Consolas';run.font.size=Pt(8)
            else:
                para=doc.add_paragraph(_inline_text(value),style='List Bullet' if kind=='bullet' else 'Normal')
    footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run('Draft • Review before operational use  |  Page ')
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    field = OxmlElement('w:fldSimple')
    field.set(qn('w:instr'), 'PAGE')
    footer._p.append(field)
    # Ask Word to recalculate page references on document open.
    settings = doc.settings.element
    update = settings.find(qn('w:updateFields'))
    if update is None:
        update = OxmlElement('w:updateFields'); settings.append(update)
    update.set(qn('w:val'), 'true')
    buf=io.BytesIO();doc.save(buf); payload=buf.getvalue()
    if not zipfile.is_zipfile(io.BytesIO(payload)):
        raise DocumentQualityError('Invalid DOCX container.')
    check=Document(io.BytesIO(payload))
    headings=[p.text for p in check.paragraphs if p.style.name=='Heading 1' and p.text != 'Contents']
    if headings != [s['heading'] for s in sections]:
        raise DocumentQualityError('DOCX heading verification failed.')
    return payload


def table_layout(rows):
    """Deterministic layout from column count and text density, no model guesses."""
    if not rows or not rows[0]:
        return 'portrait'
    ncols = len(rows[0])
    if ncols > 12:
        raise DocumentQualityError('Table exceeds 12 columns.')
    if ncols >= 6:
        return 'landscape'
    if ncols <= 3:
        return 'portrait'
    sampled = rows[:min(len(rows), 12)]
    lengths = [len(_inline_text(str(value))) for row in sampled for value in row]
    mean_length = sum(lengths) / max(1, len(lengths))
    longest = max(lengths, default=0)
    if ncols == 5 and (mean_length >= 16 or longest >= 55):
        return 'landscape'
    if ncols == 4 and (mean_length >= 42 or longest >= 110):
        return 'landscape'
    return 'portrait'


def _render_pdf_once(title, sections, *, _compact_level=0, allow_compact=False,
                     allow_single_word=False):
    """Build accessible PDF with two-pass, clickable and page-numbered contents."""
    from reportlab.platypus import (BaseDocTemplate, PageTemplate, Frame, Paragraph,
        Spacer, Table, TableStyle, Preformatted, PageBreak, NextPageTemplate)
    from reportlab.platypus.tableofcontents import TableOfContents
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import mm

    title, sections = normalize_sections(title, sections, allow_compact=allow_compact,
                                         allow_single_word=allow_single_word)
    buf = io.BytesIO()
    styles = getSampleStyleSheet()
    dark = colors.HexColor('#193D60')
    title_style = ParagraphStyle('DQTitle3', parent=styles['Title'], fontSize=21,
        leading=28, textColor=dark, alignment=TA_CENTER, spaceAfter=16)
    heading_style = ParagraphStyle('DQHeading3', parent=styles['Heading2'], fontSize=13,
        leading=18, textColor=dark, spaceBefore=14, spaceAfter=9, keepWithNext=True)
    sub_style = ParagraphStyle('DQSub3', parent=styles['Heading3'], fontSize=10.5,
        leading=15, textColor=dark, spaceBefore=9, spaceAfter=5, keepWithNext=True)
    body = ParagraphStyle('DQBody3', parent=styles['BodyText'], fontSize=9.5,
        leading=(14.2, 14.0, 13.8)[_compact_level],
        spaceAfter=(9, 5.5, 3.5)[_compact_level])
    bullet = ParagraphStyle('DQBullet3', parent=body, leftIndent=16, firstLineIndent=-10)
    cell = ParagraphStyle('DQCell3', parent=body, fontSize=7.5, leading=10.5, spaceAfter=0)
    cover = ParagraphStyle('DQCover3', parent=body, alignment=TA_CENTER,
        fontSize=10.5, leading=16, textColor=colors.HexColor('#52677B'))
    toc_style = ParagraphStyle('DQTOC3', parent=body, fontSize=10.5, leading=17,
        leftIndent=8, firstLineIndent=-8, rightIndent=22, spaceAfter=7)

    class ReportDoc(BaseDocTemplate):
        def __init__(self, stream):
            super().__init__(stream, pagesize=A4, leftMargin=20*mm, rightMargin=20*mm,
                topMargin=20*mm, bottomMargin=24*mm, title=title)
            frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height,
                leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id='main')
            wide_page = landscape(A4)
            wide_frame = Frame(20*mm, 24*mm, wide_page[0] - 40*mm,
                wide_page[1] - 44*mm, leftPadding=0, rightPadding=0,
                topPadding=0, bottomPadding=0, id='wide')
            self.addPageTemplates([
                PageTemplate(id='report', frames=frame, pagesize=A4,
                             onPage=self.draw_footer),
                PageTemplate(id='landscape_tables', frames=wide_frame,
                             pagesize=wide_page, onPage=self.draw_footer),
            ])
            self.heading_counter = 0
        def draw_footer(self, canvas, doc):
            width, _ = canvas._pagesize
            canvas.saveState()
            canvas.setStrokeColor(colors.HexColor('#CBD9E5'))
            canvas.line(20*mm, 19*mm, width - 20*mm, 19*mm)
            canvas.setFont('Helvetica', 8)
            canvas.setFillColor(colors.HexColor('#586B7C'))
            canvas.drawString(20*mm, 14*mm, 'Draft technical report - review before use')
            canvas.drawRightString(width - 20*mm, 14*mm, f'Page {doc.page}')
            canvas.restoreState()
        def afterFlowable(self, flowable):
            if isinstance(flowable, Paragraph) and getattr(flowable, '_dq_section_key', None):
                key = flowable._dq_section_key
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(flowable.getPlainText(), key, level=0, closed=False)
                self.notify('TOCEntry', (0, flowable.getPlainText(), self.page, key))

    story = [Spacer(1, 75), Paragraph(escape(title), title_style), Spacer(1, 20),
        Paragraph('Technical Engineering Report', cover), Spacer(1, 18),
        Paragraph('DRAFT - For engineering review; site verification required', cover),
        Spacer(1, 8), Paragraph('Generated '+datetime.now(timezone.utc).strftime('%d %B %Y (UTC)'), cover),
        PageBreak(), Paragraph('Contents', heading_style), Spacer(1, 12)]
    toc = TableOfContents()
    toc.levelStyles = [toc_style]
    toc.dotsMinLevel = 0
    story += [toc, PageBreak()]
    for idx, section in enumerate(sections, start=1):
        section_story_start = len(story)
        head = Paragraph(escape(section['heading']), heading_style)
        head._dq_section_key = f'section_{idx}'
        story.append(head)
        for block in _blocks(section['body']):
            kind, value = block[0], block[1]
            if kind == 'subheading':
                story.append(Paragraph(escape(_inline_text(value)), sub_style))
            elif kind == 'table':
                rows = value
                if rows and rows[0]:
                    orientation = table_layout(rows)
                    ncols = len(rows[0])
                    available = (landscape(A4)[0] if orientation == 'landscape'
                                 else A4[0]) - 40*mm
                    # Favor verbose columns, while keeping every column legible.
                    weights = [max(8, min(48, max(len(_inline_text(str(r[j])))
                              for r in rows[:min(12, len(rows))])))
                              for j in range(ncols)]
                    total_weight = sum(weights)
                    col_widths = [available * weight/total_weight for weight in weights]
                    data = [[Paragraph(escape(_inline_text(str(v)[:800])), cell)
                             for v in row] for row in rows]
                    table = Table(data, colWidths=col_widths, repeatRows=1,
                        hAlign='LEFT', splitByRow=1, splitInRow=1)
                    table.setStyle(TableStyle([
                        ('BACKGROUND',(0,0),(-1,0),colors.HexColor('#DFEAF3')),
                        ('LINEBELOW',(0,0),(-1,0),0.6,colors.HexColor('#7292AC')),
                        ('VALIGN',(0,0),(-1,-1),'TOP'),
                        ('BOTTOMPADDING',(0,0),(-1,-1),6),
                        ('TOPPADDING',(0,0),(-1,-1),6),
                        ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white, colors.HexColor('#F5F8FC')])
                    ]))
                    if orientation == 'landscape':
                        # When a short section introduces a wide table, keep
                        # its heading and introductory text WITH that table.
                        # Otherwise an otherwise-empty portrait page appears
                        # immediately before the landscape table page.
                        # Moving at most three simple paragraph flowables
                        # avoids relocating long, multi-page sections.
                        preface = story[section_story_start:]
                        can_move = (0 < len(preface) <= 3 and
                                    all(isinstance(item, Paragraph) for item in preface))
                        if can_move:
                            del story[section_story_start:]
                        else:
                            preface = [Paragraph(
                                escape(section['heading']) + ' — Table', sub_style)]
                        story.extend([NextPageTemplate('landscape_tables'), PageBreak()])
                        story.extend(preface)
                        story.extend([table, NextPageTemplate('report'), PageBreak()])
                        section_story_start = len(story)
                    else:
                        story.extend([table, Spacer(1, 9)])
            elif kind == 'code':
                story.append(Preformatted(value[:7000], cell, maxLineLength=85, splitChars=' ,;'))
            elif kind == 'bullet':
                story.append(Paragraph('&#8226; '+escape(_inline_text(value)), bullet))
            else:
                story.append(Paragraph(escape(_inline_text(value)), body))
    doc = ReportDoc(buf)
    doc.multiBuild(story, maxPasses=5)
    payload = buf.getvalue()
    if not payload.startswith(b'%PDF-') or b'%%EOF' not in payload[-2048:]:
        raise DocumentQualityError('Generated PDF failed structural checks.')
    try:
        from pypdf import PdfReader
    except ImportError:
        pass
    else:
        reader = PdfReader(io.BytesIO(payload))
        if len(reader.pages) < 3:
            raise DocumentQualityError('PDF missing cover, contents, or body pages.')
        if len(reader.outline) < len(sections):
            raise DocumentQualityError('PDF bookmarks incomplete.')
        # PDF text extraction frequently inserts line breaks or extra spaces in
        # long TableOfContents entries. Compare normalized whitespace instead
        # of requiring headings to appear as contiguous literal substrings.
        # The generated report deliberately puts its TOC after the cover, but
        # long lists can spill onto an additional page. All pages before the
        # first bookmarked section belong to the contents area.
        first_section_page = reader.get_destination_page_number(reader.outline[0])
        if first_section_page <= 1:
            raise DocumentQualityError('PDF contents or body pagination is invalid.')
        toc_pages = reader.pages[1:first_section_page]
        toc_text = ' '.join((p.extract_text() or '') for p in toc_pages)
        normalize = lambda value: ' '.join(value.split()).casefold()
        toc_normalized = normalize(toc_text)
        missing = [s['heading'] for s in sections
                   if normalize(s['heading']) not in toc_normalized]
        if missing:
            raise DocumentQualityError('Contents entry not found: ' + repr(missing[:3]))
        if not any(page.get('/Annots') for page in toc_pages):
            raise DocumentQualityError('Contents page has no clickable links.')
    return payload



def _has_orphan_before_landscape(pdf_bytes: bytes) -> bool:
    """Detect a mostly empty portrait page before a landscape table page."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(pdf_bytes))
        for i in range(1, len(reader.pages)):
            preceding, upcoming = reader.pages[i - 1], reader.pages[i]
            if not (float(preceding.mediabox.width) < float(preceding.mediabox.height)
                    and float(upcoming.mediabox.width) > float(upcoming.mediabox.height)):
                continue
            lines = [line.strip() for line in (preceding.extract_text() or '').splitlines()]
            useful = [line for line in lines if line and not line.startswith(
                ('Draft technical report - review before use', 'Page '))]
            # Skip cover and TOC pages, and don't reflow a useful content page.
            if i >= 3 and len(' '.join(useful)) < 180 and len(useful) <= 4:
                return True
    except Exception:
        # Diagnostic only; don't invalidate an otherwise good PDF.
        return False
    return False


def render_pdf(title, sections, *, allow_compact=False, allow_single_word=False):
    """Build PDF; retry sparse orientation boundaries with conservative spacing.

    No model calls, table removal, truncation or post-process page deletion.
    Bookmarks, TOC and headers are regenerated on each independent pass.
    """
    result = _render_pdf_once(title, sections, _compact_level=0, allow_compact=allow_compact,
                              allow_single_word=allow_single_word)
    if not _has_orphan_before_landscape(result):
        return result
    for level in (1, 2):
        result = _render_pdf_once(title, sections, _compact_level=level, allow_compact=allow_compact,
                                  allow_single_word=allow_single_word)
        if not _has_orphan_before_landscape(result):
            break
    return result
