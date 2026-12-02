
import json
import math

from ai_frameworks.benchmarks.metrics import (
    calculate_citation_metrics,
    calculate_source_metrics,
)


CITATION_TEST_CASES = [

    {
        "id": "CT01-single-valid",
        "answer": "Authentication is required [1].",
        "sources": 1,
        "indices": [1],
        "valid": 1,
        "invalid": 0,
        "rate": 1.0,
        "coverage": 1.0,
        "all_valid": True,
    },

    {
        "id": "CT02-repeated-citation",
        "answer": "Authentication [1]. SSO [1].",
        "sources": 2,
        "indices": [1, 1],
        "valid": 2,
        "invalid": 0,
        "rate": 1.0,
        "coverage": 0.5,
        "all_valid": True,
    },

    {
        "id": "CT03-mixed-citations",
        "answer": "Authentication [1]. JWT [2]. Other [3].",
        "sources": 2,
        "indices": [1, 2, 3],
        "valid": 2,
        "invalid": 1,
        "rate": 2 / 3,
        "coverage": 1.0,
        "all_valid": False,
    },

    {
        "id": "CT04-missing-citation",
        "answer": "Authentication is required.",
        "sources": 2,
        "indices": [],
        "valid": 0,
        "invalid": 0,
        "rate": None,
        "coverage": 0.0,
        "all_valid": None,
    },

    {
        "id": "CT05-zero-index",
        "answer": "Authentication [0].",
        "sources": 2,
        "indices": [0],
        "valid": 0,
        "invalid": 1,
        "rate": 0.0,
        "coverage": 0.0,
        "all_valid": False,
    },

    {
        "id": "CT06-no-sources",
        "answer": "Authentication [1].",
        "sources": 0,
        "indices": [1],
        "valid": 0,
        "invalid": 1,
        "rate": 0.0,
        "coverage": None,
        "all_valid": False,
    },

    {
        "id": "CT07-correct-no-citation",
        "answer": (
            "I could not find enough information "
            "in your uploaded documents to answer that."
        ),
        "sources": 0,
        "indices": [],
        "valid": 0,
        "invalid": 0,
        "rate": None,
        "coverage": None,
        "all_valid": None,
    },

    {
        "id": "CT08-adjacent-citations",
        "answer": "The evidence supports this [1][2].",
        "sources": 3,
        "indices": [1, 2],
        "valid": 2,
        "invalid": 0,
        "rate": 1.0,
        "coverage": 2 / 3,
        "all_valid": True,
    },

    {
        "id": "CT09-repeated-invalid",
        "answer": "Claim [1]. Other [3]. Again [3].",
        "sources": 2,
        "indices": [1, 3, 3],
        "valid": 1,
        "invalid": 2,
        "rate": 1 / 3,
        "coverage": 0.5,
        "all_valid": False,
    },

    {
        "id": "CT10-unsupported-claim",
        "answer": "Keycloak generates videos [1].",
        "sources": 1,
        "indices": [1],
        "valid": 1,
        "invalid": 0,
        "rate": 1.0,
        "coverage": 1.0,
        "all_valid": True,
    },
]


def compare_number(
    actual,
    expected,
):

    if expected is None:

        assert actual is None

    else:

        assert math.isclose(
            actual,
            expected,
            abs_tol=1e-9,
        )


def run_citation_test():

    passed = 0

    for case in CITATION_TEST_CASES:

        print("\n" + "=" * 60)
        print("Case:", case["id"])

        metrics = calculate_citation_metrics(
            answer=case["answer"],
            source_count=case["sources"],
        )

        assert (
            metrics["citation_indices"]
            == case["indices"]
        )

        assert (
            metrics["citation_count"]
            == len(case["indices"])
        )

        assert (
            metrics["citation_present"]
            == bool(case["indices"])
        )

        assert (
            metrics["unique_citation_count"]
            == len(set(case["indices"]))
        )

        assert (
            metrics["valid_citation_occurrences"]
            == case["valid"]
        )

        assert (
            metrics["invalid_citation_occurrences"]
            == case["invalid"]
        )

        assert (
            metrics["citation_indices_valid"]
            is case["all_valid"]
        )

        compare_number(
            metrics["citation_validity_rate"],
            case["rate"],
        )

        compare_number(
            metrics["cited_source_coverage"],
            case["coverage"],
        )

        print(
            "CITATION_TEST_JSON:",
            json.dumps(
                {
                    "case_id": case["id"],
                    "status": "passed",
                    "metrics": metrics,
                },
                allow_nan=False,
            ),
        )

        print("PASS")

        passed += 1

    # Verify backward compatibility.

    passages = [
        {"similarity": 0.8},
        {"similarity": 0.6},
    ]

    metrics = calculate_source_metrics(
        passages,
        "Claim [1]. Again [1]. Other [3].",
    )

    assert metrics["retrieved_chunks"] == 2

    assert metrics["average_similarity"] == 0.7

    assert metrics["highest_similarity"] == 0.8

    assert metrics["valid_citations"] == 1

    assert metrics["invalid_citations"] == 1

    assert metrics["citation_count"] == 3

    assert (
        metrics["valid_citation_occurrences"]
        == 2
    )

    print("\nBACKWARD COMPATIBILITY: PASS")

    print("\n" + "=" * 60)
    print("CITATION VALIDATION SUMMARY")
    print("Passed:", passed)
    print("Total:", len(CITATION_TEST_CASES))
