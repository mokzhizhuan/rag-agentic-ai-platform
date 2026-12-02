
STATEMENT_GENERATOR_INSTRUCTION = """
Extract factual statements from the ANSWER only.

Rules:
1. Split compound factual claims into separate statements.
2. Preserve the original meaning.
3. Do not add new facts.
4. Do not use the question as factual evidence.
5. Resolve pronouns only when their meaning is clear.
6. Do not turn uncertainty into factual claims.
7. If the answer contains only a refusal or an expression
   of insufficient information, return an empty list.
8. Return only the requested structured output.
"""


CLAIM_DECOMPOSITION_INSTRUCTION = """
Extract independently verifiable factual claims
from the supplied response.

Rules:
1. Preserve every meaningful factual claim.
2. Split compound claims when appropriate.
3. Do not introduce information absent from the response.
4. Preserve negation and uncertainty.
5. Do not convert a refusal into a factual assertion.
6. If there are no factual claims, return an empty list.
7. Return only the requested structured output.
"""


NLI_INSTRUCTION = """
Evaluate each supplied statement using ONLY the context.

Return verdict 1 when the context supports the statement.
Return verdict 0 when the statement is unsupported,
contradicted, or cannot be inferred from the context.

Rules:
1. Evaluate every supplied statement exactly once.
2. Preserve each original statement word for word.
3. Preserve the original order.
4. Do not add, remove, or replace statements.
5. Accept equivalent wording and valid semantic inference.
6. More specific evidence may support a broader claim.
7. Related concepts alone do not establish support.
8. Do not use external knowledge.
9. Do not invent evidence.
10. Ensure the explanation agrees with the verdict.
11. Return only the requested structured output.

Before returning each verdict, check whether the
context actually contains sufficient evidence.
"""


def configure_evaluation_prompts(
    faithfulness,
    correctness,
):
    faithfulness.statement_generator_prompt.instruction = (
        STATEMENT_GENERATOR_INSTRUCTION
    )

    faithfulness.nli_statement_prompt.instruction = (
        NLI_INSTRUCTION
    )

    correctness.prompt.instruction = (
        CLAIM_DECOMPOSITION_INSTRUCTION
    )

    correctness.nli_prompt.instruction = (
        NLI_INSTRUCTION
    )

    return faithfulness, correctness
