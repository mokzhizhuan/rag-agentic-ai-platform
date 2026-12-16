"""Unified execution tests without real inference or production database access."""

import unittest
from unittest.mock import patch
from dataclasses import FrozenInstanceError

from ai_frameworks.capabilities import ENGINES
from ai_frameworks.unified.contracts import (
    ExecutionRequest,
    ExecutionResult,
    EvidenceReference,
)
from ai_frameworks.unified.adapters import ADAPTERS, get_adapter
from ai_frameworks.unified import service


def request(engine="custom", **kwargs):

    data = dict(
        owner_sub="owner-a",
        question="What is the project name?",
        engine=engine,
        document_ids=(1, 2),
    )

    data.update(kwargs)

    return ExecutionRequest(**data)


def config(engine="custom"):

    return {
        "generation_model": "llama3.2",
        "embedding_model": "nomic-embed-text",
        "langflow": (
            {"model_label": "llama3.2:latest"}
            if engine == "langflow" else None
        ),
    }


def capture(engine="custom", **kwargs):

    data = dict(
        engine=engine,
        provider="ollama",
        model=(
            "llama3.2:latest"
            if engine == "langflow" else "llama3.2"
        ),
        answer="Project Bluebird [1]",
        sources=[
            {"document_id": 1, "chunk_index": 0}
        ],
        retrieved_contexts=["Project Bluebird"],
        grounding_status="literal_match",
        generation_performed=True,
    )

    data.update(kwargs)

    return data


class RequestTests(unittest.TestCase):

    def test_all_five_frameworks(self):

        for engine in ENGINES:
            self.assertEqual(request(engine).engine, engine)

    def test_unknown_engine(self):

        with self.assertRaises(ValueError):
            request("unknown")

    def test_paid_provider_rejected(self):

        with self.assertRaises(ValueError):
            request(provider="openai")

    def test_unsupported_operation(self):

        with self.assertRaises(ValueError):
            request(operation="advanced_agent")

    def test_empty_scope_rejected(self):

        with self.assertRaises(ValueError):
            request(document_ids=())

    def test_duplicate_documents_rejected(self):

        with self.assertRaises(ValueError):
            request(document_ids=(1, 1))

    def test_boolean_document_rejected(self):

        with self.assertRaises(ValueError):
            request(document_ids=(True,))

    def test_negative_document_rejected(self):

        with self.assertRaises(ValueError):
            request(document_ids=(-1,))

    def test_oversized_scope_rejected(self):

        with self.assertRaises(ValueError):
            request(document_ids=tuple(range(1, 22)))

    def test_scope_is_canonical(self):

        self.assertEqual(
            request(document_ids=(2, 1)).document_ids,
            (1, 2),
        )

    def test_question_limit(self):

        with self.assertRaises(ValueError):
            request(question="x" * 1001)

    def test_request_immutable(self):

        r = request()

        with self.assertRaises(FrozenInstanceError):
            r.engine = "langchain"

    def test_sensitive_fields_not_in_repr(self):

        r = request()

        self.assertNotIn(r.question, repr(r))
        self.assertNotIn(r.owner_sub, repr(r))


class AdapterTests(unittest.TestCase):

    def test_exact_framework_inventory(self):

        self.assertEqual(tuple(ADAPTERS), ENGINES)

    def test_registry_immutable(self):

        with self.assertRaises(TypeError):
            ADAPTERS["new"] = None

    def test_unknown_adapter(self):

        with self.assertRaises(ValueError):
            get_adapter("unknown")

    def test_adapter_identity_mismatch(self):

        with self.assertRaises(ValueError):
            get_adapter("custom").execute(request("langchain"))

    @patch(
        "ai_frameworks.unified.adapters.run_scoped_capture"
    )
    def test_all_adapters_dispatch_exact_request(self, runner):

        for engine in ENGINES:

            r = request(engine)
            get_adapter(engine).execute(r)
            runner.assert_called_with(r)

        self.assertEqual(runner.call_count, 5)


