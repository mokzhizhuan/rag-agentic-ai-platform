"""Regression tests for experimental batch reversal."""

from unittest import TestCase
from unittest.mock import patch

from . import judge_calibration_batch_runner as baseline

from . import judge_calibration_batch_order_runner as order


class BatchOrderTests(TestCase):

    def setUp(self):

        self.original = baseline.build_batches()
        self.reversed = order.build_reversed_batches()

    def test_batch_count(self):

        self.assertEqual(len(self.reversed), 9)

    def test_claim_count(self):

        self.assertEqual(
            sum(len(rows) for _, rows in self.reversed),
            30,
        )

    def test_batch_identity_preserved(self):

        self.assertEqual(
            [case for case, _ in self.original],
            [case for case, _ in self.reversed],
        )

    def test_batch_membership_preserved(self):

        for (_, original), (_, reversed_rows) in zip(
            self.original,
            self.reversed,
        ):

            self.assertCountEqual(
                original,
                reversed_rows,
            )

    def test_exact_reversed_order(self):

        for (_, original), (_, reversed_rows) in zip(
            self.original,
            self.reversed,
        ):

            self.assertEqual(
                list(original),
                list(reversed(reversed_rows)),
            )

    def test_unique_claim_ids(self):

        ids = [
            row[0]
            for _, rows in self.reversed
            for row in rows
        ]

        self.assertEqual(len(ids), 30)
        self.assertEqual(len(set(ids)), 30)

    def test_eight_batches_changed(self):

        changed = sum(
            list(a) != list(b)
            for (_, a), (_, b) in zip(
                self.original,
                self.reversed,
            )
        )

        self.assertEqual(changed, 8)

    def test_twenty_eight_positions_changed(self):

        changed = sum(
            a[0] != b[0]
            for (_, original), (_, reversed_rows) in zip(
                self.original,
                self.reversed,
            )
            for a, b in zip(original, reversed_rows)
        )

        self.assertEqual(changed, 28)

    def test_baseline_profile_unchanged(self):

        self.assertEqual(
            baseline.BATCH_PROFILE,
            "case-grouped-v1",
        )

    def test_experimental_profile_distinct(self):

        self.assertNotEqual(
            order.REVERSED_BATCH_PROFILE,
            baseline.BATCH_PROFILE,
        )

    def test_temporary_patch_restored(self):

        original_builder = baseline.build_batches
        original_profile = baseline.BATCH_PROFILE

        def inspect_runner(file_path):

            self.assertEqual(file_path, "fixture.txt")

            self.assertEqual(
                baseline.BATCH_PROFILE,
                order.REVERSED_BATCH_PROFILE,
            )

            self.assertEqual(
                baseline.build_batches(),
                self.reversed,
            )

        with patch.object(
            baseline,
            "run_batch_calibration",
            side_effect=inspect_runner,
        ) as runner:

            order.run_reversed_batch_calibration(
                "fixture.txt"
            )

            runner.assert_called_once_with("fixture.txt")

        self.assertIs(
            baseline.build_batches,
            original_builder,
        )

        self.assertEqual(
            baseline.BATCH_PROFILE,
            original_profile,
        )

    def test_patch_restored_after_failure(self):

        original_builder = baseline.build_batches
        original_profile = baseline.BATCH_PROFILE

        with patch.object(
            baseline,
            "run_batch_calibration",
            side_effect=RuntimeError("Synthetic failure"),
        ):

            with self.assertRaises(RuntimeError):

                order.run_reversed_batch_calibration(
                    "fixture.txt"
                )

        self.assertIs(
            baseline.build_batches,
            original_builder,
        )

        self.assertEqual(
            baseline.BATCH_PROFILE,
            original_profile,
        )
