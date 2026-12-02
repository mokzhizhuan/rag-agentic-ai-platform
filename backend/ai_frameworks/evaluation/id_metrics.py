
from ragas.metrics.collections.faithfulness.util import (
    NLIStatementOutput as FAITHFULNESS_OUTPUT,
)

from ragas.metrics.collections.factual_correctness.util import (
    NLIStatementOutput as CORRECTNESS_OUTPUT,
)

from .guarded_metrics import (
    GuardedFactualCorrectness,
    validate_verdicts,
)

from .unified_metrics import (
    UnifiedFaithfulness,
)

from .id_verification import (
    verify_claims_by_id,
)


class IdentityFaithfulness(
    UnifiedFaithfulness
):

    enforce_count = False

    async def _create_verdicts(
        self,
        statements,
        context,
    ):

        validated = await verify_claims_by_id(
            llm=self.llm,
            claims=statements,
            evidence=context,
            enforce_count=self.enforce_count,
        )

        result = FAITHFULNESS_OUTPUT(
            statements=validated
        )

        return validate_verdicts(
            statements,
            result,
        )


class IdentityFactualCorrectness(
    GuardedFactualCorrectness
):

    enforce_count = False

    async def _verify_claims(
        self,
        claims,
        reference,
    ):

        validated = await verify_claims_by_id(
            llm=self.llm,
            claims=claims,
            evidence=reference,
            enforce_count=self.enforce_count,
        )

        result = CORRECTNESS_OUTPUT(
            statements=validated
        )

        return validate_verdicts(
            claims,
            result,
        )


class IdentityFaithfulnessV2(
    IdentityFaithfulness
):

    enforce_count = True


class IdentityFactualCorrectnessV2(
    IdentityFactualCorrectness
):

    enforce_count = True
