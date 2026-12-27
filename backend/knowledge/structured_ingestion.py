"""Bounded structured extraction. Locations refer to extracted blocks, not byte offsets."""
import csv
import json
from datetime import datetime, time
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import ZipFile

MAX_UPLOAD = 10 * 1024 * 1024
MAX_ARCHIVE = 100 * 1024 * 1024
MAX_BLOCKS = 2000
MAX_TEXT = 2_000_000
MAX_COLUMNS = 100
MAX_PAGES = 500


def validate_archive(binary, required):
    with ZipFile(BytesIO(binary)) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if len(entries) != len(names) or len(entries) > 2000:
            raise ValueError('Invalid or oversized document archive')
        if not set(required) <= names or sum(e.file_size for e in entries) > MAX_ARCHIVE:
            raise ValueError('Invalid or oversized document archive')
        if any(e.flag_bits & 1 for e in entries) or archive.testzip() is not None:
            raise ValueError('Encrypted or corrupt document archive')


def column_names(row):
    """The first row of a table names its columns when it holds text only."""
    names = ['' if v is None else ' '.join(str(v).split())[:200] for v in row]
    filled = [n for n in names if n]
    return names if len(filled) >= 2 and len(set(filled)) == len(filled) and not any(
        n.replace(',', '').replace('.', '').replace('-', '').isdigit() for n in filled) else None


def with_columns(headers, row):
    """Location details that let one cell be read together with its column."""
    if not headers or not any(v not in (None, '') for v in row):
        return {}
    return dict(headers=headers, cells=['' if v is None else ' '.join(cell_text(v).split())[:200] for v in row])


def cell_text(value):
    """A date without a time is written as a date."""
    return str(value.date() if isinstance(value, datetime) and value.time() == time() else value)


def extract_structured(filename, binary):
    if not binary or len(binary) > MAX_UPLOAD:
        raise ValueError('Empty document or 10 MB upload limit exceeded')
    suffix = Path(filename).suffix.lower()
    blocks = []
    total = 0

    def add(text, page=None, **location):
        nonlocal total
        if not text.strip():
            return
        total += len(text)
        if total > MAX_TEXT or len(blocks) >= MAX_BLOCKS:
            raise ValueError('Structured extraction budget exceeded')
        blocks.append((page, text, {'source': {'version': 1, 'format': suffix[1:],
            'block': len(blocks), **location}}))

    def row_text(row):
        if len(row) > MAX_COLUMNS:
            raise ValueError('Spreadsheet column limit exceeded')
        # JSON distinguishes empty cells and preserves column positions and formulas as text.
        return json.dumps([None if v is None else cell_text(v) for v in row], ensure_ascii=False)

    if suffix == '.csv':
        headers = None
        for number, row in enumerate(csv.reader(StringIO(binary.decode('utf-8-sig'), newline=''), strict=True), 1):
            if number > MAX_BLOCKS:
                raise ValueError('CSV row limit exceeded')
            if any(v.strip() for v in row):
                add(row_text(row), row=number, kind='row', **with_columns(headers, row))
                headers = headers if number > 1 else column_names(row)
    elif suffix == '.xlsx':
        from openpyxl import load_workbook
        validate_archive(binary, ('[Content_Types].xml', 'xl/workbook.xml'))
        book = load_workbook(BytesIO(binary), read_only=True, data_only=False, keep_links=False)
        try:
            seen_rows = 0
            if len(book.worksheets) > 100:
                raise ValueError('Worksheet limit exceeded')
            for sheet in book.worksheets:
                if (sheet.max_column or 0) > MAX_COLUMNS or (sheet.max_row or 0) > MAX_BLOCKS:
                    raise ValueError('Worksheet dimension limit exceeded')
                headers = None
                for number, row in enumerate(sheet.iter_rows(values_only=True), 1):
                    seen_rows += 1
                    if seen_rows > MAX_BLOCKS:
                        raise ValueError('Workbook row limit exceeded')
                    if any(v is not None for v in row):
                        add(row_text(row), worksheet=sheet.title, row=number, kind='row', **with_columns(headers, row))
                        headers = headers if number > 1 else column_names(row)
        finally:
            book.close()
    elif suffix == '.docx':
        from docx import Document
        from docx.text.paragraph import Paragraph
        from docx.table import Table
        validate_archive(binary, ('[Content_Types].xml', 'word/document.xml'))
        doc = Document(BytesIO(binary))
        section = ''
        for number, item in enumerate(doc.iter_inner_content(), 1):
            if number > MAX_BLOCKS:
                raise ValueError('Word block limit exceeded')
            if isinstance(item, Paragraph):
                style = item.style.name if item.style else ''
                if style.startswith('Heading') or style == 'Title':
                    section = item.text[:500]
                add(item.text, section=section, paragraph=number, kind='paragraph')
            elif isinstance(item, Table):
                headers = None
                for row_number, row in enumerate(item.rows, 1):
                    values = [cell.text for cell in row.cells]
                    add(row_text(values), section=section, table=number, row=row_number, kind='table_row',
                        **with_columns(headers, values))
                    headers = headers if row_number > 1 else column_names(values)
    elif suffix == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(BytesIO(binary))
        if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
            raise ValueError('Encrypted PDF or page limit exceeded')
        for number, page in enumerate(reader.pages, 1):
            add(page.extract_text() or '', page=number, kind='page')
    else:
        raise ValueError('Unsupported structured document format')
    if not blocks:
        raise ValueError('Document contains no extractable text')
    return blocks
