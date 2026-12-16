"""Claim extraction calibration using the original ID-V2 evaluator."""

import os
import json
import asyncio
import hashlib

from pathlib import Path
from collections import Counter
from time import perf_counter

from .judge_calibration_dataset import (
    BASELINE_CAPTURE_SHA256,
)

from .application_evaluator import (
    load_capture_records,
)

from .answer_metrics import (
    build_answer_metrics,
)

from .config import (
    OLLAMA_BASE_URL,
    JUDGE_MODEL,
    EVALUATION_TIMEOUT,
)


EXTRACTION_PROFILE = "claim-extraction-calibration-v1"

ANSWER_PROFILE = "local-unified-id-v2"


EXTRACTION_CASES = (
    (
        "C01",
        "R01-framework-comparison",
        "custom",
        (
            "LangChain provides model integration.",
            "LangChain provides prompt templates.",
            "LangChain provides document retrieval.",
            "LangChain provides text splitting.",
            "LangGraph provides stateful agent workflows.",
            "LangGraph provides conditional routing.",
        ),
    ),
    (
        "C02",
        "R01-framework-comparison",
        "langchain",
        (),
    ),
    (
        "C03",
        "R01-framework-comparison",
        "langgraph",
        (),
    ),
    (
        "C04",
        "R01-framework-comparison",
        "langflow",
        (
            "LangChain provides model integration.",
            "LangChain provides prompt templates.",
            "LangChain provides document retrieval.",
            "LangChain provides text splitting.",
            "LangGraph provides stateful agent workflows.",
            "LangGraph provides conditional routing.",
        ),
    ),
    (
        "C05",
        "R04-database",
        "custom",
        (
            "PostgreSQL stores application data.",
            "pgvector provides vector similarity search.",
        ),
    ),
    (
        "C06",
        "R05-embeddings",
        "langflow",
        (
            "Ollama uses nomic-embed-text for local embeddings.",
            "The local embeddings have 768 dimensions.",
        ),
    ),
    (
        "C07",
        "R06-secret-management",
        "custom",
        (
            "Docker Secrets protects the OpenAI API key.",
        ),
    ),
    (
        "C08",
        "R06-secret-management",
        "langflow",
        (
            "Docker Secrets protects the OpenAI API key.",
            "The protection prevents frontend exposure of the OpenAI API key.",
        ),
    ),
    (
        "C09",
        "R07-langchain",
        "custom",
        (
            "LangChain provides model integration.",
            "LangChain provides prompt templates.",
            "LangChain provides document retrieval.",
            "LangChain provides text splitting.",
        ),
    ),
    (
        "C10",
        "R08-langgraph",
        "langchain",
        (
            "LangGraph provides stateful agent workflows.",
            "LangGraph provides conditional routing.",
        ),
    ),
    (
        "C11",
        "R09-unanswerable",
        "langflow",
        (),
    ),
    (
        "C12",
        "R10-textnode",
        "langgraph",
        (
            "TextNode stores text in LlamaIndex.",
            "TextNode stores associated metadata in LlamaIndex.",
        ),
    ),
)


def load_extraction_cases(file_path):

    path = Path(file_path)

    if hashlib.sha256(path.read_bytes()).hexdigest() != (
        BASELINE_CAPTURE_SHA256
    ):
        raise ValueError("Original capture checksum mismatch.")

    records = load_capture_records(path)

    if len(records) != 50:
        raise ValueError("Expected 50 original captures.")

    index = {
        (row["case_id"], row["engine"]): row
        for row in records
    }

    if len(index) != 50:
        raise ValueError("Duplicate original capture identities.")

    fixtures = []
    seen = set()

    for fixture_id, case_id, engine, expected in EXTRACTION_CASES:

        if fixture_id in seen:
            raise ValueError("Duplicate extraction fixture ID.")

        seen.add(fixture_id)

        row = index[(case_id, engine)]

        fixtures.append({
            "fixture_id": fixture_id,
            "case_id": case_id,
            "engine": engine,
            "question": row["question"],
            "response": row["response"],
            "expected_fact_units": list(expected),
        })

    if len(fixtures) != 12:
        raise ValueError("Expected 12 extraction fixtures.")

    return fixtures


async def calibrate_extraction(file_path):

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"

    if OLLAMA_BASE_URL.rstrip("/") != (
        "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError("Local Ollama endpoint required.")

    import instructor

    from openai import AsyncOpenAI
    from ragas.llms import llm_factory

    fixtures = load_extraction_cases(file_path)

    counts = Counter()

    total_duration = 0.0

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
        )

        metrics = build_answer_metrics(
            judge,
            profile=ANSWER_PROFILE,
        )

        faithfulness = metrics["faithfulness"]

        for fixture in fixtures:

            start = perf_counter()

            result = {
                **fixture,
                "extraction_profile": EXTRACTION_PROFILE,
                "answer_metric_profile": ANSWER_PROFILE,
                "judge_model": JUDGE_MODEL,
                "extracted_claims": None,
                "extracted_claim_count": None,
                "expected_fact_count": len(
                    fixture["expected_fact_units"]
                ),
                "status": "failed",
                "error_type": None,
                "review_status": "pending_manual_review",
            }

            try:

                # Expected labels and evidence are not sent.
                # Test the actual claim extraction path only.

                claims = await asyncio.wait_for(
                    faithfulness._create_statements(
                        question=fixture["question"],
                        response=fixture["response"],
                    ),
                    timeout=EVALUATION_TIMEOUT,
                )

                if not isinstance(claims, list):
                    raise ValueError("Invalid extracted claim list.")

                if any(
                    not isinstance(claim, str)
                    or not claim.strip()
                    for claim in claims
                ):
                    raise ValueError("Invalid extracted claim.")

                result.update({
                    "extracted_claims": claims,
                    "extracted_claim_count": len(claims),
                    "status": "success",
                })

            except Exception as exc:

                result["error_type"] = type(exc).__name__

            duration = round(
                perf_counter() - start,
                3,
            )

            result["duration_seconds"] = duration

            total_duration += duration

            counts[result["status"]] += 1

            print(
                "CLAIM_EXTRACTION_JSON:",
                json.dumps(
                    result,
                    ensure_ascii=True,
                    allow_nan=False,
                ),
                flush=True,
            )

    summary = {
        "extraction_profile": EXTRACTION_PROFILE,
        "answer_metric_profile": ANSWER_PROFILE,
        "judge_model": JUDGE_MODEL,
        "total": len(fixtures),
        "statuses": dict(counts),
        "coverage": (
            counts["success"] / len(fixtures)
        ),
        "duration_seconds": round(total_duration, 3),
        "semantic_review": "pending",
    }

    print(
        "CLAIM_EXTRACTION_SUMMARY_JSON:",
        json.dumps(summary, allow_nan=False),
        flush=True,
    )


def run_extraction_calibration(file_path):

    asyncio.run(calibrate_extraction(file_path))
