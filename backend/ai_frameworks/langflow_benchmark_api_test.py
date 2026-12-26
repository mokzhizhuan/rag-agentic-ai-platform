
import json
import os

from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from rest_framework.test import (
    APIRequestFactory,
    force_authenticate,
)

from ai_frameworks.benchmarks.views import (
    compare_frameworks,
)

from ai_frameworks.benchmarks.runner import (
    BENCHMARK_ENGINES,
    DEFAULT_BENCHMARK_ENGINES,
)
from core.test_people import ENGINEER, people, shadow_only


RUNNER = "ai_frameworks.benchmarks.runner"


@people(database=False)
class LangflowBenchmarkAPITests(SimpleTestCase):

    def setUp(self):
        self.factory = APIRequestFactory()

        self.owner_a = SimpleNamespace(
            sub="benchmark-owner-a",
            is_authenticated=True, roles=[ENGINEER],
        )

        self.owner_b = SimpleNamespace(
            sub="benchmark-owner-b",
            is_authenticated=True, roles=[ENGINEER],
        )

        env_patch = patch.dict(
            os.environ,
            {
                "LANGFLOW_ENABLED": "true",
                "LANGFLOW_BENCHMARK_ENABLED": "true",
            },
        )

        env_patch.start()
        self.addCleanup(env_patch.stop)

    def submit(self, payload, user=None):
        request = self.factory.post(
            "/api/benchmarks/compare/",
            payload,
            format="json",
        )

        if user is not None:
            force_authenticate(
                request,
                user=user,
            )

        return compare_frameworks(request)

    @staticmethod
    def fake_benchmark(
        question,
        owner_sub,
        engine,
        provider,
    ):
        return {
            "engine": engine,
            "provider": provider,
            "model": "llama3.2",
            "answer": "Synthetic answer [1]",
            "generation_performed": True,
            "metrics": {
                "total_ms": 100.0,
                "retrieved_chunks": 1,
            },
            "sources": [],
        }

    @patch(f"{RUNNER}.run_benchmark")
    def test_unauthenticated_request(
        self,
        mocked_run,
    ):
        response = self.submit({
            "question": "Test question",
            "engines": ["custom", "langflow"],
        })

        self.assertEqual(response.status_code, 401)

        mocked_run.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_default_four_engines(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = self.fake_benchmark

        response = self.submit(
            {
                "question": "Test question",
            },
            self.owner_a,
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["execution_order"],
            list(DEFAULT_BENCHMARK_ENGINES),
        )

        self.assertEqual(
            len(response.data["results"]),
            4,
        )

    @patch(f"{RUNNER}.run_benchmark")
    def test_explicit_five_engines(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = self.fake_benchmark

        response = self.submit(
            {
                "question": "Test question",
                "engines": list(BENCHMARK_ENGINES),
            },
            self.owner_a,
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["execution_order"],
            list(BENCHMARK_ENGINES),
        )

        self.assertEqual(
            len(response.data["results"]),
            5,
        )

        self.assertEqual(mocked_run.call_count, 5)

    @patch(f"{RUNNER}.run_benchmark")
    def test_disabled_langflow_rejected(
        self,
        mocked_run,
    ):
        with patch.dict(
            os.environ,
            {"LANGFLOW_BENCHMARK_ENABLED": "false"},
        ):
            response = self.submit(
                {
                    "question": "Test question",
                    "engines": ["custom", "langflow"],
                },
                self.owner_a,
            )

        self.assertEqual(response.status_code, 400)

        mocked_run.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_default_works_when_disabled(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = self.fake_benchmark

        with patch.dict(
            os.environ,
            {"LANGFLOW_BENCHMARK_ENABLED": "false"},
        ):
            response = self.submit(
                {
                    "question": "Test question",
                },
                self.owner_a,
            )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            len(response.data["results"]),
            4,
        )

    @patch(f"{RUNNER}.run_benchmark")
    def test_authenticated_owner_forwarded(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = self.fake_benchmark

        response = self.submit(
            {
                "question": "Test question",
                "engines": ["custom", "langflow"],
            },
            self.owner_a,
        )

        self.assertEqual(response.status_code, 200)

        for call in mocked_run.call_args_list:
            self.assertEqual(
                call.args[1],
                self.owner_a.sub,
            )

    @patch(f"{RUNNER}.run_benchmark")
    def test_second_owner_forwarded(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = self.fake_benchmark

        response = self.submit(
            {
                "question": "Test question",
                "engines": ["custom", "langflow"],
            },
            self.owner_b,
        )

        self.assertEqual(response.status_code, 200)

        for call in mocked_run.call_args_list:
            self.assertEqual(
                call.args[1],
                self.owner_b.sub,
            )

    @patch(f"{RUNNER}.run_benchmark")
    def test_owner_spoofing_rejected(self, mocked_run):
        response = self.submit(
            {"question": "Test question", "engines": ["custom", "langflow"],
             "owner_sub": self.owner_b.sub}, self.owner_a,
        )
        self.assertEqual(response.status_code, 400)
        mocked_run.assert_not_called()

    @patch(f"{RUNNER}._run_benchmark")
    @patch(f"{RUNNER}.record")
    def test_internal_context_not_exposed(
        self,
        mocked_record,
        mocked_internal,
    ):
        mocked_internal.side_effect = (
            self.fake_benchmark
        )

        response = self.submit(
            {
                "question": "Test question",
                "engines": ["custom", "langflow"],
            },
            self.owner_a,
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            mocked_internal.call_count,
            2,
        )

        for call in mocked_internal.call_args_list:
            self.assertFalse(
                call.kwargs.get(
                    "capture_context",
                    False,
                )
            )

        self.assertEqual(mocked_record.call_count, 2)
        for call in mocked_internal.call_args_list:
            self.assertIsNone(call.kwargs.get("document_ids"))

        for result in response.data["results"]:
            self.assertNotIn(
                "retrieved_contexts",
                result,
            )

    @patch(f"{RUNNER}.run_benchmark")
    def test_unsupported_provider(
        self,
        mocked_run,
    ):
        response = self.submit(
            {
                "question": "Test question",
                "provider": "openai",
                "engines": ["custom", "langflow"],
            },
            self.owner_a,
        )

        self.assertEqual(response.status_code, 400)

        mocked_run.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_invalid_selection(
        self,
        mocked_run,
    ):
        for engines in (
            ["langflow"],
            ["langflow", "langflow"],
            ["custom", "unknown"],
        ):
            with self.subTest(engines=engines):
                response = self.submit(
                    {
                        "question": "Test question",
                        "engines": engines,
                    },
                    self.owner_a,
                )

                self.assertEqual(
                    response.status_code,
                    400,
                )

        mocked_run.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_reverse_execution_order(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = self.fake_benchmark

        response = self.submit(
            {
                "question": "Test question",
                "engines": list(BENCHMARK_ENGINES),
                "order": "reverse",
            },
            self.owner_a,
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.data["execution_order"],
            list(reversed(BENCHMARK_ENGINES)),
        )

    @patch(f"{RUNNER}.run_benchmark")
    def test_invalid_execution_order(
        self,
        mocked_run,
    ):
        response = self.submit(
            {
                "question": "Test question",
                "engines": ["custom", "langflow"],
                "order": "invalid",
            },
            self.owner_a,
        )

        self.assertEqual(response.status_code, 400)

        mocked_run.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_internal_error_hidden(
        self,
        mocked_run,
    ):
        mocked_run.side_effect = RuntimeError(
            "Synthetic sensitive internal information"
        )

        response = self.submit(
            {
                "question": "Test question",
                "engines": ["custom", "langflow"],
            },
            self.owner_a,
        )

        self.assertEqual(response.status_code, 503)

        self.assertEqual(
            response.data["detail"],
            "Benchmark failed. Check backend logs.",
        )

        self.assertNotIn(
            "Synthetic sensitive internal information",
            str(response.data),
        )

    @patch(f"{RUNNER}._run_benchmark")
    @patch(f"{RUNNER}.record")
    def test_internal_overrides_rejected(self, mocked_record, mocked_internal):
        for field, value in (("capture_context", True), ("capture_context", False),
                             ("document_ids", [999]), ("document_id", 999)):
            with self.subTest(field=field, value=value):
                response = self.submit({"question": "Test question", field: value}, self.owner_a)
                self.assertEqual(response.status_code, 400)
                mocked_internal.assert_not_called()
                mocked_record.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_unknown_fields_rejected(self, mocked_run):
        fields = {"flow_id": "fake", "base_url": "http://example.invalid",
                  "session_id": "fake", "api_key": "fake", "tweaks": {},
                  "context": "fake", "source_passages": [], "sources": [],
                  "unknown_field": True}
        for field, value in fields.items():
            with self.subTest(field=field):
                response = self.submit({"question": "Test question", field: value}, self.owner_a)
                self.assertEqual(response.status_code, 400)
                mocked_run.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_non_object_json_rejected(self, mocked_run):
        for body in ([], ["question"], 123, True, "invalid", None):
            with self.subTest(body=body):
                request = self.factory.generic("POST", "/api/benchmarks/compare/",
                                               json.dumps(body), content_type="application/json")
                force_authenticate(request, user=self.owner_a)
                self.assertEqual(compare_frameworks(request).status_code, 400)
                mocked_run.assert_not_called()

    @shadow_only
    @patch(f"{RUNNER}.run_benchmark")
    def test_invalid_authenticated_subject(self, mocked_run):
        users = [SimpleNamespace(sub=sub, is_authenticated=True, roles=[ENGINEER])
                 for sub in ("", " ", None, 123, "x" * 121)]
        users.append(SimpleNamespace(is_authenticated=True, roles=[ENGINEER]))
        for user in users:
            with self.subTest(user=user):
                response = self.submit({"question": "Test question"}, user)
                self.assertEqual(response.status_code, 403)
                mocked_run.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_invalid_questions(self, mocked_run):
        for question in (None, 123, [], "", " ", "a", "x" * 1001):
            with self.subTest(question=question):
                self.assertEqual(self.submit({"question": question}, self.owner_a).status_code, 400)
                mocked_run.assert_not_called()
        self.assertEqual(self.submit({}, self.owner_a).status_code, 400)
        mocked_run.assert_not_called()

    @patch(f"{RUNNER}.run_benchmark")
    def test_legacy_reverse_order(self, mocked_run):
        mocked_run.side_effect = self.fake_benchmark
        response = self.submit({"question": "Test question", "reverse_order": True}, self.owner_a)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["execution_order"], list(reversed(DEFAULT_BENCHMARK_ENGINES)))
        self.assertEqual(mocked_run.call_count, 4)

    @patch(f"{RUNNER}.run_benchmark")
    def test_invalid_legacy_order(self, mocked_run):
        for value in (None, 1, "true", []):
            with self.subTest(value=value):
                response = self.submit({"question": "Test question", "reverse_order": value}, self.owner_a)
                self.assertEqual(response.status_code, 400)
                mocked_run.assert_not_called()
