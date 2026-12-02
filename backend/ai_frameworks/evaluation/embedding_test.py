
import os
import asyncio
import math

from .config import (
    OLLAMA_BASE_URL,
    EMBEDDING_MODEL,
    EVALUATION_TIMEOUT,
)


async def test_embeddings():

    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["RAG_LANGFUSE_ENABLED"] = "false"
    os.environ["RAG_LANGSMITH_ENABLED"] = "false"

    if (
        OLLAMA_BASE_URL.rstrip("/")
        != "http://host.docker.internal:11434/v1"
    ):
        raise RuntimeError(
            "Local Ollama endpoint required."
        )

    import numpy as np

    from openai import AsyncOpenAI

    from ragas.embeddings.base import (
        embedding_factory,
    )

    texts = [
        "What does Keycloak provide?",
        "Which authentication services does Keycloak provide?",
        "How do you bake a chocolate cake?",
    ]

    async with AsyncOpenAI(
        api_key="ollama",
        base_url=OLLAMA_BASE_URL,
        timeout=EVALUATION_TIMEOUT,
        max_retries=0,
    ) as client:

        embeddings = embedding_factory(
            "openai",
            model=EMBEDDING_MODEL,
            client=client,
        )

        print("Provider: Local Ollama")
        print("Model:", EMBEDDING_MODEL)
        print("Adapter:", type(embeddings).__name__)

        single_vector = await asyncio.wait_for(
            embeddings.aembed_text(texts[0]),
            timeout=EVALUATION_TIMEOUT,
        )

        batch_vectors = await asyncio.wait_for(
            embeddings.aembed_texts(texts),
            timeout=EVALUATION_TIMEOUT,
        )

        single = np.asarray(
            single_vector,
            dtype=float,
        )

        batch = np.asarray(
            batch_vectors,
            dtype=float,
        )

        print("Single shape:", single.shape)
        print("Batch shape:", batch.shape)

        assert single.shape == (768,)
        assert batch.shape == (3, 768)

        assert np.isfinite(single).all()
        assert np.isfinite(batch).all()

        norms = np.linalg.norm(
            batch,
            axis=1,
        )

        assert np.all(norms > 0)
        assert np.linalg.norm(single) > 0

        normalized = (
            batch / norms[:, None]
        )

        similarities = (
            normalized @ normalized.T
        )

        identical = float(
            similarities[0, 0]
        )

        related = float(
            similarities[0, 1]
        )

        unrelated = float(
            similarities[0, 2]
        )

        single_batch_similarity = float(
            np.dot(single, batch[0])
            / (
                np.linalg.norm(single)
                * norms[0]
            )
        )

        print("Vector norms:", norms.tolist())

        print(
            "Identical similarity:",
            identical,
        )

        print(
            "Related similarity:",
            related,
        )

        print(
            "Unrelated similarity:",
            unrelated,
        )

        print(
            "Single vs batch similarity:",
            single_batch_similarity,
        )

        assert math.isclose(
            identical,
            1.0,
            abs_tol=1e-6,
        )

        assert math.isclose(
            single_batch_similarity,
            1.0,
            abs_tol=1e-4,
        )

        assert related > unrelated

        print("\nEMBEDDING COMPATIBILITY: PASS")


def run_embedding_test():

    asyncio.run(
        test_embeddings()
    )
