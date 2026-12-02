
from pydantic import ValidationError

from .id_verification import (
    build_verdict_output_schema,
)


def make_verdicts(count):

    return [
        {
            "claim_id": f"C{index:03d}",
            "verdict": 1,
            "reason": "Synthetic validation.",
        }
        for index in range(1, count + 1)
    ]


def run_schema_validation():

    cases = [
        ("S01-exact-seven", 7, 7, True),
        ("S02-empty-array", 7, 0, False),
        ("S03-missing-verdict", 7, 6, False),
        ("S04-extra-verdict", 7, 8, False),
        ("S05-exact-six", 6, 6, True),
        ("S06-single-claim", 1, 1, True),
        ("S07-missing-single", 1, 0, False),
    ]

    passed = 0

    for (
        case_id,
        expected_count,
        actual_count,
        expected_acceptance,
    ) in cases:

        print("\n" + "=" * 60)
        print("Test:", case_id)

        schema = build_verdict_output_schema(
            expected_count
        )

        properties = (
            schema.model_json_schema()
            ["properties"]["verdicts"]
        )

        assert (
            properties["minItems"]
            == expected_count
        )

        assert (
            properties["maxItems"]
            == expected_count
        )

        print("Expected count:", expected_count)
        print("Actual count:", actual_count)

        accepted = False

        try:

            result = schema.model_validate({
                "verdicts": make_verdicts(
                    actual_count
                ),
            })

            assert (
                len(result.verdicts)
                == expected_count
            )

            accepted = True

        except ValidationError:

            print("Invalid verdict count rejected.")

        assert accepted == expected_acceptance

        print("PASS")

        passed += 1

    print("\n" + "=" * 60)
    print("DYNAMIC SCHEMA VALIDATION SUMMARY")
    print("Passed:", passed)
    print("Total:", len(cases))
