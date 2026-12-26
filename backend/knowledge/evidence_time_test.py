"""Which rule was in force on the day a question asks about. Only written dates count."""
import unittest
from datetime import date
from unittest.mock import patch

from . import answer_planner as planner, evidence_time
from .answer_planner_test import row


class Today(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 26)


def ask(question, *texts):
    rows = [t if isinstance(t, dict) else row(n, t) for n, t in enumerate(texts, 1)]
    with patch.object(planner, "date", Today):
        found = planner.resolve(planner.understand(question), planner.statements(rows), lambda pairs: [0.0] * len(pairs))
    return found["status"], [s.text for s in found["use"]], [s.text for s in found["older"]]


OLD, NEW, NEXT = ("From 1 May 2021 the fee is EUR 3.", "From 1 May 2024 the fee is EUR 5.", "From 1 May 2031 the fee is EUR 9.")


class PeriodTests(unittest.TestCase):
    def test_publication_is_not_the_first_day(self):
        for text, published, start in (("Published 5 June 2024, valid from 1 August 2024: the office opens at 9 am.", date(2024, 6, 5), date(2024, 8, 1)),
                                       ("2023年6月10日公布，自2023年7月1日起施行：下午5点停止取号。", date(2023, 6, 10), date(2023, 7, 1)),
                                       ("2022年2月10日に発行、2022年3月1日から有効：洗濯機は朝8時から使えます。", date(2022, 2, 10), date(2022, 3, 1)),
                                       ("2025년 9월 25일 발표, 2025년 11월 1일부터 시행: 오전 9시에 엽니다.", date(2025, 9, 25), date(2025, 11, 1))):
            self.assertEqual(evidence_time.period(text), evidence_time.Period(published, start), text)

    def test_a_date_that_is_a_fact_is_no_period(self):
        for text in ("Brandt Motors was founded in 1962.", "ゲンジは1971年に生まれました。", "구름골점토는 1958년에 문을 열었습니다.", "The bridge opened on 4 May 1999."):
            self.assertEqual(evidence_time.period(text), evidence_time.Period(), text)

    def test_the_date_leaves_the_question(self):
        for question, rest, first, last in (("When did the office open in July 2024?", "When did the office open?", date(2024, 7, 1), date(2024, 7, 31)),
                                            ("2023年的时候，补办证件要多少钱？", "补办证件要多少钱?", date(2023, 1, 1), date(2023, 12, 31)),
                                            ("2024年12月には、洗濯機は何時から使えましたか？", "洗濯機は何時から使えましたか?", date(2024, 12, 1), date(2024, 12, 31)),
                                            ("2022년에는 노점을 몇 곳까지 열 수 있었나요?", "노점을 몇 곳까지 열 수 있었나요?", date(2022, 1, 1), date(2022, 12, 31))):
            self.assertEqual((evidence_time.timeless(question), evidence_time.asked(question)), (rest, (first, last)))


class ValidityTests(unittest.TestCase):
    def test_current_past_and_future(self):
        self.assertEqual(ask("What is the fee?", OLD, NEW, NEXT), ("direct", [NEW], [OLD]))        # The future one is not mentioned.
        self.assertEqual(ask("What was the fee in 2022?", OLD, NEW, NEXT), ("direct", [OLD], []))
        self.assertEqual(ask("What was the fee in 2024?", OLD, NEW), ("direct", [NEW], []))
        self.assertEqual(ask("What was the fee in 2019?", OLD, NEW)[0], "not_current")
        self.assertEqual(ask("What is the fee?", NEXT)[0], "not_current")

    def test_expired_without_a_successor(self):
        text = "The fee is EUR 4, valid until 31 December 2024."
        self.assertEqual(ask("What is the fee?", text)[0], "not_current")
        self.assertEqual(ask("What was the fee in 2024?", text), ("direct", [text], []))

    def test_equally_valid_sources_disagree(self):
        a, b = "From 1 May 2024 the fee is EUR 5.", "From 1 May 2024 the fee is EUR 6."
        status, used, _ = ask("What is the fee?", a, b)
        self.assertEqual((status, set(used)), ("contradiction", {a, b}))

    def test_a_stated_replacement_decides(self):
        first = dict(row(1, "The fee is EUR 3."), filename="fees-2024.txt")
        second = dict(row(2, "The fee is EUR 5. This list replaces fees-2024."), filename="fees-new.txt")
        self.assertEqual(ask("What is the fee?", first, second), ("direct", ["The fee is EUR 5."], ["The fee is EUR 3."]))
        third = dict(row(3, "The fee is EUR 7."), filename="other.txt")
        self.assertEqual(ask("What is the fee?", first, second, third)[0], "contradiction")

    def test_the_end_of_a_sale_can_be_asked_for(self):
        text = "The sale of plants runs until 5 May 2024."
        self.assertEqual(ask("Until when does the sale of plants run?", text), ("direct", [text], []))


if __name__ == "__main__":
    unittest.main()
