"""Calibration of automated reference-only extraction."""

import os
import json
import asyncio
import hashlib

from pathlib import Path
from collections import defaultdict, Counter
from time import perf_counter

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)

from .application_dataset import APPLICATION_TEST_CASES

from .application_evaluator import load_capture_records

from .judge_calibration_dataset import (
    BASELINE_CAPTURE_SHA256,
)

from .reference_claim_extraction import (
    REFERENCE_EXTRACTION_PROFILE,
    build_reference_decomposer,
    extract_reference_claims,
)


CALIBRATION_PROFILE = "reference-extraction-controls-v1"


LANGCHAIN_CLAIMS = (
    "LangChain provides model integration.",
    "LangChain provides prompt templates.",
    "LangChain provides document retrieval.",
    "LangChain provides text splitting.",
)

LANGGRAPH_CLAIMS = (
    "LangGraph provides stateful agent workflows.",
    "LangGraph provides conditional routing.",
)


EXPECTED_CLAIMS = {
    "R01-framework-comparison": (
        LANGCHAIN_CLAIMS + LANGGRAPH_CLAIMS
    ),
    "R02-keycloak": (
        "Keycloak provides user authentication.",
        "Keycloak provides single sign-on.",
    ),
    "R03-django-jwt": (
        "Django validates JWT access tokens before allowing API access.",
    ),
    "R04-database": (
        "PostgreSQL stores application data.",
        "pgvector provides vector similarity search.",
    ),
    "R05-embeddings": (
        "Ollama generates local embeddings using nomic-embed-text.",
    ),
    "R06-secret-management": (
        "Docker Secrets protects the OpenAI API key from frontend exposure.",
    ),
    "R07-langchain": LANGCHAIN_CLAIMS,
    "R08-langgraph": LANGGRAPH_CLAIMS,
    "R09-unanswerable": (),
    "R10-textnode": (
        "TextNode stores text.",
        "TextNode stores associated metadata.",
    ),
}


EXPECTED_ENGINES = {
    "custom",
    "langchain",
    "langgraph",
    "llamaindex",
    "langflow",
}


def emit(marker, record):

    print(
        marker + ":",
        json.dumps(
            record,
            ensure_ascii=True,
            allow_nan=False,
        ),
        flush=True,
    )


def load_reference_fixtures(file_path):

    path = Path(file_path)

    if hashlib.sha256(
        path.read_bytes()
    ).hexdigest() != BASELINE_CAPTURE_SHA256:
        raise ValueError("Frozen capture checksum mismatch.")

    records = load_capture_records(str(path))

    if len(records) != 50:
        raise ValueError("Expected 50 frozen captures.")

    groups = defaultdict(list)

    for record in records:
        groups[record["case_id"]].append(record)

    dataset = {
        row["id"]: row
        for row in APPLICATION_TEST_CASES
    }

    if len(dataset) != 10:
        raise ValueError("Unexpected application dataset.")

    if set(groups) != set(EXPECTED_CLAIMS):
        raise ValueError("Unexpected frozen reference cases.")

    if set(dataset) != set(EXPECTED_CLAIMS):
        raise ValueError("Application dataset identity mismatch.")

    fixtures = []

    for case_id, rows in sorted(groups.items()):

        if len(rows) != 5:
            raise ValueError("Expected five framework records.")

        if {r["engine"] for r in rows} != EXPECTED_ENGINES:
            raise ValueError("Framework identity mismatch.")

        original = dataset[case_id]

        for row in rows:

            if (
                row["reference"] != original["reference"]
                or row["question"] != original["question"]
                or row["answerable"] is not original["answerable"]
            ):
                raise ValueError("Reference dataset mismatch.")

        reference = original["reference"]

        expected = EXPECTED_CLAIMS[case_id]

        if original["answerable"] != bool(expected):
            raise ValueError("Expected claim identity mismatch.")

        fixtures.append({
            "case_id": case_id,
            "reference": reference,
            "answerable": original["answerable"],
            "reference_sha256": hashlib.sha256(
                reference.encode("utf-8")
            ).hexdigest(),
            "expected_claims": list(expected),
        })

    if sum(
        len(f["expected_claims"])
        for f in fixtures
    ) != 21:
        raise ValueError("Expected 21 reference claim units.")

    return fixtures


