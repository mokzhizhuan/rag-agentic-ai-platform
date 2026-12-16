"""Deterministic exports of bounded validated data; no model or network calls."""
import csv
import io
import json
import zipfile
import textwrap
import unicodedata
from .artifact_workflow import FORMATS, MAX_BYTES, MAX_SOURCE_BYTES


def canonical_bytes(data):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode('utf-8')
    if not raw or len(raw) > MAX_SOURCE_BYTES or b'\x00' in raw:
        raise ValueError('Export source exceeds bounds.')
    return raw


def rows(data):
    # Split long values into bounded cells/paragraphs without silently dropping data.
    result = []
    for key, value in data.items():
        text = value if type(value) is str else json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
        for i in range(0, max(1, len(text)), 1000):
            result.append((key if i == 0 else key+' (continued)', text[i:i+1000]))
    return result


def spreadsheet_safe(text):
    # CSV is interpreted by spreadsheet programs even with quote escaping.
    normalized = unicodedata.normalize('NFKC', text)
    index = 0
    while index < len(normalized) and (normalized[index].isspace() or unicodedata.category(normalized[index])[0] in ('C','Z')):
        index += 1
    if normalized[index:].startswith(('=', '+', '-', '@')) or text.startswith(('\t','\r','\n')):
        return "'" + text
    return text


