
from .evaluation_prompts import (
    configure_evaluation_prompts,
)


CLAIM_DECOMPOSITION_V3 = """
Extract independently verifiable factual claims
from the supplied response.

Rules:

1. Preserve every substantive factual claim,
   including incorrect or unsupported claims.

2. Split lists of capabilities, properties,
   and functions into individual claims.

3. Each claim should express one independently
   verifiable fact.

4. Preserve numbers, units, names, negation,
   uncertainty, conditions and restrictions.

5. Do not introduce information absent from
   the response.

6. Do not turn introductory attribution such
   as "According to the document" into a
   separate claim that the document exists.

7. Preserve explicit factual assertions about
   document sections, locations and sources.

8. Do not duplicate a general introductory
   summary when its full meaning is already
   represented by the specific extracted claims.

9. Preserve comparisons that introduce
   additional factual information.

10. Do not convert a refusal into a factual
    assertion.

11. If there are no factual claims,
    return an empty list.

12. Return only the requested structured output.


Example 1:

Response:
According to the document, System A provides
authentication and authorization.

Claims:
- System A provides authentication.
- System A provides authorization.


Example 2:

Response:
System A provides authentication.
System B provides authorization.
System B is faster than System A.

Claims:
- System A provides authentication.
- System B provides authorization.
- System B is faster than System A.


Example 3:

Response:
Section 4 describes database security.

Claims:
- Section 4 describes database security.
""".strip()


NLI_V3 = """
Evaluate each supplied statement using ONLY
the supplied context.

Return verdict 1 if the context supports
the statement.

Return verdict 0 if the statement is
unsupported, contradicted, or cannot
reasonably be inferred from the context.

Rules:

1. Evaluate every statement exactly once.

2. Copy each original statement exactly,
   including punctuation.

3. Preserve the original statement order.

4. Do not add, remove, rewrite, summarize,
   or replace statements.

5. Accept equivalent wording and valid
   semantic inference.

6. Evidence may be combined across multiple
   sentences or passages.

7. A comparison can be supported by facts
   describing the respective subjects.

8. Do not require the exact comparison
   wording to appear in the context.

9. Different described capabilities may
   support a general statement that the
   subjects have different capabilities.

10. Do not infer exclusivity, superiority,
    performance, or additional capabilities
    without supporting evidence.

11. Preserve negation, numerical values,
    conditions and restrictions.

12. Do not use external knowledge.

13. Do not invent evidence.

14. Ensure the explanation agrees with
    the verdict.

15. Return only the requested structured
    output.


Example 1:

Context:
System A provides authentication.
System B provides data storage.

Statement:
System A and System B have different functions.

Verdict:
1

Reason:
The context describes different functions
for the two systems.


Example 2:

Context:
System A provides authentication.
System B provides data storage.

Statement:
System A is faster than System B.

Verdict:
0

Reason:
The context does not provide comparative
performance information.
""".strip()

CLAIM_DECOMPOSITION_V3_1 = (
    CLAIM_DECOMPOSITION_V3
    + """

Output formatting requirements:

Each extracted claim must be a plain string.

Do not include Markdown bullet markers,
numbering, or decorative quotation marks.

Preserve quotation marks when they are
part of the actual factual meaning.

Do not remove negative signs, numerical
values, units, or meaningful punctuation.
"""
)


NLI_V3_1 = (
    NLI_V3
    + """

STRICT STATEMENT COPYING REQUIREMENTS:

The statement field must contain exactly
the original supplied statement.

Do not wrap the statement value in
additional quotation marks.

Do not add Markdown bullets or numbering.

Do not remove or modify punctuation.

Do not paraphrase the statement.

JSON quotation marks delimit strings.
They must not be added as extra characters
inside the statement value.

Before returning the structured output,
compare every statement value with its
original supplied statement.
"""
)


def configure_evaluation_prompts_v3(
    faithfulness,
    correctness,
):

    faithfulness, correctness = (
        configure_evaluation_prompts(
            faithfulness,
            correctness,
        )
    )

    correctness.prompt.instruction = (
        CLAIM_DECOMPOSITION_V3
    )

    correctness.nli_prompt.instruction = (
        NLI_V3
    )

    faithfulness.nli_statement_prompt.instruction = (
        NLI_V3
    )

    return faithfulness, correctness


def configure_evaluation_prompts_v3_1(
    faithfulness,
    correctness,
):

    faithfulness, correctness = (
        configure_evaluation_prompts_v3(
            faithfulness,
            correctness,
        )
    )

    correctness.prompt.instruction = (
        CLAIM_DECOMPOSITION_V3_1
    )

    correctness.nli_prompt.instruction = (
        NLI_V3_1
    )

    faithfulness.nli_statement_prompt.instruction = (
        NLI_V3_1
    )

    return faithfulness, correctness
