
from ragas.metrics.collections import (
    Faithfulness,
    FactualCorrectness,
)


class EvaluationValidationError(ValueError):
    pass


def validate_verdicts(expected_statements, result):

    expected = list(expected_statements)
    actual = list(result.statements)

    if len(actual) != len(expected):
        raise EvaluationValidationError(
            f"Statement count mismatch: "
            f"expected {len(expected)}, "
            f"received {len(actual)}"
        )

    for index, (statement, verdict) in enumerate(
        zip(expected, actual)
    ):

        if verdict.statement.strip() != statement.strip():
            raise EvaluationValidationError(
                f"Statement substitution at index {index}"
            )

        if verdict.verdict not in (0, 1):
            raise EvaluationValidationError(
                f"Invalid verdict at index {index}"
            )

    return result


class GuardedFaithfulness(Faithfulness):

    async def _create_statements(
        self,
        question,
        response,
    ):
        statements = await super()._create_statements(
            question,
            response,
        )

        print(
            "[Faithfulness] Extracted statements:",
            statements,
            flush=True,
        )

        return statements

    async def _create_verdicts(
        self,
        statements,
        context,
    ):
        result = await super()._create_verdicts(
            statements,
            context,
        )

        print(
            "[Faithfulness] Returned verdicts:",
            result.model_dump(),
            flush=True,
        )

        return validate_verdicts(statements, result)


class GuardedFactualCorrectness(FactualCorrectness):

    async def _decompose_claims(self, text):

        claims = await super()._decompose_claims(text)

        print(
            "[Correctness] Evaluated text:",
            text,
            flush=True,
        )

        print(
            "[Correctness] Extracted claims:",
            claims,
            flush=True,
        )

        return claims

    async def _verify_claims(
        self,
        claims,
        reference,
    ):
        result = await super()._verify_claims(
            claims,
            reference,
        )

        print(
            "[Correctness] Returned verdicts:",
            result.model_dump(),
            flush=True,
        )

        return validate_verdicts(claims, result)
