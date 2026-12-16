
import json
import hashlib

from copy import deepcopy
from pathlib import Path

from .application_evaluator import (
    load_capture_records,
    run_application_evaluation,
)


INPUT_FILE = "/tmp/rag-context-capture-v1.txt"

OUTPUT_FILE = "/tmp/rag-recall-validation.txt"


POSTGRES_CONTEXT = (
    "PostgreSQL stores application data."
)

PGVECTOR_CONTEXT = (
    "pgvector provides vector similarity search."
)

IRRELEVANT_CONTEXT = (
    "A rainy cafe contains wooden tables "
    "and warm lamps."
)


def run_recall_validation():

    records = load_capture_records(
        INPUT_FILE
    )

    base = records[0]

    cases = [
        (
            "C01-complete",
            [
                POSTGRES_CONTEXT
                + " "
                + PGVECTOR_CONTEXT
            ],
            1.0,
        ),
        (
            "C02-postgresql-only",
            [POSTGRES_CONTEXT],
            0.5,
        ),
        (
            "C03-pgvector-only",
            [PGVECTOR_CONTEXT],
            0.5,
        ),
        (
            "C04-irrelevant",
            [IRRELEVANT_CONTEXT],
            0.0,
        ),
        (
            "C05-empty-retrieval",
            [],
            0.0,
        ),
        (
            "C06-multiple-passages",
            [
                POSTGRES_CONTEXT,
                PGVECTOR_CONTEXT,
            ],
            1.0,
        ),
    ]

    lines = []

    for case_id, contexts, expected in cases:

        record = deepcopy(base)

        record.update({
            "case_id": case_id,

            "record_origin": (
                "synthetic-recall-validation"
            ),

            "question": (
                "What are the roles of "
                "PostgreSQL and pgvector?"
            ),

            "reference": (
                POSTGRES_CONTEXT
                + " "
                + PGVECTOR_CONTEXT
            ),

            "answerable": True,

            "response": "",

            "generation_performed": False,

            "top_k": 2,

            "retrieved_contexts": contexts,

            "context_characters": sum(
                len(context)
                for context in contexts
            ),

            "context_sha256": [
                hashlib.sha256(
                    context.encode("utf-8")
                ).hexdigest()
                for context in contexts
            ],

            "sources": [
                {
                    "document_id": -1,
                    "chunk_index": index,
                    "similarity": None,
                }
                for index, context
                in enumerate(contexts)
            ],

            "metrics": {},

            "expected_recall": expected,
        })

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

    run_application_evaluation(
        OUTPUT_FILE,
        "context_recall",
    )
