"""Local database recorder coverage; no model or cloud calls."""
from unittest.mock import patch
from django.test import TestCase
from ai_frameworks.benchmarks.runner import run_benchmark, BENCHMARK_ENGINES
from .models import Execution


class BenchmarkRecordingTests(TestCase):
    @patch("ai_frameworks.benchmarks.runner._run_benchmark")
    def test_all_five_engines_recorded(self, execute):
        execute.return_value = {"metrics": {"retrieved_chunks": 2}, "answer": "private answer", "sources": [{"text": "private evidence"}]}
        self.assertEqual(len(BENCHMARK_ENGINES), 5)
        for engine in BENCHMARK_ENGINES:
            run_benchmark("private question", "owner-a", engine)
            row = Execution.objects.get(owner_sub="owner-a", source="benchmark", metadata__engine=engine)
            self.assertEqual(row.metadata["status"], "success")
            self.assertEqual(row.metadata["retrieved_chunks"], 2)
            self.assertEqual(set(row.metadata), {"engine", "provider", "route", "status", "retrieved_chunks", "duration_ms"})
        self.assertEqual(Execution.objects.count(), 5)
        self.assertEqual(execute.call_count, 5)

    @patch("ai_frameworks.benchmarks.runner._run_benchmark", side_effect=RuntimeError("private error"))
    def test_failed_benchmark_recorded_once(self, execute):
        with self.assertRaises(RuntimeError):
            run_benchmark("private question", "owner-b", "langflow")
        row = Execution.objects.get(owner_sub="owner-b", source="benchmark")
        self.assertEqual(row.metadata["engine"], "langflow")
        self.assertEqual(row.metadata["status"], "error")
        self.assertNotIn("private", str(row.metadata))
        execute.assert_called_once()
