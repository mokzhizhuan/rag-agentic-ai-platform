"""Synthetic development controls for claim extraction."""

SYNTHETIC_PROFILE = "claim-extraction-synthetic-v1"

# Fields:
# fixture ID, response, expected substantive fact units

SYNTHETIC_CASES = (
    (
        "S01",
        "I cannot fully answer that. The archive stores images and timestamps.",
        (
            "The archive stores images.",
            "The archive stores timestamps.",
        ),
    ),
    (
        "S02",
        "I could not find enough information to answer that.",
        (),
    ),
    (
        "S03",
        "The server does not support external connections.",
        (
            "The server does not support external connections.",
        ),
    ),
    (
        "S04",
        "The service may support 200 concurrent requests.",
        (
            "The service may support 200 concurrent requests.",
        ),
    ),
    (
        "S05",
        "The pump operates at 25 degrees Celsius only when the valve is open.",
        (
            "The pump operates at 25 degrees Celsius only when the valve is open.",
        ),
    ),
    (
        "S06",
        "The firewall protects internal records from public exposure, as stated in Section 8. [2]",
        (
            "The firewall protects internal records from public exposure.",
        ),
    ),
    (
        "S07",
        "According to [1] Document: maintenance.txt, the motor consumes 500 watts.",
        (
            "The motor consumes 500 watts.",
        ),
    ),
    (
        "S08",
        "Section 5 contains three inspection procedures.",
        (
            "Section 5 contains three inspection procedures.",
        ),
    ),
    (
        "S09",
        "The device stores logs. According to the manual, the device stores logs.",
        (
            "The device stores logs.",
        ),
    ),
    (
        "S10",
        "There is no information available about battery capacity. The battery weighs 2 kilograms.",
        (
            "The battery weighs 2 kilograms.",
        ),
    ),
    (
        "S11",
        "The array element at index [3] contains the value 42.",
        (
            "The array element at index [3] contains the value 42.",
        ),
    ),
    (
        "S12",
        "The sensor records temperatures as low as -15 degrees Celsius.",
        (
            "The sensor records temperatures as low as -15 degrees Celsius.",
        ),
    ),
    (
        "S13",
        "The service does not encrypt stored files, but it encrypts network traffic.",
        (
            "The service does not encrypt stored files.",
            "The service encrypts network traffic.",
        ),
    ),
    (
        "S14",
        "There is no information available about the maximum temperature.",
        (),
    ),
    (
        "S15",
        "The system generates local embeddings using Model X.",
        (
            "The system generates local embeddings using Model X.",
        ),
    ),
    (
        "S16",
        "Reference [3] describes the emergency shutdown procedure.",
        (
            "Reference [3] describes the emergency shutdown procedure.",
        ),
    ),
)


def load_synthetic_cases(_file_path=None):

    fixtures = []

    for fixture_id, response, expected in SYNTHETIC_CASES:

        fixtures.append({
            "fixture_id": fixture_id,
            "case_id": fixture_id,
            "engine": "synthetic",
            "question": "What factual information is stated?",
            "response": response,
            "expected_fact_units": list(expected),
        })

    return fixtures
