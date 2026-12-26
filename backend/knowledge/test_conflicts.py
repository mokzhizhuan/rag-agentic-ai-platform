import unittest

from .conflicts import find


def rows(*texts, same=False):
    return [dict(chunk_id=i, document_id=1 if same else i, filename=f"{i}.txt", text=t) for i, t in enumerate(texts, 1)]


def kinds(*texts, **options):
    return [c["kind"] for c in find(rows(*texts, **options))]


class ConflictTests(unittest.TestCase):
    def test_values_disagree_in_each_language(self):
        for pair in (("SKU-42 costs SGD 125.", "The price of SKU-42 is SGD 130."),
                     ("SKU-42的价格是125新元。", "SKU-42 的售价为 130 新元。"),
                     ("SKU-42の価格は1,500円です。", "SKU-42の価格は1,800円です。"),
                     ("SKU-42의 가격은 15,000원입니다.", "SKU-42의 가격은 18,000원입니다.")):
            self.assertEqual(kinds(*pair), ["value"], pair)

    def test_languages_are_compared_with_each_other(self):
        self.assertEqual(kinds("The warranty of SKU-42 is 12 months.", "SKU-42的保修期为24个月。"), ["value"])
        self.assertEqual(kinds("SKU-42 delivery takes 2 weeks.", "SKU-42의 배송은 14일 걸립니다."), [])

    def test_equal_values_in_other_units_agree(self):
        self.assertEqual(kinds("SKU-42 weighs 2 kg.", "SKU-42 weighs 2000 g."), [])
        self.assertEqual(kinds("Delivery takes seven days.", "Delivery takes 1 week."), [])

    def test_same_number_with_another_unit(self):
        self.assertEqual(kinds("SKU-42 weighs 5 kg.", "SKU-42 weighs 5 pounds."), ["unit"])
        self.assertEqual(kinds("SKU-42 costs SGD 90.", "SKU-42 costs USD 90."), ["unit"])

    def test_other_currency_and_amount_is_not_comparable(self):
        self.assertEqual(kinds("SKU-42 costs SGD 135.", "SKU-42 costs USD 100."), [])

    def test_dates(self):
        self.assertEqual(kinds("Project Cedar launches on 2025-03-01.", "Project Cedar launches on 5 March 2025."), ["date"])
        self.assertEqual(kinds("Project Cedar launches on 2025-03-05.", "Project Cedar launches on March 5, 2025."), [])

    def test_negation(self):
        for pair in (("Project Cedar includes installation.", "Project Cedar does not include installation."),
                     ("雪松项目包括安装服务。", "雪松项目不包括安装服务。"),
                     ("SKU-42は設置を含みます。", "SKU-42は設置を含みません。"),
                     ("SKU-42에는 설치가 포함됩니다.", "SKU-42에는 설치가 포함되지 않습니다.")):
            self.assertEqual(kinds(*pair), ["negation"], pair)

    def test_different_subjects_do_not_conflict(self):
        self.assertEqual(kinds("SKU-42 costs SGD 125.", "SKU-77 costs SGD 130."), [])
        self.assertEqual(kinds("SKU-42 costs SGD 125.", "SKU-42 weighs 5 kg."), [])
        self.assertEqual(kinds("SKU-42 costs SGD 125.", "SKU-42 delivery costs nothing within 5 days."), [])

    def test_different_codes_are_different_things_in_each_language(self):
        for pair in (("The delivery time of the filter FX-5 is 8 days.", "The delivery time of the filter FX-421 is 44 days."),
                     ("滤芯FX-5的交货时间是8天。", "滤芯FX-421的交货时间是44天。"),
                     ("フィルターFX-5の納期は8日です。", "フィルターFX-421の納期は44日です。"),
                     ("필터 FX-5의 납기는 8일입니다.", "필터 FX-421의 납기는 44일입니다.")):
            self.assertEqual(kinds(*pair), [], pair)

    def test_one_document_is_not_compared_with_itself(self):
        self.assertEqual(kinds("SKU-42 costs SGD 125.", "SKU-42 costs SGD 130.", same=True), [])

    def test_different_years_are_reported_as_context(self):
        found = find(rows("In 2023 SKU-42 costs SGD 125.", "In 2025 SKU-42 costs SGD 130."))
        self.assertEqual((found[0]["kind"], found[0]["years"]), ("value", ["2023", "2025"]))
        self.assertEqual([s["document_id"] for s in found[0]["statements"]], [1, 2])

    def test_result_is_bounded(self):
        self.assertEqual(len(find(rows(*(f"SKU-42 costs SGD {n}." for n in range(100, 130))))), 3)
