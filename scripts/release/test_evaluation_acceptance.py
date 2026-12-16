"""Offline Phase 15 release contract tests; no real credentials or service writes."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import common
import docker_validation as helper
import gate
import suite_inventory
import operations_acceptance as acceptance


class EvaluationAcceptanceTests(unittest.TestCase):
    def test_plan_extends_without_changing_older_plans(self):
        old=suite_inventory.load(); new=suite_inventory.load(phase15=True)
        self.assertEqual(set(new['django'])-set(old['django']), {'phase14-workflows','phase15-quality'})
        for group in old['django']: self.assertEqual(old['django'][group],new['django'][group])
        for group in ('backend','unit','frontend_groups'): self.assertEqual(old[group],new[group])
        for label in ('phase14-workflows','phase15-quality'):
            for module in new['django'][label]: self.assertTrue((common.ROOT/'backend'/(module.replace('.','/')+'.py')).is_file())
        public=suite_inventory.load(public=True,phase15=True)
        new['django']['historical-evaluation'].remove(suite_inventory.PRIVATE_MODULE)
        self.assertEqual(public,new)

    def test_idle_contract_extends_both_guards(self):
        for older in (helper.plan(),helper.plan(phase13=True)):
            self.assertEqual(older['idle_count'],4)
            self.assertNotIn('QualityJob',older['idle'])
        p=helper.plan(phase15=True)
        self.assertEqual(p['idle_count'],6)
        compile(p['idle'],'<idle>','exec')
        self.assertIn("WorkflowRun.objects.filter(status__in=['queued','running','awaiting_approval']).count()",p['idle'])
        self.assertIn("QualityJob.objects.filter(status__in=['queued','running']).count()",p['idle'])
        self.assertIn('enterprise_workflows_workflowrun',p['sql']['ACTIVE'])
        self.assertIn('evaluation_qualityjob',p['sql']['ACTIVE'])
        self.assertEqual(p['sql']['ACTIVE'].count('SELECT count(*)'),6)

    def test_exact_candidate_requires_all_new_suites(self):
        candidate={'head':'a'*40,'tree':'b'*40,'branch':suite_inventory.PHASE15_BRANCH}
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); rows=[]
            for label,is_test in gate.expected_suites(phase15=True).items():
                body=('# tests 1\n# pass 1\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n' if label.startswith('frontend-') and is_test else 'Ran 1 test in 0.1s\nOK\n' if is_test else 'check complete\n')
                log=d/(label+'.log'); log.write_text(body)
                rows.append(dict(suite=label,status='pass',tests=1 if is_test else None,log=log.name,sha256=common.sha256(log)))
            report=dict(schema='phase15-regression-v1',status='pass',candidate=candidate,suites=rows,test_executions=sum(r['tests'] or 0 for r in rows))
            path=d/'summary.json'; common.write_json(path,report)
            self.assertEqual(gate.verify_regression(d,candidate['tree'],phase15=True,candidate=candidate),report['test_executions'])
            with self.assertRaises(common.ReleaseError): gate.verify_regression(d,candidate['tree'],phase15=True,candidate={**candidate,'head':'c'*40})
            with self.assertRaises(common.ReleaseError): gate.verify_regression(d,candidate['tree'],phase13=True,candidate=candidate)
            report['suites']=[r for r in rows if r['suite']!='phase15-quality'];report['test_executions']-=1;common.write_json(path,report)
            with self.assertRaises(common.ReleaseError): gate.verify_regression(d,candidate['tree'],phase15=True,candidate=candidate)

    def test_final_gate_uses_evaluation_evidence(self):
        candidate={'head':'a'*40,'tree':'b'*40,'branch':suite_inventory.PHASE15_BRANCH}
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); (d/'live').mkdir()
            common.write_json(d/'candidate.json',candidate)
            common.write_json(d/'attestation.json',dict(ci_commit=candidate['head'],ci_run_url='https://github.com/mokzhizhuan/rag-agentic-ai-platform/actions/runs/123',hosted_ci=True,browser_acceptance=True,private_backup=True))
            for p in ('summary.json','manifest.json','restore-report.json','live/summary.json'): (d/p).write_text('{}')
            with patch.object(acceptance,'verify_regression',return_value=42) as regression,patch.object(acceptance,'verify_restore',return_value={'verified_utc':'2026-01-01T00:00:00+00:00'}),patch.object(acceptance,'verify_live',return_value={'created_utc':'2026-01-01T00:01:00+00:00'}):
                result=acceptance.verify(d,d,d)
                self.assertEqual(result['schema'],'phase15-gate-v1')
                regression.assert_called_once_with(d,candidate['tree'],phase13=True,phase15=True,candidate=candidate)
