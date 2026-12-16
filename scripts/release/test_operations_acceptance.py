"""Synthetic checks for the new plan and acceptance evidence; no live services."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
import common
import gate
import suite_inventory
import operations_acceptance as acceptance


class PlanTests(unittest.TestCase):
    def test_matches_existing_explicit_local_runner(self):
        source=(common.ROOT/'scripts/retrieval/regression.ps1').read_text()
        plan=suite_inventory.load()
        for groups in ('unit','django'):
            for label,modules in plan[groups].items():
                line=next(line for line in source.splitlines() if "'"+label+"'" in line)
                actual=re.findall(r"'([^']+)'",line)
                expected=[label]+(['-m','unittest'] if groups=='unit' else [])+modules
                self.assertEqual(actual,expected)
                for module in modules: self.assertTrue((common.ROOT/'backend'/(module.replace('.','/')+'.py')).is_file())
        self.assertEqual(len(plan['django']),9)
        self.assertEqual(len(plan['unit']),4)
        self.assertEqual(len(plan['frontend_groups']),5)
        for name,build,tests in plan['frontend_groups']:
            self.assertIn(f"Run-Frontend '{name}' '{build}'",source)
            for test in tests: self.assertTrue((common.ROOT/'frontend/tests'/test).is_file())

    def test_public_plan_excludes_only_private_module(self):
        full,public=suite_inventory.load(),suite_inventory.load(public=True)
        full['django']['historical-evaluation'].remove(suite_inventory.PRIVATE_MODULE)
        self.assertEqual(full,public)
        self.assertIn(suite_inventory.PRIVATE_MODULE,suite_inventory.load()['django']['historical-evaluation'])

    def test_operations_gate_preserves_legacy_plan(self):
        legacy,new=gate.expected_suites(),gate.expected_suites(True)
        self.assertNotIn('phase13-operations',legacy)
        self.assertIn('phase13-operations',new)
        self.assertIn('historical-fixture-fingerprint',new)
        self.assertIn('frontend-retrieval',new)
        self.assertIn('phase13-runtime-source',new)
        self.assertIn('dependency-check',new)

    def test_exact_candidate_and_log_hashes(self):
        candidate={'head':'a'*40,'tree':'b'*40,'branch':suite_inventory.BRANCH}
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp); rows=[]
            for name,is_test in gate.expected_suites(True).items():
                if is_test and name.startswith('frontend-'):
                    body='# tests 1\n# pass 1\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n'
                elif is_test: body='Ran 1 test in 0.1s\nOK\n'
                else: body='check complete\n'
                log=d/(name+'.log'); log.write_text(body)
                rows.append({'suite':name,'status':'pass','tests':1 if is_test else None,'log':log.name,'sha256':common.sha256(log)})
            total=sum(r['tests'] or 0 for r in rows)
            common.write_json(d/'summary.json',{'schema':'phase13-regression-v1','status':'pass','candidate':candidate,'suites':rows,'test_executions':total})
            self.assertEqual(gate.verify_regression(d,candidate['tree'],phase13=True,candidate=candidate),total)
            with self.assertRaises(common.ReleaseError): gate.verify_regression(d,candidate['tree'],phase13=True,candidate={**candidate,'head':'c'*40})
            (d/rows[0]['log']).write_text('altered')
            with self.assertRaises(common.ReleaseError): gate.verify_regression(d,candidate['tree'],phase13=True,candidate=candidate)


class LiveTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup); self.d=Path(temp.name)
        self.candidate={'head':'a'*40,'tree':'b'*40,'branch':suite_inventory.BRANCH}
        self.ids=[c*32 for c in 'abc']
        self.live={'status':'pass','paid_calls':False,'checks':dict.fromkeys(acceptance.CHECKS,True),'dependencies':{'cache':True,'database':True},'local_probes':[{'component':c,'status':'reachable'} for c in ('keycloak','ollama','langflow')],'request_ids':self.ids}
        self.write('live.json',self.live)
        self.write('events.json',[{'correlation_id':i,'event':'http.completed','method':'GET','status':200,'route':r} for i,r in zip(self.ids,['api/health/live/','api/health/ready/','api/health/live/'])])
        self.write('worker.json',{'status':'pass','broker_reachable':True,'activity':{'status':'observed','state':'idle'}})
        self.write('host-memory.json',{'TotalVisibleMemorySize':100,'FreePhysicalMemory':10,'TotalVirtualMemorySize':200,'FreeVirtualMemory':50})
        for name in ('resources.txt','runtime-resources.txt'): (self.d/name).write_text('synthetic resource snapshot')
        self.seal()

    def write(self,name,body): (self.d/name).write_text(json.dumps(body),encoding='utf-8-sig')
    def seal(self):
        common.write_json(self.d/'summary.json',{'schema':'phase13-live-v1','status':'pass','candidate':self.candidate,'runtime_verified':True,'files':{name:common.sha256(self.d/name) for name in acceptance.LIVE_FILES}})

    def test_bom_reports_and_matching_ids(self):
        self.assertEqual(acceptance.verify_live(self.d,self.candidate)['status'],'pass')

    def test_altered_file_rejected(self):
        (self.d/'resources.txt').write_text('changed')
        with self.assertRaises(common.ReleaseError): acceptance.verify_live(self.d,self.candidate)

    def test_unavailable_optional_dependency_rejected_at_final_gate(self):
        self.live['local_probes'][-1]['status']='unavailable'; self.write('live.json',self.live); self.seal()
        with self.assertRaises(common.ReleaseError): acceptance.verify_live(self.d,self.candidate)

    def test_correlation_mismatch_rejected_even_when_rehashed(self):
        self.live['request_ids'][0]='d'*32; self.write('live.json',self.live); self.seal()
        with self.assertRaises(common.ReleaseError): acceptance.verify_live(self.d,self.candidate)

    def test_unconfirmed_ci_rejected_before_backup_validation(self):
        common.write_json(self.d/'candidate.json',self.candidate)
        common.write_json(self.d/'attestation.json',{'ci_commit':'c'*40,'ci_run_url':'https://github.com/mokzhizhuan/rag-agentic-ai-platform/actions/runs/123','hosted_ci':True,'browser_acceptance':True,'private_backup':True})
        with patch.object(acceptance,'verify_restore') as restore:
            with self.assertRaises(common.ReleaseError): acceptance.verify(self.d,self.d,self.d)
            restore.assert_not_called()
