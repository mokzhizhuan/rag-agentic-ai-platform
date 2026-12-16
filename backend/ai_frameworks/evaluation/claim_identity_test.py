
from .claim_identity import (
    build_claim_map,
    validate_claim_verdicts,
)

from .guarded_metrics import (
    EvaluationValidationError,
)


def make_verdict(claim_id, verdict=1):

    return {
        "claim_id": claim_id,
        "verdict": verdict,
        "reason": "Synthetic test verdict.",
    }


def run_claim_identity_validation():

    claims = [
        "The backend uses port 8000.",
        "Authentication is required.",
        'The configured label is "Production".',
    ]

    claim_map = build_claim_map(claims)

    cases = [
        (
            "I01-valid-ordered",
            [
                make_verdict("C001"),
                make_verdict("C002"),
                make_verdict("C003"),
            ],
            True,
        ),
        (
            "I02-valid-reordered",
            [
                make_verdict("C003"),
                make_verdict("C001"),
                make_verdict("C002"),
            ],
            True,
        ),
        (
            "I03-missing-id",
            [
                make_verdict("C001"),
                make_verdict("C002"),
            ],
            False,
        ),
        (
            "I04-duplicate-id",
            [
                make_verdict("C001"),
                make_verdict("C001"),
                make_verdict("C003"),
            ],
            False,
        ),
        (
            "I05-unknown-id",
            [
                make_verdict("C001"),
                make_verdict("C002"),
                make_verdict("C999"),
            ],
            False,
        ),
        (
            "I06-invalid-verdict",
            [
                make_verdict("C001", 2),
                make_verdict("C002"),
                make_verdict("C003"),
            ],
            False,
        ),
        (
            "I07-valid-zero-verdicts",
            [
                make_verdict("C001", 0),
                make_verdict("C002", 0),
                make_verdict("C003", 0),
            ],
            True,
        ),
        (
            "I08-invalid-boolean-verdict",
            [
                make_verdict("C001", True),
                make_verdict("C002"),
                make_verdict("C003"),
            ],
            False,
        ),
        (
            "I09-invalid-string-verdict",
            [
                make_verdict("C001", "1"),
                make_verdict("C002"),
                make_verdict("C003"),
            ],
            False,
        ),
    ]

    passed = 0

    for case_id, verdicts, expected in cases:

        print("\n" + "=" * 60)
        print("Test:", case_id)

        accepted = False

        try:

            result = validate_claim_verdicts(
                claim_map,
                verdicts,
            )

            assert [
                item["statement"]
                for item in result
            ] == claims

            input_verdicts = {
                item["claim_id"]: item["verdict"]
                for item in verdicts
            }

            assert [
                item["verdict"]
                for item in result
            ] == [
                input_verdicts[claim_id]
                for claim_id in claim_map
            ]

            accepted = True

            print("Result:", result)

        except EvaluationValidationError as exc:

            print("Rejected:", str(exc))

        assert accepted == expected

        print("PASS")

        passed += 1

    print("\n" + "=" * 60)
    print("CLAIM IDENTITY VALIDATION SUMMARY")
    print("Passed:", passed)
    print("Total:", len(cases))
