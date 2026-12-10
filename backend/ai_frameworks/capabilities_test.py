import json
import unittest
from dataclasses import FrozenInstanceError

from ai_frameworks.capabilities import (
    CapabilityError,
    ENGINES,
    REGISTRY,
    catalog,
    require_capability,
    supports,
)


class CapabilityTests(unittest.TestCase):

    def test_five_frameworks_retained(self):
        self.assertEqual(
            ENGINES,
            ("custom", "langchain", "langgraph",
             "llamaindex", "langflow"),
        )

    def test_local_standard_rag(self):
        for engine in ENGINES:
            with self.subTest(engine=engine):
                self.assertTrue(
                    supports("standard_rag", engine, "ollama")
                )

    def test_direct_generation_dispatch(self):
        for engine in ("custom", "langchain", "llamaindex"):
            self.assertTrue(
                supports("direct_generation", engine, "ollama")
            )

    def test_graph_requires_separate_pipeline(self):
        self.assertFalse(
            supports("direct_generation", "langgraph", "ollama")
        )

    def test_langflow_requires_separate_pipeline(self):
        self.assertFalse(
            supports("direct_generation", "langflow", "ollama")
        )

    def test_openai_direct_generation(self):
        for engine in ("custom", "langchain"):
            self.assertTrue(
                supports("direct_generation", engine, "openai")
            )

    def test_llamaindex_openai_rejected(self):
        self.assertFalse(
            supports("direct_generation", "llamaindex", "openai")
        )

    def test_langflow_conditional(self):
        row = require_capability(
            "standard_rag", "langflow", "ollama"
        )
        self.assertTrue(row.conditional)
        self.assertFalse(row.streaming)

    def test_grounded_retrieval(self):
        for operation in ("advanced_rag", "deep_rag"):
            for engine in ENGINES:
                with self.subTest(operation=operation, engine=engine):
                    self.assertEqual(
                        supports(operation, engine, "ollama"),
                        engine in ("custom", "langchain", "llamaindex"),
                    )

    def test_advanced_agent_is_local_graph_only(self):
        for engine in ENGINES:
            for provider in ("ollama", "openai"):
                self.assertEqual(
                    supports("advanced_agent", engine, provider),
                    engine == "langgraph" and provider == "ollama",
                )

    def test_all_quality_engines(self):
        for engine in ENGINES:
            self.assertTrue(
                supports("quality_evaluation", engine, "ollama")
            )

    def test_all_benchmark_engines(self):
        for engine in ENGINES:
            self.assertTrue(
                supports("benchmark", engine, "ollama")
            )

    def test_benchmark_and_quality_paid_provider_rejected(self):
        for operation in ("benchmark", "quality_evaluation"):
            for engine in ENGINES:
                self.assertFalse(
                    supports(operation, engine, "openai")
                )

    def test_enterprise_synthesis_native_frameworks(self):

        supported = {
            "custom", "langchain", "llamaindex", "langgraph"
        }

        for engine in ENGINES:

            with self.subTest(engine=engine):

                self.assertEqual(
                    supports("enterprise_synthesis", engine, "ollama"),
                    engine in supported,
                )

                self.assertFalse(
                    supports("enterprise_synthesis", engine, "openai")
                )


    def test_enterprise_paid_provider_rejected(self):
        self.assertFalse(
            supports("enterprise_synthesis", "custom", "openai")
        )

    def test_unknown_operation_rejected(self):
        with self.assertRaises(CapabilityError):
            require_capability("unknown", "custom", "ollama")

    def test_unknown_engine_rejected(self):
        with self.assertRaises(CapabilityError):
            require_capability("standard_rag", "unknown", "ollama")

    def test_unknown_provider_rejected(self):
        with self.assertRaises(CapabilityError):
            require_capability("standard_rag", "custom", "unknown")

    def test_invalid_types_rejected(self):
        for invalid in (None, True, 1, [], {}):
            with self.assertRaises(CapabilityError):
                require_capability(invalid, "custom", "ollama")
            with self.assertRaises(CapabilityError):
                require_capability("standard_rag", invalid, "ollama")
            with self.assertRaises(CapabilityError):
                require_capability("standard_rag", "custom", invalid)

    def test_noncanonical_values_rejected(self):
        for invalid in ("Custom", " custom", "custom "):
            self.assertFalse(
                supports("standard_rag", invalid, "ollama")
            )

    def test_registry_is_immutable(self):
        with self.assertRaises(TypeError):
            REGISTRY[("unknown", "custom", "ollama")] = None

    def test_capability_is_immutable(self):
        row = require_capability(
            "standard_rag", "custom", "ollama"
        )
        with self.assertRaises(FrozenInstanceError):
            row.provider = "openai"

    def test_catalog_is_json_serializable(self):
        data = json.loads(json.dumps(catalog()))
        self.assertEqual(data["schema"], "ai-capabilities-v1")
        self.assertFalse(data["runtime_verified"])
        self.assertEqual(len(data["frameworks"]), 5)

    def test_catalog_has_unique_combinations(self):
        rows = catalog()["capabilities"]
        keys = {
            (row["operation"], row["engine"], row["provider"])
            for row in rows
        }
        self.assertEqual(len(rows), len(keys))

    def test_catalog_returns_independent_data(self):
        first = catalog()
        first["frameworks"].clear()
        first["capabilities"][0]["engine"] = "modified"

        second = catalog()
        self.assertEqual(len(second["frameworks"]), 5)
        self.assertNotEqual(
            second["capabilities"][0]["engine"], "modified"
        )
