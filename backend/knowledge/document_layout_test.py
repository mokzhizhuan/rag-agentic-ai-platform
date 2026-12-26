"""Layout, tables and real text recognition on small invented files. Needs tesseract with eng, chi_sim, jpn and kor."""
import io
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from . import document_layout
from .layout_worker import tables

EXAMPLES = Path(__file__).with_name("layout_examples")
HEAD = ["Boiler", "Pressure (bar)", "Output (kW)"]


def example(name):
    return (EXAMPLES / f"{name}.png").read_bytes()


def table_pdf(pages, header_again=True, notes="Boiler readings for the northern plant, collected in spring."):
    """A ruled table over several pages. pages: lists of rows; the header is drawn on page one, and again when asked."""
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=A4)
    for number, rows in enumerate(pages):
        rows = ([HEAD] if number == 0 or header_again else []) + rows
        top = 780
        if number == 0:
            pdf.drawString(60, 800, notes)
            # The first part ends at the foot of the page.
            top = 60 + 24 * len(rows)
        for r in range(len(rows) + 1):
            pdf.line(60, top - 24 * r, 510, top - 24 * r)
        for c in range(4):
            pdf.line(60 + 150 * c, top, 60 + 150 * c, top - 24 * len(rows))
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                pdf.drawString(66 + 150 * c, top - 24 * r - 16, cell)
        pdf.showPage()
    pdf.save()
    return stream.getvalue()


def rows(blocks):
    return [(b["page"], b["table"], b["row"], b["cells"]) for b in blocks if b["kind"] == "row"]


class NativeTests(unittest.TestCase):
    first, second = [["BX-41", "6", "320"], ["BX-45", "11", "450"]], [["BX-46", "13", "510"]]

    def test_a_table_keeps_its_columns_on_the_next_page(self):
        for again in (True, False):
            found = document_layout.read("a.pdf", table_pdf([self.first, self.second], again))
            self.assertEqual(rows(found), [(1, 1, 1, self.first[0]), (1, 1, 2, self.first[1]), (2, 1, 3, self.second[0])], again)
            last = [b for b in found if b["kind"] == "row"][-1]
            self.assertEqual((last["headers"], last["continued"], last["method"]), (HEAD, True, "native"))
            self.assertTrue(0 <= last["box"][1] < last["box"][3] <= 1)

    def test_a_table_without_column_names_stays_as_text(self):
        block = dict(kind="table", page=1, rows=[["7", "8"], ["9", "10"]], certain=None, edges=[0, .5, 1], ys=[.1, .2, .3], box=[0, .1, 1, .3],
                     method="native", language="", turned=0)
        self.assertEqual([(b["kind"], b["text"]) for b in tables([block])], [("page", "7 | 8\n9 | 10")])

    def test_text_beside_a_table_is_not_repeated(self):
        found = document_layout.pages("a.pdf", table_pdf([self.first]), [(1, "everything on the page")])
        text = [t for _, t, m in found if not m]
        self.assertEqual(text, ["Boiler readings for the northern plant, collected in spring."])
        self.assertIn("Pressure (bar): 11", " ".join(t for _, t, _ in found))

    def test_ordinary_pages_are_left_alone(self):
        stream = io.BytesIO(); pdf = canvas.Canvas(stream); pdf.drawString(60, 700, "An ordinary page with enough words to be read directly."); pdf.save()
        self.assertEqual(document_layout.pages("a.pdf", stream.getvalue(), [(1, "same text")]), [(1, "same text", {})])

    def test_damaged_and_oversized_files_are_refused(self):
        for name, binary in (("a.pdf", b"%PDF-1.7 broken"), ("a.png", b"\x89PNG\r\n\x1a\nbroken"), ("a.png", b"<svg/>")):
            with self.assertRaises(ValueError) as caught:
                document_layout.read(name, binary)
            self.assertNotIn("Traceback", str(caught.exception))
        stream = io.BytesIO(); Image.new("1", (6000, 5000)).save(stream, "PNG")
        with self.assertRaisesRegex(ValueError, "too large"):
            document_layout.read("a.png", stream.getvalue())

    def test_the_worker_gets_no_secrets_and_stops_in_time(self):
        with patch("subprocess.run") as run, patch.dict("os.environ", POSTGRES_PASSWORD="hidden"):
            run.return_value.returncode, run.return_value.stdout = 0, b'{"blocks": []}'
            document_layout.read("a.pdf", b"x")
            self.assertEqual(set(run.call_args.kwargs["env"]), {"PATH", "LC_ALL"})
            self.assertTrue(run.call_args.kwargs["timeout"])


class RecognitionTests(unittest.TestCase):
    def test_scans_in_four_languages(self):
        for name, language, words in (("english", "eng", ("BX-41", "6 bar", "18 months")), ("chinese", "chi_sim", ("BX-42", "7巴", "12个月")),
                                      ("japanese", "jpn", ("BX-43", "8バール", "24か月")), ("korean", "kor", ("9바", "15개월"))):
            blocks = document_layout.read(f"{name}.png", example(name))
            text = " ".join(b["text"] for b in blocks)
            self.assertEqual({b["language"] for b in blocks}, {language}, name)
            for word in words:
                self.assertIn(word, text)

    def test_a_turned_page_is_read_upright(self):
        blocks = document_layout.read("rotated.png", example("rotated"))
        self.assertEqual({b["turned"] for b in blocks}, {90})
        self.assertIn("below 25 degrees", " ".join(b["text"] for b in blocks))

    def test_scanned_table_with_a_doubtful_digit(self):
        found = document_layout.pages("table.png", example("table"), [])
        cells = {m["source"]["cells"][0]: m["source"] for _, _, m in found if m["source"]["kind"] == "table_row"}
        self.assertEqual((cells["BX-41"]["cells"], cells["BX-46"]["cells"]), (["BX-41", "6", "320"], ["BX-46", "13", "510"]))
        self.assertEqual(cells["BX-45"]["doubtful_cells"], [1])

    def test_a_header_above_two_columns_belongs_to_both(self):
        row = next(b for b in document_layout.read("merged.png", example("merged")) if b["kind"] == "row")
        self.assertEqual(dict(zip(row["headers"], row["cells"])),
                         {"Machine": "Lift GL-7", "Price per day (EUR) Weekday": "140", "Price per day (EUR) Weekend": "190"})

    def test_a_scanned_page_inside_a_pdf(self):
        stream = io.BytesIO()
        Image.open(io.BytesIO(example("english"))).convert("L").save(stream, "PDF", resolution=150)
        self.assertIn("6 bar", " ".join(b["text"] for b in document_layout.read("a.pdf", stream.getvalue())))
        with patch.dict("os.environ", RAG_OCR_PAGES="0"), self.assertRaisesRegex(ValueError, "scanned pages"):
            document_layout.read("a.pdf", stream.getvalue())

    def test_missing_recognition_says_what_to_install(self):
        with patch.dict("os.environ", PATH="/nowhere"), self.assertRaisesRegex(ValueError, "tesseract-ocr"):
            document_layout.read("english.png", example("english"))

    def test_preview_outlines_the_cited_row(self):
        picture = Image.open(io.BytesIO(document_layout.preview("table.png", example("table"), 1, [.06, .3, .9, .4])))
        self.assertIn((200, 30, 30), {c for _, c in picture.getcolors(1 << 24)})
