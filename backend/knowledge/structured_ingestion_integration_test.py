from io import BytesIO
from unittest.mock import patch
from django.test import TestCase
from pypdf import PdfWriter
from .models import KnowledgeDocument
from .ingest import ingest_document
from .views import _validate_uploaded_binary


def blank_pdf():
    writer, stream = PdfWriter(), BytesIO()
    writer.add_blank_page(width=100, height=100)
    writer.write(stream)
    return stream.getvalue()


class StructuredIngestionIntegrationTests(TestCase):
    @patch('knowledge.ingest.config', return_value=('ollama', 'test-model'))
    @patch('knowledge.ingest.embed', side_effect=lambda xs: [[1., 0.] for _ in xs])
    def test_csv_persistence(self, embed, config):
        for strategy in ('standard', 'semantic', 'hierarchical'):
            doc = KnowledgeDocument.objects.create(owner_sub='owner-a', filename='test.csv',
                byte_size=20, chunking_strategy=strategy)
            ingest_document(doc, b'Name,Value\nBluebird,Keycloak')
            doc.refresh_from_db()
            self.assertEqual(doc.status, 'ready')
            self.assertEqual(doc.chunks.count(), 2)
            self.assertEqual(doc.chunks.get(index=1).chunk_metadata['source']['row'], 2)

    @patch('knowledge.ingest.config', return_value=('ollama', 'test-model'))
    @patch('knowledge.ingest.embed', side_effect=lambda xs: [[1., 0.] for _ in xs])
    def test_pdf_with_nul_characters_is_indexed(self, embed, config):
        # PDF icons and emoji can be extracted as NUL, which PostgreSQL text rejects.
        for strategy in ('standard', 'semantic', 'hierarchical'):
            with self.subTest(strategy=strategy), \
                    patch('pypdf.PageObject.extract_text', return_value='\x00\x00 Annual leave is 27 days.'):
                doc = KnowledgeDocument.objects.create(owner_sub='owner-a', filename='leave.pdf',
                    byte_size=20, chunking_strategy=strategy)
                ingest_document(doc, blank_pdf())
                doc.refresh_from_db()
                self.assertEqual(doc.status, 'ready')
                self.assertEqual(doc.chunks.get().text.strip(), 'Annual leave is 27 days.')

    @patch('knowledge.ingest.embed')
    def test_bad_spreadsheet_no_chunks(self, embed):
        doc = KnowledgeDocument.objects.create(owner_sub='owner-a', filename='bad.csv', byte_size=10)
        with self.assertRaises(Exception):
            ingest_document(doc, b'"broken')
        embed.assert_not_called()
        self.assertFalse(doc.chunks.exists())

    def test_upload_preflight(self):
        self.assertIsNone(_validate_uploaded_binary('good.csv', b'a,b\n1,2'))
        self.assertIsNotNone(_validate_uploaded_binary('bad.xlsx', b'not a workbook'))
        self.assertIsNotNone(_validate_uploaded_binary('bad.csv', b'"broken'))
