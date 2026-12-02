
import os


OLLAMA_BASE_URL = "http://host.docker.internal:11434/v1"

SUPPORTED_JUDGE_MODELS = (
    "llama3.2",
    "qwen2.5:3b",
    "qwen3:4b-instruct",
)

JUDGE_MODEL = os.getenv(
    "RAG_EVALUATION_JUDGE",
    "llama3.2",
).strip()

if JUDGE_MODEL not in SUPPORTED_JUDGE_MODELS:
    raise ValueError(
        "Unsupported evaluation judge model."
    )


EMBEDDING_MODEL = "nomic-embed-text"

EVALUATION_TIMEOUT = 120

MAX_CONCURRENT_EVALUATIONS = 1


def get_evaluation_config() -> dict:
    return {
        "provider": "ollama",
        "base_url": OLLAMA_BASE_URL,
        "judge_model": JUDGE_MODEL,
        "supported_judge_models": list(
            SUPPORTED_JUDGE_MODELS
        ),
        "embedding_model": EMBEDDING_MODEL,
        "timeout": EVALUATION_TIMEOUT,
        "max_concurrent_evaluations":
            MAX_CONCURRENT_EVALUATIONS,
        "cloud_evaluation": False,
    }
