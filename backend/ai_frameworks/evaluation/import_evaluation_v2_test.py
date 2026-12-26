"""Integration tests for the approved controlled V2 bundle.

The external audit bundle is intentionally not committed to Git.
Copy it to /tmp in the backend before running these tests explicitly.
"""
import copy
import json
import tempfile
from collections import Counter
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection
from django.test import TestCase
from rest_framework.test import APIClient

from .models import EvaluationRun, EvaluationResponse, EvaluationMetricResult
from .management.commands.import_evaluation import (
    APPROVED_V2_SHA256, BASELINE_SHA256, fingerprint,
    metric_execution_metadata, database_capture_fingerprint,
)
from core.test_people import ENGINEER, people, signed_in

BUNDLE = Path('/tmp/phase10-9-7E-8I-integrated-bundle-v2.json')
OWNER = 'v2-regression-owner-a'
OTHER = 'v2-regression-owner-b'


@people()
class IntegratedImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        if connection.settings_dict['NAME'] != 'test_ragdb':
            raise RuntimeError('Run only in the isolated test_ragdb database.')
        cls.bundle = json.loads(BUNDLE.read_text(encoding='utf-8-sig'))
        if fingerprint(cls.bundle) != APPROVED_V2_SHA256:
            raise ValueError('Approved test bundle checksum mismatch.')
        cls.baseline = EvaluationRun.objects.create(
            owner_sub=OWNER, name='Synthetic baseline ownership anchor',
            schema_version='evaluation-bundle-v1', bundle_sha256=BASELINE_SHA256,
            configuration={'test_anchor': True},
        )
        cls.other = EvaluationRun.objects.create(
            owner_sub=OTHER, name='Other owner test run',
            schema_version='evaluation-bundle-v1', bundle_sha256='a'*64,
        )

    def counts(self):
        return tuple(m.objects.count() for m in (
            EvaluationRun, EvaluationResponse, EvaluationMetricResult))

    def invoke(self, owner=OWNER, path=BUNDLE, confirm=True, dry=False):
        out = StringIO()
        call_command('import_evaluation', str(path), owner_sub=owner,
                     name='Integrated V2 test', confirm_owner=confirm,
                     dry_run=dry, stdout=out)
        return out.getvalue()

    def import_run(self):
        self.invoke()
        return EvaluationRun.objects.get(owner_sub=OWNER,
                                         bundle_sha256=APPROVED_V2_SHA256)

    def test_valid_full_import(self):
        before = self.counts()
        run = self.import_run()
        self.assertEqual(self.counts(), tuple(a+b for a,b in zip(before,(1,50,250))))
        self.assertEqual(run.schema_version, 'evaluation-bundle-v2')
        self.assertEqual(run.configuration['provenance'], self.bundle['provenance'])
        self.assertEqual(run.configuration['metric_profiles'], self.bundle['metric_profiles'])
        self.assertEqual(run.configuration['ownership_method'], 'operator-confirmed-baseline-owner')
        self.assertEqual(Counter(run.responses.values_list('engine',flat=True)),
                         dict.fromkeys(('custom','langchain','langgraph','llamaindex','langflow'),10))

    def test_all_metric_values_and_metadata(self):
        run = self.import_run()
        actual = {r.capture_key:r for r in run.responses.prefetch_related('metrics')}
        for row in self.bundle['responses']:
            response = actual[database_capture_fingerprint(row)]
            self.assertEqual(response.retrieval_metadata, row['retrieval_metadata'])
            self.assertEqual(response.abstention_metrics, row['abstention_metrics'])
            self.assertEqual(response.citation_metrics, row['citation_metrics'])
            self.assertEqual(response.performance_metrics, row['performance_metrics'])
            metrics = {m.metric_name:m for m in response.metrics.all()}
            self.assertEqual(set(metrics), set(row['metrics']))
            for name, expected in row['metrics'].items():
                m = metrics[name]
                for field in ('metric_profile','judge_model','embedding_model','strictness','score','status','duration_seconds'):
                    self.assertEqual(getattr(m,field), expected[field])
                self.assertEqual(m.execution_metadata, metric_execution_metadata(run.schema_version,row,expected))
                self.assertEqual(m.execution_metadata['response_sha256'],row['response_sha256'])
                self.assertEqual(m.execution_metadata['extraction_summary'],row['extraction_summary'])
                for field in ('score_provisional','review_required','logical_calls','total_attempts'):
                    self.assertEqual(m.execution_metadata[field],expected[field])

    def test_status_and_review_counts(self):
        run = self.import_run()
        metrics = list(EvaluationMetricResult.objects.filter(response__run=run))
        self.assertEqual(Counter(m.status for m in metrics), {'success':221,'undefined':4,'not_applicable':25})
        self.assertEqual(sum(m.execution_metadata['score_provisional'] for m in metrics),12)
        self.assertEqual(sum(m.execution_metadata['review_required'] for m in metrics),13)
        self.assertEqual(sum(m.score is None for m in metrics),29)
        self.assertTrue(any(m.score == 0 and m.status == 'success' for m in metrics))

    def test_dry_run_no_writes(self):
        before = self.counts()
        self.assertIn('DRY RUN: PASS',self.invoke(dry=True))
        self.assertEqual(self.counts(),before)

    def test_duplicate_import(self):
        run = self.import_run()
        before = self.counts()
        self.assertIn('Already imported',self.invoke())
        self.assertEqual(self.counts(),before)
        self.assertEqual(EvaluationRun.objects.get(bundle_sha256=APPROVED_V2_SHA256).pk,run.pk)

    def test_wrong_owner(self):
        before = self.counts()
        with self.assertRaisesRegex(CommandError,'original historical baseline owner'):
            self.invoke(owner=OTHER)
        self.assertEqual(self.counts(),before)

    def test_missing_confirmation(self):
        before = self.counts()
        with self.assertRaises(CommandError):
            self.invoke(confirm=False)
        self.assertEqual(self.counts(),before)

    def test_tampered_bundle_rejected(self):
        before = self.counts()
        bundle = copy.deepcopy(self.bundle)
        bundle['responses'][0]['metrics']['faithfulness']['score'] = 0.123
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'tampered.json'
            path.write_text(json.dumps(bundle),encoding='utf-8')
            with self.assertRaisesRegex(CommandError,'not the approved'):
                self.invoke(path=path)
        self.assertEqual(self.counts(),before)

    def test_transaction_rollback_after_partial_writes(self):
        before = self.counts()
        create = EvaluationMetricResult.objects.create
        count = 0
        def fail_later(**kwargs):
            nonlocal count
            count += 1
            if count == 7:
                raise IntegrityError('Injected metric write failure')
            return create(**kwargs)
        with patch.object(EvaluationMetricResult.objects,'create',side_effect=fail_later):
            with self.assertRaises(IntegrityError):
                self.invoke()
        self.assertEqual(count,7)
        self.assertEqual(self.counts(),before)
        self.assertFalse(EvaluationRun.objects.filter(bundle_sha256=APPROVED_V2_SHA256).exists())

    def test_historical_rows_unchanged(self):
        ids = list(EvaluationRun.objects.values_list('pk',flat=True))
        before = list(EvaluationRun.objects.filter(pk__in=ids).order_by('pk').values())
        self.import_run()
        self.assertEqual(list(EvaluationRun.objects.filter(pk__in=ids).order_by('pk').values()),before)

    def test_owner_api_preserves_v2_metadata(self):
        run = self.import_run()
        client = APIClient()
        client.force_authenticate(user=signed_in(OWNER, ENGINEER))
        result = client.get(f'/api/evaluation/{run.pk}/')
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.data['run']['schema_version'],'evaluation-bundle-v2')
        self.assertEqual(result.data['run']['configuration']['provenance'],self.bundle['provenance'])
        rows = result.data['responses']
        self.assertEqual(len(rows),50)
        metrics = [m for r in rows for m in r['metrics'].values()]
        self.assertEqual(len(metrics),250)
        self.assertEqual(sum(m['execution_metadata']['score_provisional'] for m in metrics),12)
        self.assertEqual(sum(m['score'] is None for m in metrics),29)

    def test_cross_owner_api_denied(self):
        run = self.import_run()
        client = APIClient()
        client.force_authenticate(user=signed_in(OTHER, ENGINEER))
        self.assertEqual(client.get(f'/api/evaluation/{run.pk}/').status_code,404)
        overview = client.get('/api/evaluation/')
        self.assertEqual(overview.status_code,200)
        self.assertEqual([r['id'] for r in overview.data['runs']],[self.other.pk])

    def test_unauthenticated_v2_detail(self):
        run = self.import_run()
        self.assertEqual(APIClient().get(f'/api/evaluation/{run.pk}/').status_code,401)
