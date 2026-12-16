
import json
import hashlib

from copy import deepcopy
from pathlib import Path

from .application_evaluator import (
    load_capture_records,
    run_application_evaluation,
)


INPUT_FILE = "/tmp/rag-context-capture-v1.txt"

OUTPUT_FILE = "/tmp/rag-precision-validation.txt"

IRRELEVANT_CONTEXT = (
    "A rainy cafe contains wooden tables, "
    "warm lamps and comfortable chairs. "
    "Soft music plays in the background."
)


def run_precision_validation():

    records = load_capture_records(
        INPUT_FILE
    )

    base = next(
        record
        for record in records
        if record["case_id"] == (
            "R01-framework-comparison"
        )
        and record["engine"] == "custom"
    )

    relevant = base["retrieved_contexts"][0]

    cases = [
        (
            "P01-relevant-only",
            [relevant],
            1.0,
        ),
        (
            "P02-relevant-first",
            [relevant, IRRELEVANT_CONTEXT],
            1.0,
        ),
        (
            "P03-irrelevant-first",
            [IRRELEVANT_CONTEXT, relevant],
            0.5,
        ),
        (
            "P04-irrelevant-only",
            [IRRELEVANT_CONTEXT],
            0.0,
        ),
    ]

    lines = []

    for case_id, contexts, expected in cases:

        record = deepcopy(base)

        record["case_id"] = case_id

        record["record_origin"] = (
            "synthetic-ranking-validation"
        )

        record["top_k"] = len(contexts)

        record["retrieved_contexts"] = contexts

        record["context_characters"] = sum(
            len(context)
            for context in contexts
        )

        record["context_sha256"] = [
            hashlib.sha256(
                context.encode("utf-8")
            ).hexdigest()
            for context in contexts
        ]

        # Synthetic source identifiers.
        # These are not actual database records.

        record["sources"] = [
            {
                "document_id": (
                    2 if context == relevant
                    else -1
                ),
                "chunk_index": 0,
                "similarity": None,
            }
            for context in contexts
        ]

        record["metrics"] = {}
        record["response"] = ""
        record["generation_performed"] = False

        record["expected_precision"] = expected

        lines.append(
            "CAPTURE_JSON: "
            + json.dumps(
                record,
                ensure_ascii=True,
                allow_nan=False,
            )
        )

        print(
            "Validation case:",
            case_id,
            "Expected:",
            expected,
            flush=True,
        )

    Path(OUTPUT_FILE).write_text(
        "\n".join(lines),
        encoding="utf-8",
    )

    print(
        "Synthetic ranking validation prepared.",
        flush=True,
    )

    run_application_evaluation(
        OUTPUT_FILE
    )
