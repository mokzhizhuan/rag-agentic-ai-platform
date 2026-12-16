
from .guarded_metrics import (
    GuardedFaithfulness,
    EvaluationValidationError,
)


class UnifiedFaithfulness(GuardedFaithfulness):

    def __init__(
        self,
        llm,
        claim_decomposer,
        **kwargs,
    ):
        super().__init__(llm=llm, **kwargs)

        self.claim_decomposer = claim_decomposer

    async def _create_statements(
        self,
        question,
        response,
    ):
        claims = await (
            self.claim_decomposer._decompose_claims(
                response
            )
        )

        if not isinstance(claims, list):
            raise EvaluationValidationError(
                "Invalid claim list"
            )

        unique_claims = []
        seen = set()

        for claim in claims:

            if not isinstance(claim, str):
                raise EvaluationValidationError(
                    "Invalid claim type"
                )

            normalized = claim.strip()

            if not normalized:
                raise EvaluationValidationError(
                    "Empty claim detected"
                )

            if normalized not in seen:
                unique_claims.append(normalized)
                seen.add(normalized)

        print(
            "[Unified Faithfulness] Extracted claims:",
            unique_claims,
            flush=True,
        )

        return unique_claims
