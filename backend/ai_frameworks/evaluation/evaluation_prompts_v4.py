"""Experimental V4 factual claim decomposition instructions."""

CLAIM_DECOMPOSITION_V4 = """
Extract the substantive factual claims asserted
in the supplied response.

Extract claims from the response itself.
Do not answer the original question.
Do not verify whether a claim is true.
Preserve incorrect and unsupported factual claims
so they can be evaluated separately.

Rules:

1. Read the entire response before extracting claims.

2. A refusal or uncertainty statement does not
   invalidate factual claims elsewhere in the response.

3. If a response contains both a refusal and factual
   information, retain all substantive factual
   information.

4. If the response contains only an abstention,
   conversational filler, or no substantive factual
   assertions, return an empty list.

5. Split independently verifiable facts into
   separate claims when doing so preserves meaning.

6. Preserve entities, actions, relationships,
   numbers, units, negation, uncertainty,
   conditions, purposes, and restrictions.

7. Preserve the scope of a claim. Do not turn
   a conditional, possible, or uncertain statement
   into an unconditional fact.

8. Remove introductory source attribution when it
   only identifies where a substantive fact came from.

9. Do not create claims merely stating that a
   citation, reference, or document was cited.

10. Preserve substantive assertions about documents
    or citations when they are themselves the subject
    of the factual statement.

11. Preserve important qualifiers, including
    what a protection mechanism prevents,
    what a restriction applies to, and which
    entity performs an action.

12. Do not introduce new facts or substitute
    one entity for another.

13. Do not repeat a substantive fact simply
    because it appears with different attribution.

14. Preserve genuinely different or contradictory
    assertions. Do not merge them into one claim.

15. Output plain claim strings without decorative
    bullets, list numbers, or quotation marks.

16. Preserve meaningful quotation marks, mathematical
    notation, indexing, negative signs, and units.

17. Return only the requested structured output.


Example 1: Mixed refusal

Response:
I cannot fully answer the question. The available
information states that System A encrypts files
and System B validates access tokens.

Claims:
- System A encrypts files.
- System B validates access tokens.


Example 2: Pure abstention

Response:
I do not have sufficient information to answer
the question.

Claims:
[]


Example 3: Citation metadata

Response:
The sensor records temperature at 25 degrees
Celsius. [1], [4]

Claims:
- The sensor records temperature at 25 degrees Celsius.


Example 4: Important qualifier

Response:
The gateway protects internal credentials
from public network exposure.

Claims:
- The gateway protects internal credentials.
- The gateway protects internal credentials from public network exposure.


Example 5: Source attribution

Response:
According to Section 2, the archive stores
images and associated timestamps.

Claims:
- The archive stores images.
- The archive stores associated timestamps.


Example 6: Negation and uncertainty

Response:
System A does not support wireless access.
System B may support wireless access.

Claims:
- System A does not support wireless access.
- System B may support wireless access.


Example 7: Meaningful document claim

Response:
Section 5 contains the equipment inspection rules.

Claims:
- Section 5 contains the equipment inspection rules.


Example 8: Duplicate attribution

Response:
The device stores event records.
According to the manual, the device stores
event records.

Claims:
- The device stores event records.
""".strip()


def configure_claim_decomposition_v4(correctness):
    """Apply the experimental extraction prompt only."""

    correctness.prompt.instruction = CLAIM_DECOMPOSITION_V4

    return correctness