async def calibrate_reference_extraction(file_path):

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama endpoint required.")

    if JUDGE_MODEL != "qwen2.5:3b":
        raise RuntimeError("Original Qwen judge required.")

    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory

    fixtures = load_reference_fixtures(file_path)

    outcomes = []

    async with AsyncOpenAI(
        api_key="ollama",
        base_url=OLLAMA_BASE_URL,
        timeout=EVALUATION_TIMEOUT,
        max_retries=0,
    ) as client:

        judge = llm_factory(
            JUDGE_MODEL,
            provider="openai",
            client=client,
            adapter="instructor",
            mode=instructor.Mode.JSON_SCHEMA,
            temperature=0.0,
            max_tokens=1024,
        )

        decomposer = build_reference_decomposer(
            judge
        )

        for fixture in fixtures:

            start = perf_counter()

            row = {
                **fixture,
                "calibration_profile": CALIBRATION_PROFILE,
                "profile": REFERENCE_EXTRACTION_PROFILE,
                "judge_model": JUDGE_MODEL,
                "expected_claim_count": len(
                    fixture["expected_claims"]
                ),
                "reference_claims": None,
                "raw_claims": None,
                "actual_claim_count": None,
                "count_match": False,
                "exact_claim_set_match": False,
                "status": "failed",
                "error_type": None,
                "logical_calls": None,
                "review_required": True,
                "semantic_review": "pending",
                "diagnostics": None,
            }

            try:

                result = await asyncio.wait_for(
                    extract_reference_claims(
                        decomposer=decomposer,
                        reference=fixture["reference"],
                        answerable=fixture["answerable"],
                    ),
                    timeout=EVALUATION_TIMEOUT,
                )

                row.update(result)

                actual = result["reference_claims"]
                expected = fixture["expected_claims"]

                row["actual_claim_count"] = len(actual)

                row["count_match"] = (
                    len(actual) == len(expected)
                )

                row["exact_claim_set_match"] = (
                    set(actual) == set(expected)
                )

                if not fixture["answerable"]:
                    row["semantic_review"] = "not_applicable"

            except Exception as exc:

                row["error_type"] = type(exc).__name__

            row["duration_seconds"] = round(
                perf_counter() - start,
                3,
            )

            outcomes.append(row)

            emit("REFERENCE_EXTRACTION_JSON", row)

    answerable_rows = [
        row for row in outcomes
        if row["answerable"]
    ]

    emit(
        "REFERENCE_EXTRACTION_SUMMARY_JSON",
        {
            "calibration_profile": CALIBRATION_PROFILE,
            "profile": REFERENCE_EXTRACTION_PROFILE,
            "judge_model": JUDGE_MODEL,
            "total": len(outcomes),
            "answerable": len(answerable_rows),
            "statuses": dict(Counter(
                row["status"] for row in outcomes
            )),
            "expected_claim_units": 21,
            "extracted_claim_units": sum(
                row["actual_claim_count"] or 0
                for row in answerable_rows
            ),
            "count_matches": sum(
                row["count_match"]
                for row in answerable_rows
            ),
            "exact_claim_set_matches": sum(
                row["exact_claim_set_match"]
                for row in answerable_rows
            ),
            "completed_logical_calls": sum(
                row["logical_calls"] or 0
                for row in outcomes
            ),
            "duration_seconds": round(
                sum(
                    row["duration_seconds"]
                    for row in outcomes
                ),
                3,
            ),
            "semantic_review": "pending",
        },
    )


def run_reference_extraction_calibration(file_path):

    asyncio.run(
        calibrate_reference_extraction(file_path)
    )