def render(fmt, data):
    if type(fmt) is not str or fmt not in FORMATS:
        raise ValueError('Unsupported export format.')
    raw = canonical_bytes(data)
    if fmt in ('text', 'json'):
        # Text is a human-readable JSON-formatted snapshot, not an active document.
        payload = raw + b'\n'
    elif fmt == 'markdown':
        # Indented code block keeps untrusted text inert in Markdown renderers.
        payload = b'# Grounded workflow export\n\n' + b''.join(b'    '+line+b'\n' for line in raw.splitlines())
    elif fmt == 'pdf':
        payload = render_pdf(data)
    elif fmt == 'csv':
        buf = io.StringIO(newline='')
        writer = csv.writer(buf, quoting=csv.QUOTE_ALL)
        writer.writerow(('Field','Value'))
        writer.writerows((spreadsheet_safe(k), spreadsheet_safe(v)) for k,v in rows(data))
        payload = buf.getvalue().encode('utf-8-sig')
    elif fmt == 'word':
        from docx import Document
        doc = Document()
        doc.add_heading('Grounded workflow export', 0)
        for key, value in rows(data):
            doc.add_heading(key, 2)
            doc.add_paragraph(value)
        buf = io.BytesIO(); doc.save(buf); payload = buf.getvalue()
        check = Document(io.BytesIO(payload))
        if [p.text for p in check.paragraphs][1:] != [x for pair in rows(data) for x in pair]:
            raise ValueError('Word export round-trip mismatch.')
    elif fmt == 'excel':
        from openpyxl import Workbook, load_workbook
        from openpyxl.styles import Font, Alignment
        wb = Workbook(); ws = wb.active; ws.title = 'Workflow export'
        for i, row in enumerate([('Field','Value'), *rows(data)], 1):
            for j, value in enumerate(row, 1):
                cell = ws.cell(i,j,value); cell.data_type = 's'
                cell.alignment = Alignment(wrap_text=True, vertical='top')
                if i == 1: cell.font = Font(bold=True)
        ws.freeze_panes = 'A2'; ws.column_dimensions['A'].width = 26; ws.column_dimensions['B'].width = 90
        buf = io.BytesIO(); wb.save(buf); payload = buf.getvalue(); wb.close()
        check = load_workbook(io.BytesIO(payload), read_only=True, data_only=False)
        try:
            actual = list(check.active.values)
            if actual != [('Field','Value'), *[(k,v or None) for k,v in rows(data)]]:
                raise ValueError('Excel export round-trip mismatch.')
            if any(c.data_type == 'f' for r in check.active.iter_rows() for c in r):
                raise ValueError('Formula in export.')
        finally:
            check.close()
    else:
        # Bound each slide to small, plain text chunks; no links or embedded files.
        from pptx import Presentation
        from pptx.util import Inches, Pt
        prs = Presentation()
        expected = []
        if sum(max(1,(len(value)+249)//250) for _,value in rows(data)) > 80:
            raise ValueError('Too many export slides.')
        for key, value in rows(data):
            for i in range(0,max(1,len(value)),250):
                title = key if i == 0 else key+' (continued)'
                body = value[i:i+250]
                slide = prs.slides.add_slide(prs.slide_layouts[6])
                box = slide.shapes.add_textbox(Inches(.5), Inches(.4), Inches(9), Inches(.7))
                box.text_frame.text = title
                box.text_frame.paragraphs[0].font.size = Pt(26)
                box = slide.shapes.add_textbox(Inches(.5), Inches(1.3), Inches(9), Inches(5.5))
                box.text_frame.word_wrap = True; box.text_frame.text = body
                for p in box.text_frame.paragraphs: p.font.size = Pt(18)
                expected.append((title, body.replace('\r\n','\n').replace('\r','\n')))
        buf = io.BytesIO(); prs.save(buf); payload = buf.getvalue()
        check = Presentation(io.BytesIO(payload))
        if [(s.shapes[0].text,s.shapes[1].text) for s in check.slides] != expected:
            raise ValueError('Presentation export round-trip mismatch.')
    validate_payload(fmt, payload)
    if fmt in ('json','text') and json.loads(payload) != data:
        raise ValueError('Text export round-trip mismatch.')
    if fmt == 'csv':
        actual = list(csv.reader(io.StringIO(payload.decode('utf-8-sig'), newline='')))
        if actual != [['Field','Value'], *[[spreadsheet_safe(k),spreadsheet_safe(v)] for k,v in rows(data)]]:
            raise ValueError('CSV export round-trip mismatch.')
    return payload


def validate_payload(fmt, payload):
    if type(payload) is not bytes or not 0 < len(payload) <= MAX_BYTES or fmt not in FORMATS:
        raise ValueError('Invalid artifact size or format.')
    if fmt in ('text','json','csv','markdown'):
        payload.decode('utf-8-sig')
        return
    if fmt == 'pdf':
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(payload), strict=True)
        if not payload.startswith(b'%PDF-') or b'%%EOF' not in payload[-2048:] or not 1 <= len(reader.pages) <= 40 or reader.is_encrypted:
            raise ValueError('Invalid PDF export.')
        if any(page.get('/Annots') or page.get('/AA') for page in reader.pages) or any(reader.trailer['/Root'].get(k) for k in ('/OpenAction','/AA','/Names','/AcroForm')):
            raise ValueError('Active PDF content.')
        return
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        required = {'word':'word/document.xml','excel':'xl/workbook.xml','powerpoint':'ppt/presentation.xml'}[fmt]
        if len(names)>1000 or len(names)!=len(set(names)) or required not in names or '[Content_Types].xml' not in names:
            raise ValueError('Invalid Office archive.')
        if sum(x.file_size for x in archive.infolist()) > 12*MAX_BYTES:
            raise ValueError('Office archive expansion exceeds bounds.')
        if any(n.startswith('/') or '..' in n.split('/') or '\\' in n or 'vbaproject' in n.lower() or 'embeddings/' in n.lower() or 'externallinks/' in n.lower() for n in names):
            raise ValueError('Unsafe Office archive member.')
        if archive.testzip() is not None:
            raise ValueError('Invalid Office archive integrity.')
        from xml.etree import ElementTree
        for name in names:
            if name.endswith('.rels'):
                if any(node.attrib.get('TargetMode','').lower() == 'external' for node in ElementTree.fromstring(archive.read(name))):
                    raise ValueError('External Office relationship.')


def render_pdf(data):
    """Fixed-width paginated JSON report, preserving non-ASCII as JSON escapes."""
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from pypdf import PdfReader
    text = json.dumps(data, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False)
    if len(text) > 96*1024:
        raise ValueError('PDF text exceeds export limit.')
    lines = []
    for line in text.splitlines():
        lines.extend(textwrap.wrap(line, width=85, expand_tabs=False,
                      replace_whitespace=False, drop_whitespace=False,
                      break_long_words=True, break_on_hyphens=False) or [''])
    pages = [lines[i:i+60] for i in range(0,len(lines),60)]
    if not 1 <= len(pages) <= 40:
        raise ValueError('PDF page limit exceeded.')
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=A4, invariant=1)
    pdf.setTitle('Grounded workflow export')
    expected = []
    for i, page in enumerate(pages,1):
        header = 'Grounded workflow export - non-ASCII shown as JSON escapes'
        footer = 'Page '+str(i)+' / '+str(len(pages))
        pdf.setFont('Helvetica-Bold',10); pdf.drawString(36,804,header)
        pdf.setFont('Courier',9)
        for j, line in enumerate(page): pdf.drawString(36,780-j*11,line)
        pdf.setFont('Helvetica',9); pdf.drawString(36,36,footer)
        pdf.showPage()
        expected.append([header,*page,footer])
    pdf.save(); payload=output.getvalue()
    reader=PdfReader(io.BytesIO(payload),strict=True)
    normalize=lambda lines: [line.rstrip() for line in lines if line.strip()]
    if len(reader.pages)!=len(expected) or any(normalize(p.extract_text().splitlines())!=normalize(e) for p,e in zip(reader.pages,expected)):
        raise ValueError('PDF export round-trip mismatch.')
    return payload
