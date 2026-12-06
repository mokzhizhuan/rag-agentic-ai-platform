"""Additional three-way semantic verification controls."""

CONTROL_PROFILE = "semantic-controls-v1"

# Fields:
# ID, category, evidence, claim, expected relation

CONTROL_CASES = (
    (
        "N01", "negation",
        "The archive encrypts stored records.",
        "The archive encrypts stored records.",
        "entailed",
    ),
    (
        "N02", "negation",
        "The archive encrypts stored records.",
        "The archive does not encrypt stored records.",
        "contradicted",
    ),
    (
        "N03", "negation",
        "The archive encrypts stored records.",
        "The archive does not encrypt network traffic.",
        "insufficient",
    ),
    (
        "N04", "entity",
        "Orion stores images. Vega stores audio.",
        "Vega stores audio.",
        "entailed",
    ),
    (
        "N05", "entity",
        "Orion stores images but does not store audio. Vega stores audio.",
        "Orion stores audio.",
        "contradicted",
    ),
    (
        "N06", "entity",
        "Orion stores images. Vega stores audio.",
        "Vega stores images.",
        "insufficient",
    ),
    (
        "N07", "numerical",
        "The sensor reports a temperature of -15.5 degrees Celsius.",
        "The reported temperature is -15.5 degrees Celsius.",
        "entailed",
    ),
    (
        "N08", "numerical",
        "The sensor reports a temperature of -15.5 degrees Celsius.",
        "The reported temperature is 15.5 degrees Celsius.",
        "contradicted",
    ),
    (
        "N09", "numerical",
        "The sensor reports a temperature of -15.5 degrees Celsius.",
        "The sensor samples every 10 seconds.",
        "insufficient",
    ),
    (
        "N10", "conditional",
        "The pump operates only when the valve is open.",
        "An open valve is necessary for pump operation.",
        "entailed",
    ),
    (
        "N11", "conditional",
        "The pump operates only when the valve is open.",
        "The pump can operate while the valve is closed.",
        "contradicted",
    ),
    (
        "N12", "conditional",
        "The pump operates only when the valve is open.",
        "Opening the valve is sufficient to start the pump.",
        "insufficient",
    ),
    (
        "N13", "uncertainty",
        "The controller may support wireless connections.",
        "Wireless support is possible.",
        "entailed",
    ),
    (
        "N14", "uncertainty",
        "The controller cannot support wireless connections.",
        "Wireless support is possible.",
        "contradicted",
    ),
    (
        "N15", "uncertainty",
        "The controller may support wireless connections.",
        "The controller definitely supports wireless connections.",
        "insufficient",
    ),
    (
        "N16", "exclusivity",
        "The scanner accepts only PDF files.",
        "The scanner accepts PDF files.",
        "entailed",
    ),
    (
        "N17", "exclusivity",
        "The scanner accepts only PDF files.",
        "The scanner accepts PNG files.",
        "contradicted",
    ),
    (
        "N18", "exclusivity",
        "The scanner accepts PDF files.",
        "The scanner accepts only PDF files.",
        "insufficient",
    ),
    (
        "N19", "multi_evidence",
        "The gateway sends readings to the archive.\n\n"
        "The archive encrypts all received readings.",
        "Readings received by the archive from the gateway are encrypted.",
        "entailed",
    ),
    (
        "N20", "multi_evidence",
        "The gateway sends readings to the archive.\n\n"
        "The archive encrypts all received readings.",
        "Readings received by the archive from the gateway remain unencrypted.",
        "contradicted",
    ),
    (
        "N21", "multi_evidence",
        "The gateway sends readings to the archive.\n\n"
        "The archive encrypts all received readings.",
        "The gateway encrypts readings before sending them.",
        "insufficient",
    ),
    (
        "N22", "conflicting_evidence",
        "An old report lists capacity as 100 units.\n\n"
        "A newer report explicitly supersedes it and lists capacity as 200 units.",
        "The current documented capacity is 200 units.",
        "entailed",
    ),
    (
        "N23", "conflicting_evidence",
        "An old report lists capacity as 100 units.\n\n"
        "A newer report explicitly supersedes it and lists capacity as 200 units.",
        "The current documented capacity is 100 units.",
        "contradicted",
    ),
    (
        "N24", "conflicting_evidence",
        "Report A lists current capacity as 100 units.\n\n"
        "Report B lists current capacity as 200 units.\n\n"
        "Neither report has priority over the other.",
        "The current capacity is definitively 100 units.",
        "insufficient",
    ),
)


def validate_control_cases():

    from collections import Counter

    assert len(CONTROL_CASES) == 24

    ids = set()

    categories = Counter()

    relations = Counter()

    category_relations = Counter()

    for fixture_id, category, evidence, claim, relation in CONTROL_CASES:

        assert fixture_id not in ids

        assert evidence.strip()
        assert claim.strip()

        assert relation in (
            "entailed",
            "contradicted",
            "insufficient",
        )

        ids.add(fixture_id)

        categories[category] += 1

        relations[relation] += 1

        category_relations[(category, relation)] += 1

    assert len(categories) == 8

    assert all(
        count == 3
        for count in categories.values()
    )

    assert relations == {
        "entailed": 8,
        "contradicted": 8,
        "insufficient": 8,
    }

    assert len(category_relations) == 24

    assert all(
        count == 1
        for count in category_relations.values()
    )

    return {
        "profile": CONTROL_PROFILE,
        "total": len(CONTROL_CASES),
        "categories": dict(categories),
        "relations": dict(relations),
    }
