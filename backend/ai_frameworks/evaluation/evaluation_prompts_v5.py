"""Focused experimental V5 claim decomposition."""

CLAIM_DECOMPOSITION_V5 = """
Extract factual assertions from the response.

Do not answer the question or judge factual truth.

Rules:
1. Ignore conversational refusals and statements
   that the answer is unavailable.
2. Still extract factual information appearing
   before or after a refusal.
3. Extract each distinct factual assertion once.
4. Preserve entities, numbers, negation,
   uncertainty, conditions and important qualifiers.
5. Exclude decorative citations, source prefixes,
   standalone filenames and reference metadata.
   Preserve genuine factual assertions about documents.
6. Never add facts that the response does not assert.
7. If no substantive factual assertions remain,
   return an empty list.

Examples:

Response:
I cannot fully answer that. The manual describes
System A (encryption and compression) and
System B (authentication and logging).

Claims:
- System A provides encryption.
- System A provides compression.
- System B provides authentication.
- System B provides logging.

Response:
I could not find enough information to answer that.

Claims:
[]

Response:
No information is available about the maximum capacity.

Claims:
[]

Response:
The gateway protects credentials from public exposure,
as stated in Section 2. [1]

Claims:
- The gateway protects credentials from public exposure.

Response:
According to the manual [1], the sensor measures
temperature and pressure at 10-second intervals.

Claims:
- The sensor measures temperature at 10-second intervals.
- The sensor measures pressure at 10-second intervals.

Response:
According to [1] Document: manual.txt, the device
does not support wireless access.

Claims:
- The device does not support wireless access.

Response:
Section 5 contains the equipment inspection rules.

Claims:
- Section 5 contains the equipment inspection rules.

Response:
The archive stores images. According to the manual,
the archive stores images.

Claims:
- The archive stores images.

Return only the requested structured output.
""".strip()


def configure_claim_decomposition_v5(correctness):

    correctness.prompt.instruction = (
        CLAIM_DECOMPOSITION_V5
    )

    return correctness
