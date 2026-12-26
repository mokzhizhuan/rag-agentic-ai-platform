"""The controlled import, run on a made-up bundle of the same shape.

The approved bundle is private and stays the separate check in import_evaluation_v2_test.
This one needs no private file, so every checkout can show that the import still works.
"""
import json
import tempfile
from collections import Counter
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from . import import_evaluation_v2_test as private
from .management.commands.import_evaluation import BASELINE_SHA256, ENGINES, fingerprint
from .models import EvaluationMetricResult, EvaluationRun
from .scope_metadata_test import controlled_metadata
from .tests import build_test_bundle

COMMAND = "ai_frameworks.evaluation.management.commands.import_evaluation"


def made_up_bundle():
    bundle = build_test_bundle()
    row, rows = bundle["responses"][0], []
    for engine in sorted(ENGINES):
        for n in range(10):
            new = deepcopy(row)
            new.update(engine=engine, case_id=f"MADE-UP-{n:02}", retrieval_metadata=controlled_metadata(), response_sha256=f"{n:064x}",
                       extraction_summary=dict(claims=n))
            new["abstention_metrics"]["abstention_profile"] = "abstention-heuristic-v2"
            for name, metric in new["metrics"].items():
                metric.update(score_provisional=n == 1 and name == "faithfulness", review_required=n == 1, logical_calls=1, total_attempts=1)
                if n == 0:
                    metric.update(status="undefined", score=None)
            rows.append(new)
    return dict(bundle, schema_version="evaluation-bundle-v2", responses=rows, response_count=50, metric_count=sum(len(r["metrics"]) for r in rows),
                provenance=dict(kind="made up for a test"))


class SyntheticImportTests(private.IntegratedImportTests):
    @classmethod
    def setUpClass(cls):
        cls.bundle = made_up_bundle()
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.path = Path(cls.folder.name) / "bundle.json"
        cls.path.write_text(json.dumps(cls.bundle), encoding="utf-8")
        digest = fingerprint(cls.bundle)
        for target in (f"{COMMAND}.APPROVED_V2_SHA256", f"{private.__name__}.APPROVED_V2_SHA256"):
            p = patch(target, digest); p.start(); cls.addClassCleanup(p.stop)
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.baseline, cls.other = (EvaluationRun.objects.create(owner_sub=owner, name=name, schema_version="evaluation-bundle-v1", bundle_sha256=digest)
                                   for owner, name, digest in ((private.OWNER, "Baseline", BASELINE_SHA256), (private.OTHER, "Other", "a" * 64)))

    def invoke(self, owner=private.OWNER, path=None, confirm=True, dry=False):
        return super().invoke(owner, path or self.path, confirm, dry)

    def test_status_and_review_counts(self):
        metrics = list(EvaluationMetricResult.objects.filter(response__run=self.import_run()))
        expected = [m for r in self.bundle["responses"] for m in r["metrics"].values()]
        self.assertEqual(Counter(m.status for m in metrics), Counter(m["status"] for m in expected))
        for field in ("score_provisional", "review_required"):
            self.assertEqual(sum(m.execution_metadata[field] for m in metrics), sum(m[field] for m in expected))
        self.assertEqual(sum(m.score is None for m in metrics), 25)

    def test_owner_api_preserves_v2_metadata(self):
        run, client = self.import_run(), private.APIClient()
        client.force_authenticate(user=private.signed_in(private.OWNER, private.ENGINEER))
        data = client.get(f"/api/evaluation/{run.pk}/").data
        self.assertEqual((data["run"]["schema_version"], data["run"]["configuration"]["provenance"]), ("evaluation-bundle-v2", self.bundle["provenance"]))
        self.assertEqual(sum(m["score"] is None for r in data["responses"] for m in r["metrics"].values()), 25)
