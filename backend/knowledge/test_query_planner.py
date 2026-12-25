import unittest

from .entity_extraction import mentions
from .evidence_text import coverage
from .query_planner import plan


class PlannerTests(unittest.TestCase):
    def test_one_name_with_several_attributes_is_split(self):
        for question, first, second in (
                ("What is the maximum pressure of the HP-200 and its warranty period?", "pressure", "warranty"),
                ("HP-200的价格和保修期是多少？", "价格", "保修"), ("HP-200の価格と保証期間は？", "価格", "保証"),
                ("HP-200의 가격과 보증 기간은?", "가격", "보증")):
            parts = plan(question)["queries"][1:]
            self.assertEqual(len(parts), 2, question)
            self.assertTrue(all("HP-200" in p for p in parts) and first in parts[0] and second in parts[1], parts)
        self.assertEqual(len(plan("What is the price and cost of the HP-200?")["queries"]), 1)

    def test_simple_question_is_not_expanded(self):
        for question in ("What is SKU-42?", "SKU-42的价格是多少？", "SKU-42の価格はいくらですか", "SKU-42의 가격은 얼마입니까"):
            self.assertEqual(plan(question)["queries"], [question])

    def test_comparison_searches_each_side(self):
        for question in ("Compare the price of SKU-42 and SKU-77", "比较SKU-42和SKU-77的价格",
                         "SKU-42とSKU-77の価格を比較してください", "SKU-42와 SKU-77의 가격을 비교해 주세요"):
            result = plan(question)
            self.assertEqual((result["kind"], result["queries"][0], len(result["queries"])), ("compare", question, 3))
            for query, own, other in zip(result["queries"][1:], ("SKU-42", "SKU-77"), ("SKU-77", "SKU-42")):
                self.assertIn(own, query); self.assertNotIn(other, query)

    def test_two_requests_in_one_sentence(self):
        self.assertEqual(plan("What is the price of SKU-42 and the delivery time of SKU-77?")["queries"][1:],
                         ["What is the price of SKU-42", "the delivery time of SKU-77"])

    def test_later_clause_keeps_the_subject(self):
        self.assertEqual(plan("What is SKU-42? When was it made?")["queries"][2], "SKU-42 When was it made")

    def test_expansion_is_bounded_and_unique(self):
        question = "What is it? What is it? Who? Where was it made? When was it sold? Why?"
        self.assertLessEqual(len(plan(question)["queries"]), 4)
        self.assertEqual(plan(question, 0)["queries"], [question])
        for bad in (4, -1, True):
            with self.assertRaises(ValueError):
                plan(question, bad)


class MentionTests(unittest.TestCase):
    def test_offsets_point_into_the_original_text(self):
        for text in ("见 ＳＫＵ-42，由北极星公司制造。", "삼나무 프로젝트는 한빛전자가 운영한다.", "㌔ Tanaka Industrial (田中工業)"):
            found = [m for m in mentions(text) if m["start"] is not None]
            self.assertTrue(found)
            for m in found:
                self.assertEqual(mentions(text[m["start"]:m["end"]])[0]["key"], m["key"])

    def test_unquoted_chinese_and_korean_names(self):
        self.assertEqual([m["label"] for m in mentions("由北极星公司负责的雪松项目。")], ["北极星公司", "雪松项目"])
        self.assertEqual([m["label"] for m in mentions("삼나무 프로젝트는 한빛전자가 운영한다.")], ["삼나무 프로젝트", "한빛전자"])

    def test_alias_is_read_from_the_document_only(self):
        self.assertEqual([m["alias_of"] for m in mentions("Tanaka Industrial (田中工業) builds it.")], ["", "tanaka industrial"])
        self.assertEqual([m["alias_of"] for m in mentions("Tanaka Industrial (see page 4) builds it.")], [""])
        self.assertEqual([m["alias_of"] for m in mentions("SKU-42 (田中工業) is new.")], ["", ""])


class CoverageTests(unittest.TestCase):
    def test_supported_and_unsupported_questions(self):
        cases = (("What does SKU-42 cost?", "The price of SKU-42 is SGD 125.", "SKU-42 is painted blue."),
                 ("SKU-42的价格是多少？", "SKU-42 的售价为 130 新元。", "SKU-42 是蓝色的。"),
                 ("SKU-42の価格はいくらですか", "SKU-42の料金は1,500円です。", "SKU-42は青いです。"),
                 ("SKU-42의 가격은 얼마입니까?", "SKU-42의 비용은 15,000원입니다.", "SKU-42는 파란색입니다."))
        for question, good, bad in cases:
            self.assertEqual(coverage(question, good), 1, question)
            self.assertLess(coverage(question, bad), .7, question)