class ServiceTests(unittest.TestCase):

    def setUp(self):

        self.cfg = patch.object(
            service, "local_configuration",
            side_effect=lambda r: config(r.engine)
        ).start()

        self.scope = patch.object(
            service, "authorize_scope"
        ).start()

        self.evidence = patch.object(
            service, "authorize_evidence"
        ).start()

        self.runner = patch(
            "ai_frameworks.unified.adapters.run_scoped_capture",
            side_effect=lambda r: capture(r.engine),
        ).start()

        self.addCleanup(patch.stopall)

    def test_completed_all_frameworks(self):

        for engine in ENGINES:

            result = service.execute(request(engine))

            self.assertEqual(result.status, "completed")
            self.assertEqual(result.engine, engine)
            self.assertEqual(result.provider, "ollama")
            self.assertTrue(result.generation_performed)

    def test_result_excludes_raw_context(self):

        result = service.execute(request()).as_dict()

        self.assertNotIn("retrieved_contexts", result)
        self.assertNotIn("owner_sub", result)
        self.assertNotIn("question", result)

    def test_scope_checked_before_and_after(self):

        service.execute(request())

        self.assertEqual(self.scope.call_count, 2)

    def test_invalid_scope_never_dispatches(self):

        self.scope.side_effect = ValueError("private detail")

        result = service.execute(request())

        self.assertEqual(result.error_code, "scope_unavailable")
        self.runner.assert_not_called()

    def test_cross_scope_evidence_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            sources=[
                {"document_id": 999, "chunk_index": 0}
            ]
        )

        result = service.execute(request())

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "invalid_result")
        self.assertEqual(result.answer, "")

    def test_stale_evidence_rejected(self):

        self.evidence.side_effect = ValueError("unavailable")

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_wrong_provider_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(provider="openai")

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_wrong_engine_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture("langchain")

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_wrong_model_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(model="unexpected")

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_oversized_context_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            retrieved_contexts=["x" * 24001]
        )

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_empty_answer_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(answer="")

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_missing_grounding_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(grounding_status=None)

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_cancel_before_execution(self):

        result = service.execute(
            request(), cancelled=lambda: True
        )

        self.assertEqual(result.status, "cancelled")
        self.runner.assert_not_called()

    def test_late_result_discarded(self):

        states = iter([False, False, True])

        result = service.execute(
            request(), cancelled=lambda: next(states)
        )

        self.assertEqual(result.status, "cancelled")
        self.assertEqual(result.answer, "")
        self.assertEqual(result.evidence, ())

    def test_provider_error_is_sanitized(self):

        self.runner.side_effect = RuntimeError(
            "private upstream message"
        )

        result = service.execute(request())

        self.assertEqual(result.error_code, "execution_failed")
        self.assertNotIn(
            "private upstream message", str(result.as_dict())
        )

    def test_configuration_failure_never_dispatches(self):

        self.cfg.side_effect = ValueError("configuration")

        result = service.execute(request("langflow"))

        self.assertEqual(
            result.error_code, "configuration_invalid"
        )

        self.runner.assert_not_called()

    def test_configuration_change_discards_result(self):

        self.cfg.side_effect = [
            config(),
            dict(config(), generation_model="changed"),
        ]

        result = service.execute(request())

        self.assertEqual(
            result.error_code, "configuration_invalid"
        )

        self.assertEqual(result.answer, "")

    def test_abstention_result(self):

        from knowledge.grounding import ABSTENTION

        self.runner.side_effect = None

        self.runner.return_value = capture(
            answer=ABSTENTION,
            sources=[],
            retrieved_contexts=[],
            generation_performed=False,
            grounding_status="abstained",
        )

        result = service.execute(request())

        self.assertEqual(result.status, "abstained")

    def test_soft_time_limit_propagated(self):

        from billiard.exceptions import SoftTimeLimitExceeded

        self.runner.side_effect = SoftTimeLimitExceeded()

        with self.assertRaises(SoftTimeLimitExceeded):
            service.execute(request())


class ResultTests(unittest.TestCase):

    def test_evidence_reference_immutable(self):

        ref = EvidenceReference(1, 0)

        with self.assertRaises(FrozenInstanceError):
            ref.document_id = 2

    def test_invalid_reference(self):

        with self.assertRaises(ValueError):
            EvidenceReference(True, 0)

    def test_failure_cannot_publish_answer(self):

        with self.assertRaises(ValueError):

            ExecutionResult(
                engine="custom",
                provider="ollama",
                status="failed",
                duration_ms=1,
                error_code="execution_failed",
                answer="must not be returned",
            )



