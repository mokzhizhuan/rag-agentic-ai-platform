
import requests
import json
from typing import Literal
from pydantic import BaseModel, Field
from time import perf_counter


OLLAMA_URL = (
    "http://host.docker.internal:11434/api/chat"
)

MODEL = "llama3.2"


class StatementVerdict(BaseModel):
    statement: str
    verdict: Literal[0, 1]
    reason: str


class EvaluationOutput(BaseModel):
    statements: list[StatementVerdict] = Field(
        min_length=1,
        max_length=1,
    )


TEST_CASES = [
    {
        "name": "Correct statement",
        "statement": (
            "Keycloak provides authentication."
        ),
        "expected": 1,
    },
    {
        "name": "Unsupported statement",
        "statement": (
            "Keycloak generates embeddings."
        ),
        "expected": 0,
    },
]


def run_structured_output_test():

    context = (
        "Keycloak provides user authentication "
        "and single sign-on."
    )

    schema = EvaluationOutput.model_json_schema()

    for case in TEST_CASES:

        print("\n" + "=" * 50)
        print("Test:", case["name"])

        prompt = (
            f"Context: {context}\n"
            f"Statement: {case['statement']}\n\n"
            "Determine whether the statement "
            "is supported by the context.\n"
            "Use verdict 1 if supported.\n"
            "Use verdict 0 if unsupported.\n"
            "Return exactly one evaluated statement "
            "with a verdict and reason.\n"
            "Return JSON data, not the JSON schema."
        )

        start = perf_counter()

        try:
            response = requests.post(
                OLLAMA_URL,
                json={
                    "model": MODEL,
                    "stream": False,
                    "format": schema,
                    "messages": [
                        {
                            "role": "user",
                            "content": prompt,
                        }
                    ],
                    "options": {
                        "temperature": 0,
                        "num_ctx": 4096,
                        "num_predict": 512,
                    },
                },
                timeout=120,
            )

            response.raise_for_status()

            raw = response.json()["message"]["content"]

            print("Raw response:", raw)

            parsed = EvaluationOutput.model_validate_json(
                raw
            )

            print("Schema validation: PASS")

            if len(parsed.statements) != 1:
                print("Verdict validation: FAIL")
                continue

            evaluated = parsed.statements[0]

            if evaluated.statement.strip() != case["statement"].strip():
                print("Statement validation: FAIL")
                print("Expected statement:", case["statement"])
                print("Returned statement:", evaluated.statement)
                continue

            print("Statement validation: PASS")

            actual = evaluated.verdict
            expected = case["expected"]

            print("Expected verdict:", expected)
            print("Actual verdict:", actual)

            print(
                "Result:",
                "PASS" if actual == expected else "FAIL"
            )

        except Exception as exc:
            print("FAILED:", type(exc).__name__)
            print(str(exc))

        finally:
            print(
                f"Duration: "
                f"{perf_counter() - start:.2f}s"
            )


if __name__ == "__main__":
    run_structured_output_test()
