import unittest

from .entity_extraction import extract


class ExtractionTests(unittest.TestCase):
    def keys(self, text):
        return {key: kind for key, _, kind in extract(text)}

    def test_codes_names_and_acronyms(self):
        self.assertEqual(self.keys("Project Cedar uses SKU-42 under NATO rules."),
                         {"project cedar": "name", "sku-42": "code", "nato": "acronym"})

    def test_currencies_and_file_formats_are_not_entities(self):
        self.assertEqual(self.keys("The price is SGD 125, see the PDF or USD list."), {})

    def test_sentence_openers_are_not_part_of_a_name(self):
        self.assertEqual(self.keys("The Tanaka Industrial plant. When Tanaka Industrial closes."),
                         {"tanaka industrial": "name"})

    def test_single_capitalised_word_is_not_a_name(self):
        self.assertEqual(self.keys("Delivery takes five days."), {})

    def test_names_do_not_cross_sentences_or_lines(self):
        self.assertEqual(self.keys("Ask Cedar. Falcon ships.\nOsaka\nPlant"), {})

    def test_cjk_quoted_titles_and_katakana(self):
        self.assertEqual(self.keys("「北極星計画」はサービスデスクが管理する。"),
                         {"北極星計画": "title", "サービスデスク": "name"})
        self.assertEqual(self.keys("请参阅《安全手册》。"), {"安全手册": "title"})

    def test_width_and_case_variants_share_a_key(self):
        self.assertEqual(set(self.keys("ＳＫＵ-42 and SKU-42")), {"sku-42"})

    def test_result_is_bounded(self):
        self.assertEqual(len(extract(" ".join(f"AB-{i}" for i in range(500)))), 64)