class GroundingSecurityTests(ServiceTests):

    def test_unknown_grounding_status_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            grounding_status="unknown"
        )

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_hallucinated_answer_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            answer="Project Redbird [1]"
        )

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")
        self.assertEqual(result.answer, "")

    def test_invalid_citation_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            answer="Project Bluebird [99]"
        )

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_langflow_supported_answer_verified(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            "langflow",
            grounding_status="workflow_output_unverified",
        )

        result = service.execute(request("langflow"))

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.grounding_status, "literal_match")

    def test_langflow_unsupported_answer_abstains(self):

        from knowledge.grounding import ABSTENTION

        self.runner.side_effect = None
        self.runner.return_value = capture(
            "langflow",
            grounding_status="workflow_output_unverified",
            answer="Unsupported answer [1]",
        )

        result = service.execute(request("langflow"))

        self.assertEqual(result.status, "abstained")
        self.assertEqual(result.answer, ABSTENTION)
        self.assertEqual(
            result.grounding_status, "fallback_abstained"
        )

    def test_native_unverified_workflow_status_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            grounding_status="workflow_output_unverified"
        )

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_duplicate_evidence_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            sources=[
                {"document_id": 1, "chunk_index": 0},
                {"document_id": 1, "chunk_index": 0},
            ],
            retrieved_contexts=[
                "Project Bluebird",
                "Project Bluebird",
            ],
        )

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")

    def test_abstention_status_with_answer_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            grounding_status="model_abstained"
        )

        result = service.execute(request())

        self.assertEqual(result.error_code, "invalid_result")


    def test_langflow_recovers_supported_evidence(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            "langflow",
            answer="The service is Auth0 [1]",
            grounding_status="workflow_output_unverified",
            retrieved_contexts=[
                "Project Bluebird authentication service is Keycloak."
            ],
        )

        result = service.execute(request(
            "langflow",
            question="Project Bluebird authentication service?",
        ))

        self.assertEqual(result.status, "completed")
        self.assertEqual(
            result.grounding_status, "extractive_fallback"
        )
        self.assertIn("Keycloak", result.answer)
        self.assertNotIn("Auth0", result.answer)
        self.assertEqual(self.runner.call_count, 1)

    def test_langflow_fallback_insufficient_evidence(self):

        from knowledge.grounding import ABSTENTION

        self.runner.side_effect = None
        self.runner.return_value = capture(
            "langflow",
            answer="Keycloak [1]",
            grounding_status="workflow_output_unverified",
        )

        result = service.execute(request(
            "langflow",
            question="Project Bluebird lunar submarine?",
        ))

        self.assertEqual(result.status, "abstained")
        self.assertEqual(result.answer, ABSTENTION)

    def test_langflow_fallback_ambiguous_evidence(self):

        from knowledge.grounding import ABSTENTION

        self.runner.side_effect = None
        self.runner.return_value = capture(
            "langflow",
            answer="Unsupported answer [1]",
            grounding_status="workflow_output_unverified",
            sources=[
                {"document_id": 1, "chunk_index": 0},
                {"document_id": 1, "chunk_index": 1},
            ],
            retrieved_contexts=[
                "Project Bluebird authentication service is Keycloak.",
                "Project Bluebird authentication service is Auth0.",
            ],
        )

        result = service.execute(request(
            "langflow",
            question="Project Bluebird authentication service?",
        ))

        self.assertEqual(result.status, "abstained")
        self.assertEqual(result.answer, ABSTENTION)

    def test_langflow_invalid_fallback_rejected(self):

        self.runner.side_effect = None
        self.runner.return_value = capture(
            "langflow",
            answer="Unsupported answer [1]",
            grounding_status="workflow_output_unverified",
        )

        with patch(
            "knowledge.chat_grounding.fallback_excerpts",
            return_value="Invented evidence [99]",
        ):
            result = service.execute(request("langflow"))

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.error_code, "invalid_result")
        self.assertEqual(result.answer, "")

if __name__ == "__main__":
    unittest.main()
