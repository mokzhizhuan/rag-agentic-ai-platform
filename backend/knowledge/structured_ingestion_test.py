import unittest
from io import BytesIO
from zipfile import ZipFile
from .structured_ingestion import extract_structured, validate_archive


class StructuredIngestionTests(unittest.TestCase):
    def test_csv_quoted_rows(self):
        result = extract_structured('data.csv', b'Name,Value\nBluebird,"a,b"\n')
        self.assertEqual(result[1][1], '["Bluebird", "a,b"]')
        self.assertEqual(result[1][2]['source']['row'], 2)
        self.assertEqual((result[1][2]['source']['headers'], result[1][2]['source']['cells']), (['Name', 'Value'], ['Bluebird', 'a,b']))
        self.assertNotIn('headers', extract_structured('data.csv', b'1,2\n3,4\n')[1][2]['source'])

    def test_csv_invalid(self):
        for binary in (b'', b'"unterminated', b'\xff', b'\n'):
            with self.assertRaises((ValueError, UnicodeError, __import__('csv').Error)):
                extract_structured('data.csv', binary)

    def test_csv_column_limit(self):
        with self.assertRaises(ValueError):
            extract_structured('data.csv', b'x,' * 101)

    def test_xlsx_sheets_and_formula(self):
        from openpyxl import Workbook
        book = Workbook(); book.active.title = 'Inventory'
        book.active.append(['Part', 'Count']); book.active.append(['A', '=1+2'])
        book.create_sheet('Other').append(['B', 5])
        stream = BytesIO(); book.save(stream); book.close()
        result = extract_structured('data.xlsx', stream.getvalue())
        self.assertEqual(result[1][2]['source']['worksheet'], 'Inventory')
        self.assertIn('=1+2', result[1][1])
        self.assertEqual(result[2][2]['source']['worksheet'], 'Other')
        self.assertEqual(result[2][2]['source']['row'], 1)

    def test_archive_missing_parts(self):
        stream = BytesIO()
        with ZipFile(stream, 'w') as archive:
            archive.writestr('other.xml', 'bad')
        with self.assertRaises(ValueError):
            validate_archive(stream.getvalue(), ('xl/workbook.xml',))

    def test_docx_order_and_section(self):
        from docx import Document
        doc = Document(); doc.add_heading('Authentication', 1)
        doc.add_paragraph('Keycloak')
        doc.add_table(rows=1, cols=1).cell(0, 0).text = 'OIDC'
        doc.add_paragraph('After table')
        stream = BytesIO(); doc.save(stream)
        result = extract_structured('data.docx', stream.getvalue())
        self.assertEqual([r[2]['source']['kind'] for r in result], ['paragraph', 'paragraph', 'table_row', 'paragraph'])
        self.assertEqual(result[2][2]['source']['section'], 'Authentication')
        self.assertIn('OIDC', result[2][1])

    def test_pdf_page_location(self):
        from reportlab.pdfgen import canvas
        stream = BytesIO(); pdf = canvas.Canvas(stream)
        pdf.drawString(50, 700, 'Authentication'); pdf.showPage()
        pdf.drawString(50, 700, 'Database'); pdf.save()
        result = extract_structured('data.pdf', stream.getvalue())
        self.assertEqual([r[0] for r in result], [1, 2])
        self.assertIn('Database', result[1][1])

    def test_row_budget(self):
        with self.assertRaises(ValueError):
            extract_structured('data.csv', b'x\n' * 2001)
