"""Versioned reviewed references for controlled recall evaluation."""

import json
import hashlib

from pathlib import Path

from .judge_calibration_dataset import (
    BASELINE_CAPTURE_SHA256,
)

from .reference_extraction_calibration import (
    load_reference_fixtures,
)

from .reference_claim_recall import (
    validate_reference_claims,
)


MANIFEST_PROFILE = "reviewed-reference-claims-v1"

CLAIM_ORIGIN = "manual-reviewed-v1"


REFERENCE_HASHES = {
    "R01-framework-comparison":
        "7cc579bb60738ff328dc2da8a80a17588a353378bd0dabf5b728beb5baf8d982",

    "R02-keycloak":
        "b00dfc98761ca79a8521af58819266e2ad6c686b978b1b7bff049146fc6c11ce",

    "R03-django-jwt":
        "286f92511beac2caea3900ea9bb158e62693790607a4c4d03a253324e47cc10e",

    "R04-database":
        "6104c0b0c9898239ea780700fdf642137a179ca85b659596bdbfdd9feec7c9f0",

    "R05-embeddings":
        "8574333a68b81c906602083fa364405e920cff78f3cd46e66ac05eb257fe2085",

    "R06-secret-management":
        "a8055de91b5e37e9a542e3d099532b38a6425019dd639e7c33c514efca5564d1",

    "R07-langchain":
        "608047895b66c300e5f2018399663909477bfa4c17b4ec944d6ae5dee6912c7f",

    "R08-langgraph":
        "9d9ac526759c6cb1ed8cb65342ab70c882a8f73da222612450a11e20baee1170",

    "R09-unanswerable":
        "efbc5d7058b2ca56e24f3005bb46670a21b24d6d433347f1b8bc97a195290efa",

    "R10-textnode":
        "0b89ff5b3c0e7e089b9087eea3519f51e24ee03146b6f755512b6f07e7091650",
}


def canonical_json(value):

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )


def fingerprint(value):

    return hashlib.sha256(
        canonical_json(value).encode("utf-8")
    ).hexdigest()


def build_reviewed_manifest(capture_path):

    fixtures = load_reference_fixtures(
        capture_path
    )

    cases = []

    for fixture in fixtures:

        case_id = fixture["case_id"]

        reference = fixture["reference"]

        reference_hash = hashlib.sha256(
            reference.encode("utf-8")
        ).hexdigest()

        if reference_hash != REFERENCE_HASHES.get(case_id):

            raise ValueError(
                "Reference identity mismatch: " + case_id
            )

        answerable = fixture["answerable"]

        if type(answerable) is not bool:

            raise ValueError("Invalid answerability flag.")

        if answerable:

            claims = validate_reference_claims(
                fixture["expected_claims"]
            )

        else:

            if fixture["expected_claims"]:

                raise ValueError(
                    "Unanswerable reference contains claims."
                )

            claims = ()

        entry = {
            "case_id": case_id,
            "reference": reference,
            "reference_sha256": reference_hash,
            "answerable": answerable,
            "claim_origin": CLAIM_ORIGIN,
            "reference_claim_count": len(claims),
            "reference_claims": [
                {
                    "claim_id": f"C{index:03d}",
                    "statement": claim,
                }
                for index, claim in enumerate(
                    claims, start=1
                )
            ],
        }

        entry["claim_set_sha256"] = fingerprint(
            entry["reference_claims"]
        )

        cases.append(entry)

    if len(cases) != 10:

        raise ValueError("Invalid reference case count.")

    if {row["case_id"] for row in cases} != set(
        REFERENCE_HASHES
    ):

        raise ValueError("Unexpected reference identities.")

    if sum(row["answerable"] for row in cases) != 9:

        raise ValueError("Invalid answerable case count.")

    total_claims = sum(
        row["reference_claim_count"]
        for row in cases
    )

    if total_claims != 21:

        raise ValueError("Invalid reference claim total.")

    payload = {
        "profile": MANIFEST_PROFILE,
        "capture_sha256": BASELINE_CAPTURE_SHA256,
        "case_count": len(cases),
        "answerable_count": 9,
        "reference_claim_count": total_claims,
        "cases": cases,
    }

    return {
        **payload,
        "manifest_sha256": fingerprint(payload),
    }


def write_approved_manifest(
    capture_path,
    output_path,
    *,
    approved=False,
):

    if approved is not True:

        raise ValueError(
            "Explicit reference approval required."
        )

    manifest = build_reviewed_manifest(
        capture_path
    )

    document = {
        "approval_status": "approved",
        "manifest": manifest,
    }

    path = Path(output_path)

    with path.open(
        "x",
        encoding="utf-8",
        newline="\n",
    ) as handle:

        handle.write(
            json.dumps(
                document,
                indent=2,
                ensure_ascii=True,
                allow_nan=False,
            ) + "\n"
        )

    return manifest


def load_approved_manifest(
    capture_path,
    manifest_path,
):

    path = Path(manifest_path)

    if path.stat().st_size > 1_000_000:

        raise ValueError("Reference manifest too large.")

    document = json.loads(
        path.read_text(encoding="utf-8")
    )

    expected = {
        "approval_status": "approved",
        "manifest": build_reviewed_manifest(
            capture_path
        ),
    }

    if canonical_json(document) != canonical_json(expected):

        raise ValueError(
            "Approved reference manifest mismatch."
        )

    return document["manifest"]


def resolve_reviewed_claims(
    manifest,
    *,
    case_id,
    reference,
    answerable,
):

    matches = [
        row for row in manifest["cases"]
        if row["case_id"] == case_id
    ]

    if len(matches) != 1:

        raise ValueError("Unknown reference case.")

    row = matches[0]

    if row["reference"] != reference:

        raise ValueError("Reference text mismatch.")

    if row["answerable"] is not answerable:

        raise ValueError("Answerability mismatch.")

    return tuple(
        claim["statement"]
        for claim in row["reference_claims"]
    )
