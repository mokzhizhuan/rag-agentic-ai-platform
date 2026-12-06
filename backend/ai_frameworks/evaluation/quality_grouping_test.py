
import json

from copy import deepcopy
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.test import SimpleTestCase

from ai_frameworks.evaluation.quality_evaluator import (
    evaluate_quality_record,
    quality_configuration,
    quality_configuration_key,
    group_quality_results,
    summarize_quality,
    summarize_quality_groups,
    run_quality_evaluation,
)

from ai_frameworks.evaluation.scope_metadata import (
    canonical_sha256,
)

from ai_frameworks.evaluation.scope_metadata_test import (
    synthetic_capture,
)


def quality_row():
    return evaluate_quality_record(
        synthetic_capture()
    )


def refresh_fingerprint(metadata):

    metadata["dataset_sha256"] = canonical_sha256({
        "dataset_documents":
            metadata["dataset_documents"],

        "embedding_provider":
            metadata["embedding_provider"],

        "embedding_model":
            metadata["embedding_model"],
    })


def owner_wide_metadata():

    return {
        "retrieval_scope_profile": "owner-wide-v1",
        "embedding_provider": "ollama",
        "embedding_model": "nomic-embed-text",
        "scope_document_ids": None,
        "dataset_documents": [],
        "dataset_sha256": None,
    }


