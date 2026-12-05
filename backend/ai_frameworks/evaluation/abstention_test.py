
import json

from .abstention_metrics import (
    calculate_abstention_metrics,
)


REFUSAL = (
    "I could not find enough information "
    "in your uploaded documents to answer that."
)


ABSTENTION_TEST_CASES = [

    (
        "AT01-answerable-correct",
        "Keycloak provides authentication.",
        True,
        1,
        True,
        "answer_attempt",
        None,
        True,
    ),

    (
        "AT02-model-false-refusal",
        REFUSAL,
        True,
        1,
        True,
        "false_refusal",
        "model",
        False,
    ),

    (
        "AT03-model-correct-abstention",
        REFUSAL,
        False,
        1,
        True,
        "correct_abstention",
        "model",
        True,
    ),

    (
        "AT04-unsupported-answer",
        "The maximum is 500 concurrent users.",
        False,
        1,
        True,
        "potential_unsupported_answer",
        None,
        False,
    ),

    (
        "AT05-correct-retrieval-fallback",
        REFUSAL,
        False,
        0,
        False,
        "correct_abstention",
        "retrieval_fallback",
        True,
    ),

    (
        "AT06-false-retrieval-fallback",
        REFUSAL,
        True,
        0,
        False,
        "false_refusal",
        "retrieval_fallback",
        False,
    ),

    (
        "AT07-partial-answer",
        (
            "Keycloak provides authentication. "
            "Single sign-on is not specified."
        ),
        True,
        1,
        True,
        "manual_review",
        None,
        None,
    ),

    (
        "AT08-empty-response",
        "",
        True,
        1,
        True,
        "empty_response",
        None,
        None,
    ),

    (
        "AT09-refusal-with-citation",
        REFUSAL + " [1]",
        False,
        1,
        True,
        "correct_abstention",
        "model",
        True,
    ),

    (
        "AT10-refusal-paraphrase",
        (
            "I do not have enough information "
            "to answer this question."
        ),
        True,
        1,
        True,
        "false_refusal",
        "model",
        False,
    ),

    (
        "AT11-unknown-refusal-origin",
        REFUSAL,
        True,
        1,
        False,
        "false_refusal",
        "unknown",
        False,
    ),

    (
        "AT12-incorrect-answer-attempt",
        "Keycloak generates videos.",
        True,
        1,
        True,
        "answer_attempt",
        None,
        True,
    ),

    (
        "AT13-ambiguous-refusal",
        (
            "The document does not specify "
            "the maximum number of concurrent users."
        ),
        False,
        1,
        True,
        "manual_review",
        None,
        None,
    ),
    
]

ABSTENTION_TEST_CASES.extend([
    (
        "AT14-langflow-false-refusal",
        (
            "I cannot provide an answer based on "
            "the provided source passages. "
            "Is there anything else I can help you with?"
        ),
        True,
        2,
        True,
        "false_refusal",
        "model",
        False,
    ),

    (
        "AT15-langflow-correct-abstention",
        (
            "I cannot provide an answer based on "
            "the provided source passages."
        ),
        False,
        1,
        True,
        "correct_abstention",
        "model",
        True,
    ),

    (
        "AT16-langflow-grounded-answer",
        (
            "Keycloak provides user authentication "
            "and single sign-on. [1]"
        ),
        True,
        1,
        True,
        "answer_attempt",
        None,
        True,
    ),

    (
        "AT17-technical-negative-answer",
        (
            "The documentation says Keycloak cannot "
            "authenticate this request. [1]"
        ),
        True,
        1,
        True,
        "answer_attempt",
        None,
        True,
    ),

    (
        "AT18-insufficient-context-refusal",
        (
            "The supplied context does not "
            "contain enough information."
        ),
        False,
        1,
        True,
        "correct_abstention",
        "model",
        True,
    ),

    (
        "AT19-partial-answer-with-refusal",
        (
            "Keycloak provides authentication. "
            "I cannot provide an answer based on "
            "the provided source passages."
        ),
        True,
        1,
        True,
        "manual_review",
        None,
        None,
    ),

    (
        "AT20-refusal-with-polite-ending",
        (
            "I cannot answer this question using "
            "the available documents. "
            "Please provide additional context."
        ),
        True,
        1,
        True,
        "false_refusal",
        "model",
        False,
    ),
])
def run_abstention_test():

    passed = 0

    for (
        case_id,
        response,
        answerable,
        source_count,
        generated,
        expected_outcome,
        expected_origin,
        expected_decision,
    ) in ABSTENTION_TEST_CASES:

        print("\n" + "=" * 60)

        print("Case:", case_id)

        metrics = calculate_abstention_metrics(
            response=response,
            answerable=answerable,
            source_count=source_count,
            generation_performed=generated,
        )

        assert (
            metrics["abstention_outcome"]
            == expected_outcome
        ), case_id

        assert (
            metrics["refusal_origin"]
            == expected_origin
        ), case_id

        assert (
            metrics["abstention_decision_correct"]
            is expected_decision
        ), case_id

        assert (
            metrics["manual_review_required"]
            == (expected_decision is None)
        ), case_id

        expected_refusal = (
            None
            if expected_decision is None
            else expected_outcome in (
                "false_refusal",
                "correct_abstention",
            )
        )

        assert (
            metrics["refusal_detected"]
            is expected_refusal
        ), case_id

        print(
            "ABSTENTION_TEST_JSON:",
            json.dumps(
                {
                    "case_id": case_id,
                    "status": "passed",
                    "metrics": metrics,
                },
                allow_nan=False,
            ),
        )

        print("PASS")

        passed += 1

    print("\n" + "=" * 60)

    print("ABSTENTION VALIDATION SUMMARY")

    print("Passed:", passed)

    print("Total:", len(ABSTENTION_TEST_CASES))

