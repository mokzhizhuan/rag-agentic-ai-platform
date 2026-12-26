"""From an uploaded scan or table to a cited answer, through the public API. Uses real text recognition."""
import tempfile
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from .document_layout_test import example, table_pdf
from .models import KnowledgeChunk, KnowledgeDocument
from . import research_integration_test as research


class LayoutAnswerTests(research.ResearchCase):
    chat = research.ResearchApiTests.chat

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        media = override_settings(MEDIA_ROOT=folder.name); media.enable(); self.addCleanup(media.disable)
        for p in (patch("knowledge.ingest.embed", side_effect=lambda texts: [research.vector(t) for t in texts]), patch("knowledge.ingest.config", return_value=("ollama", "test"))):
            p.start(); self.addCleanup(p.stop)

    def upload(self, name, binary):
        return self.client.post("/api/knowledge/documents/", {"file": SimpleUploadedFile(name, binary)})

    def answer(self, question):
        done = dict(self.chat(question))["done"]["assistant_message"]
        return done["content"], done["sources"]

    def test_a_scanned_table_answers_with_its_row(self):
        self.assertEqual(self.upload("readings.png", example("table")).data["status"], "ready")
        text, sources = self.answer("What is the pressure of the boiler BX-46?")
        self.assertEqual((text, len(sources)), ("BX-46 — Pressure (bar): 13 [1]", 1))
        self.assertIn("Output (kW): 510", sources[0]["excerpt"])
        path = f"/api/knowledge/documents/{sources[0]['document_id']}/passages/{sources[0]['chunk_id']}/"
        shown = self.client.get(path).data
        self.assertEqual((shown["cells"], shown["method"], shown["page"], shown["has_picture"]), (["BX-46", "13", "510"], "ocr", 1, True))
        picture = self.client.get(path + "picture/")
        self.assertEqual((picture.status_code, picture["Content-Type"], picture.content[:4]), (200, "image/png", b"\x89PNG"))
        self.login("b")
        self.assertEqual([self.client.get(path).status_code, self.client.get(path + "picture/").status_code], [404, 404])

    def test_a_doubtful_digit_is_refused_with_a_reason(self):
        self.upload("readings.png", example("table"))
        text, sources = self.answer("What is the pressure of the boiler BX-45?")
        self.assertIn("could not be read reliably", text); self.assertNotIn("11", text); self.assertEqual(sources, [])

    def test_a_row_on_the_second_page_keeps_its_column(self):
        self.upload("plant.pdf", table_pdf([[["BX-51", "6", "320"], ["BX-52", "9", "450"]], [["BX-53", "14", "510"]]], header_again=False))
        text, sources = self.answer("What is the pressure of the boiler BX-53?")
        self.assertEqual((text, sources[0]["page"]), ("BX-53 — Pressure (bar): 14 [1]", 2))

    def test_two_files_that_disagree(self):
        self.upload("a.pdf", table_pdf([[["BX-51", "6", "320"]]])); self.upload("b.pdf", table_pdf([[["BX-51", "8", "320"]]]))
        text, sources = self.answer("What is the pressure of the boiler BX-51?")
        self.assertTrue("): 6 [" in text and "): 8 [" in text and all(s["conflict"] for s in sources), text)

    def test_scanned_text_and_a_turned_page(self):
        self.upload("rules.png", example("rotated"))
        self.assertIn("every 90 days", self.answer("How often does the filter have to be replaced?")[0] + self.answer("How often must I replace the filter?")[0])

    def test_failures_leave_nothing_behind_and_say_why(self):
        reply = self.upload("broken.png", b"\x89PNG\r\n\x1a\nbroken").data
        self.assertEqual((reply["status"], reply["error"], KnowledgeChunk.objects.count()), ("failed", "This picture is damaged or not a PNG or JPEG file.", 0))
        self.assertEqual(self.upload("fake.png", b"<html>").status_code, 400)
        with patch.dict("os.environ", RAG_DOCUMENT_LAYOUT="0"):
            self.assertIn("switched off", self.upload("a.png", example("english")).data["error"])
        self.client.delete(f"/api/knowledge/documents/{KnowledgeDocument.objects.first().pk}/")