class QualityGroupingTests(SimpleTestCase):


    def test_empty_groups(self):

        self.assertEqual(
            group_quality_results([]),
            [],
        )

        self.assertEqual(
            summarize_quality_groups([]),
            [],
        )

    def test_single_configuration(self):

        a = quality_row()
        b = deepcopy(a)

        groups = group_quality_results([a, b])

        self.assertEqual(len(groups), 1)

        self.assertEqual(len(groups[0]), 2)

    def test_compatible_frameworks_group_together(self):

        a = quality_row()
        b = deepcopy(a)

        b["engine"] = "langchain"

        summaries = summarize_quality_groups([a, b])

        self.assertEqual(len(summaries), 1)

        self.assertEqual(
            summaries[0]["engine_counts"],
            {
                a["engine"]: 1,
                "langchain": 1,
            },
        )

    def test_different_dataset_fingerprints_separate(self):

        a = quality_row()
        b = deepcopy(a)

        metadata = b["retrieval_metadata"]

        metadata["dataset_documents"][0][
            "content_sha256"
        ] = "d" * 64

        refresh_fingerprint(metadata)

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_local_document_ids_do_not_split_corpus(self):

        a = quality_row()
        b = deepcopy(a)

        b["retrieval_metadata"][
            "scope_document_ids"
        ] = [100, 200]

        self.assertEqual(
            quality_configuration_key(a),
            quality_configuration_key(b),
        )

    def test_owner_wide_and_controlled_separate(self):

        a = quality_row()
        b = deepcopy(a)

        b["retrieval_metadata"] = owner_wide_metadata()

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_historical_scope_separate(self):

        a = quality_row()
        b = deepcopy(a)

        del b["retrieval_metadata"]

        self.assertEqual(
            quality_configuration(b)[
                "retrieval_scope_profile"
            ],
            "legacy-unspecified-v1",
        )

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_different_embedding_models_separate(self):

        a = quality_row()
        b = deepcopy(a)

        metadata = b["retrieval_metadata"]

        metadata["embedding_model"] = "other-model"

        refresh_fingerprint(metadata)

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_different_generation_models_separate(self):

        a = quality_row()
        b = deepcopy(a)

        b["generation_model"] = "another-model"

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_different_prompt_profiles_separate(self):

        a = quality_row()
        b = deepcopy(a)

        b["prompt_profile"] = "langflow-workflow-v1"

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_different_top_k_separate(self):

        a = quality_row()
        b = deepcopy(a)

        b["top_k"] = a["top_k"] + 1

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_different_thresholds_separate(self):

        a = quality_row()
        b = deepcopy(a)

        b["threshold"] = 0.75

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_different_abstention_versions_separate(self):

        a = quality_row()

        a["retrieval_metadata"] = owner_wide_metadata()

        b = deepcopy(a)

        b["abstention_metrics"][
            "abstention_profile"
        ] = "abstention-heuristic-v1"

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_missing_abstention_profile_is_legacy(self):

        a = quality_row()

        del a["abstention_metrics"]["abstention_profile"]

        self.assertEqual(
            quality_configuration(a)["abstention_profile"],
            "legacy-unspecified-v1",
        )

    def test_different_quality_profiles_separate(self):

        a = quality_row()
        b = deepcopy(a)

        b["quality_profile"] = "another-quality-profile"

        self.assertEqual(
            len(group_quality_results([a, b])),
            2,
        )

    def test_direct_incompatible_summary_rejected(self):

        a = quality_row()
        b = deepcopy(a)

        b["top_k"] = a["top_k"] + 1

        with self.assertRaisesRegex(
            ValueError,
            "incompatible quality",
        ):

            summarize_quality([a, b])

    def test_quality_metrics_calculated_independently(self):

        a = quality_row()
        b = deepcopy(a)

        b["top_k"] = a["top_k"] + 1

        a["abstention_metrics"].update({
            "answerable": True,
            "false_refusal": False,
            "abstention_decision_correct": True,
        })

        b["abstention_metrics"].update({
            "answerable": True,
            "false_refusal": True,
            "abstention_decision_correct": False,
        })

        summaries = summarize_quality_groups([a, b])

        self.assertEqual(len(summaries), 2)

        self.assertEqual(
            summaries[0]["false_refusal_rate"],
            0,
        )

        self.assertEqual(
            summaries[1]["false_refusal_rate"],
            1,
        )

        self.assertEqual(
            summaries[0]["abstention_decision_accuracy"],
            1,
        )

        self.assertEqual(
            summaries[1]["abstention_decision_accuracy"],
            0,
        )

    def test_invalid_metadata_rejected(self):

        a = quality_row()

        a["retrieval_metadata"][
            "dataset_sha256"
        ] = "invalid"

        with self.assertRaises(ValueError):

            group_quality_results([a])

    def test_grouping_does_not_modify_records(self):

        a = quality_row()
        b = deepcopy(a)

        original = deepcopy([a, b])

        summarize_quality_groups([a, b])

        self.assertEqual([a, b], original)

    def execute_quality_file(self, records):

        output = StringIO()

        with TemporaryDirectory() as directory:

            path = Path(directory) / "capture.txt"

            path.write_text(
                "\n".join(
                    "CAPTURE_JSON: " + json.dumps(record)
                    for record in records
                ),
                encoding="utf-8",
            )

            with redirect_stdout(output):

                run_quality_evaluation(path)

        quality_rows = []

        group_summaries = []

        final_summaries = []

        for line in output.getvalue().splitlines():

            if line.startswith("QUALITY_JSON:"):

                quality_rows.append(
                    json.loads(line.split(":", 1)[1])
                )

            elif line.startswith(
                "QUALITY_GROUP_SUMMARY_JSON:"
            ):

                group_summaries.append(
                    json.loads(line.split(":", 1)[1])
                )

            elif line.startswith(
                "QUALITY_SUMMARY_JSON:"
            ):

                final_summaries.append(
                    json.loads(line.split(":", 1)[1])
                )

        self.assertEqual(len(final_summaries), 1)

        return (
            quality_rows,
            group_summaries,
            final_summaries[0],
        )

    def test_single_configuration_output_compatible(self):

        rows, groups, summary = self.execute_quality_file([
            synthetic_capture(),
        ])

        self.assertEqual(len(rows), 1)

        self.assertEqual(len(groups), 1)

        self.assertEqual(summary["records"], 1)

        self.assertEqual(summary["successful"], 1)

        self.assertIn(
            "abstention_decision_accuracy",
            summary,
        )

    def test_mixed_configuration_output_not_pooled(self):

        a = synthetic_capture()

        b = deepcopy(a)

        b["top_k"] = a["top_k"] + 1

        rows, groups, summary = self.execute_quality_file([
            a,
            b,
        ])

        self.assertEqual(len(rows), 2)

        self.assertEqual(len(groups), 2)

        self.assertEqual(
            summary["configuration_groups"],
            2,
        )

        self.assertFalse(
            summary["pooled_metrics"]
        )

        self.assertEqual(summary["successful"], 2)

        self.assertNotIn(
            "abstention_decision_accuracy",
            summary,
        )

        self.assertNotIn(
            "false_refusal_rate",
            summary,
        )

    def test_partial_failure_emits_final_summary(self):

        a = synthetic_capture()
        b = deepcopy(a)

        b["top_k"] = a["top_k"] + 1

        output = StringIO()

        with TemporaryDirectory() as directory:

            path = Path(directory) / "capture.txt"

            path.write_text(
                "\n".join(
                    "CAPTURE_JSON: " + json.dumps(record)
                    for record in [a, b]
                ),
                encoding="utf-8",
            )

            valid_result = evaluate_quality_record(a)

            with patch(
                "ai_frameworks.evaluation.quality_evaluator"
                ".evaluate_quality_record",
                side_effect=[
                    valid_result,
                    RuntimeError("Synthetic failure"),
                ],
            ):

                with redirect_stdout(output):

                    with self.assertRaisesRegex(
                        RuntimeError,
                        "One or more quality evaluations failed",
                    ):
                        run_quality_evaluation(path)

        lines = output.getvalue().splitlines()

        summaries = [
            json.loads(line.split(":", 1)[1])
            for line in lines
            if line.startswith("QUALITY_SUMMARY_JSON:")
        ]

        failures = [
            line
            for line in lines
            if line.startswith("QUALITY_FAILED:")
        ]

        self.assertEqual(len(summaries), 1)
        self.assertEqual(len(failures), 1)

        self.assertEqual(
            summaries[0]["input_records"],
            2,
        )

        self.assertEqual(
            summaries[0]["successful"],
            1,
        )

        self.assertEqual(
            summaries[0]["failed"],
            1,
        )

    def test_complete_failure_emits_final_summary(self):

        record = synthetic_capture()

        output = StringIO()

        with TemporaryDirectory() as directory:

            path = Path(directory) / "capture.txt"

            path.write_text(
                "CAPTURE_JSON: " + json.dumps(record),
                encoding="utf-8",
            )

            with patch(
                "ai_frameworks.evaluation.quality_evaluator"
                ".evaluate_quality_record",
                side_effect=RuntimeError(
                    "Synthetic failure"
                ),
            ):

                with redirect_stdout(output):

                    with self.assertRaisesRegex(
                        RuntimeError,
                        "One or more quality evaluations failed",
                    ):
                        run_quality_evaluation(path)

        lines = output.getvalue().splitlines()

        summaries = [
            json.loads(line.split(":", 1)[1])
            for line in lines
            if line.startswith("QUALITY_SUMMARY_JSON:")
        ]

        successes = [
            line
            for line in lines
            if line.startswith("QUALITY_JSON:")
        ]

        self.assertEqual(len(summaries), 1)
        self.assertEqual(len(successes), 0)

        self.assertEqual(
            summaries[0]["input_records"],
            1,
        )

        self.assertEqual(
            summaries[0]["successful"],
            0,
        )

        self.assertEqual(
            summaries[0]["failed"],
            1,
        )

    def test_controlled_v2_and_v3_groups_separate(self):

        v3 = quality_row()
        v2 = deepcopy(v3)

        v2["abstention_metrics"][
            "abstention_profile"
        ] = "abstention-heuristic-v2"

        self.assertEqual(
            v3["abstention_metrics"][
                "abstention_profile"
            ],
            "abstention-heuristic-v3",
        )

        summaries = summarize_quality_groups(
            [v2, v3]
        )

        self.assertEqual(len(summaries), 2)

        profiles = {
            summary["configuration"][
                "abstention_profile"
            ]
            for summary in summaries
        }

        self.assertEqual(
            profiles,
            {
                "abstention-heuristic-v2",
                "abstention-heuristic-v3",
            },
        )

    def test_mixed_abstention_versions_cannot_be_pooled(self):

        v3 = quality_row()
        v2 = deepcopy(v3)

        v2["abstention_metrics"][
            "abstention_profile"
        ] = "abstention-heuristic-v2"

        with self.assertRaisesRegex(
            ValueError,
            "incompatible quality",
        ):

            summarize_quality([v2, v3])
