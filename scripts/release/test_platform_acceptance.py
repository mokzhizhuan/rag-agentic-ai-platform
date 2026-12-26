"""Phase 16 regression plan contracts; no live services required."""

import unittest
from unittest.mock import patch
import io
import json

import common
import docker_validation as helper
import suite_inventory


class PlatformRegressionTests(unittest.TestCase):

    def test_platform_plan_extends_evaluation_plan(self):
        old = suite_inventory.load(phase15=True)
        new = suite_inventory.load(phase16=True)

        self.assertEqual(
            set(new['django']) - set(old['django']),
            {'phase16-capabilities', 'phase16-unified-execution', 'phase16-enterprise-workflows',
             'phase16-cross-surface', 'phase16-document-completion', 'phase16-advanced-ai'},
        )

        for label, modules in old['django'].items():
            self.assertEqual(new['django'][label], modules)

        for group in ('backend', 'unit'):
            self.assertEqual(old[group], new[group])
        self.assertEqual(new['frontend_groups'], old['frontend_groups'] + [suite_inventory.WORKSPACE_CONTRACT_TESTS, suite_inventory.REQUEST_POLLING_TESTS, suite_inventory.WORKFLOW_CONTRACT_TESTS, suite_inventory.CONNECTION_TESTS, suite_inventory.DASHBOARD_TESTS])
        self.assertTrue((common.ROOT / 'frontend/tsconfig.workspace-contracts-test.json').is_file())
        self.assertTrue((common.ROOT / 'frontend/tests/workspace-contracts.test.cjs').is_file())
        self.assertTrue((common.ROOT / 'frontend/tsconfig.request-polling-test.json').is_file())
        self.assertTrue((common.ROOT / 'frontend/tests/request-polling.test.cjs').is_file())
        self.assertTrue((common.ROOT / 'frontend/tsconfig.workflow-contracts-test.json').is_file())
        self.assertTrue((common.ROOT / 'frontend/tests/workflow-contracts.test.cjs').is_file())
        self.assertIn('suite_inventory.WORKFLOW_CONTRACT_TESTS', (common.ROOT / 'scripts/operations/ci.py').read_text(encoding='utf-8'))
        self.assertIn('suite_inventory.REQUEST_POLLING_TESTS', (common.ROOT / 'scripts/operations/ci.py').read_text(encoding='utf-8'))
        self.assertIn('suite_inventory.WORKSPACE_CONTRACT_TESTS', (common.ROOT / 'scripts/operations/ci.py').read_text(encoding='utf-8'))

    def test_exact_capability_modules(self):
        plan = suite_inventory.load(phase16=True)

        self.assertEqual(
            plan['django']['phase16-capabilities'],
            [
                'ai_frameworks.capabilities_test',
                'core.capability_api_test',
                'core.provider_catalog_test',
            ],
        )

        for module in plan['django']['phase16-capabilities']:
            path = common.ROOT / 'backend' / (
                module.replace('.', '/') + '.py'
            )
            self.assertTrue(path.is_file())

    def test_older_plans_exclude_platform_suites(self):
        for plan in (
            suite_inventory.load(),
            suite_inventory.load(phase15=True),
        ):
            self.assertNotIn(
                'phase16-capabilities', plan['django']
            )

    def test_public_plan_excludes_only_private_fixture(self):
        local = suite_inventory.load(phase16=True)

        local['django']['historical-evaluation'].remove(
            suite_inventory.PRIVATE_MODULE
        )

        self.assertEqual(
            suite_inventory.load(public=True, phase16=True),
            local,
        )

    def test_platform_plan_preserves_idle_guards(self):
        previous = helper.plan(phase15=True)
        current = helper.plan(phase16=True)

        self.assertEqual(current['idle_count'], 6)
        self.assertEqual(current['idle'], previous['idle'])
        self.assertEqual(current['sql'], previous['sql'])

        compile(current['idle'], '<idle>', 'exec')

    def test_platform_plan_contains_capability_suite(self):
        plan = helper.plan(phase16=True)

        suites = {
            group['label']: group['modules']
            for group in plan['django']
        }

        self.assertIn('phase14-workflows', suites)
        self.assertIn('phase15-quality', suites)
        self.assertIn('phase16-capabilities', suites)

    def test_offline_dispatcher(self):
        output = io.StringIO()

        with patch('sys.argv', [
            'docker_validation.py', 'plan-phase16'
        ]), patch('sys.stdout', output):
            helper.main()

        result = json.loads(output.getvalue())

        self.assertEqual(result, helper.plan(phase16=True))

    def test_hosted_ci_contains_platform_suite(self):
        path = common.ROOT / 'scripts/operations/ci.py'
        source = path.read_text(encoding='utf-8')

        self.assertIn("suite('phase16-capabilities'", source)
        self.assertIn('ai_frameworks.capabilities_test', source)
        self.assertIn('core.capability_api_test', source)
        self.assertIn("suite('phase15-quality'", source)
        self.assertIn("suite('phase14-workflows'", source)

    def test_platform_branch_and_schema_selection(self):
        path = common.ROOT / 'scripts/release/regression.ps1'
        source = path.read_text(encoding='utf-8')

        self.assertIn(suite_inventory.PHASE16_BRANCH, source)
        self.assertIn('phase16-regression-v1', source)
        self.assertIn('plan-phase16', source)

    def test_candidate_guard_recognizes_platform_branch(self):
        path = common.ROOT / 'scripts/release/common.ps1'
        source = path.read_text(encoding='utf-8')

        self.assertIn(suite_inventory.PHASE16_BRANCH, source)


    def test_unified_execution_suite_registered(self):
        modules = [
            'ai_frameworks.unified_execution_test',
            'ai_frameworks.unified_database_test',
        ]

        plan = suite_inventory.load(phase16=True)

        self.assertEqual(
            plan['django']['phase16-unified-execution'],
            modules,
        )

        for module in modules:
            path = common.ROOT / 'backend' / (
                module.replace('.', '/') + '.py'
            )
            self.assertTrue(path.is_file())

        for earlier in (
            suite_inventory.load(),
            suite_inventory.load(phase15=True),
        ):
            self.assertNotIn(
                'phase16-unified-execution',
                earlier['django'],
            )

        helper_plan = helper.plan(phase16=True)

        suites = {
            row['label']: row['modules']
            for row in helper_plan['django']
        }

        self.assertEqual(
            suites['phase16-unified-execution'],
            modules,
        )

        source = (
            common.ROOT / 'scripts/operations/ci.py'
        ).read_text(encoding='utf-8')

        self.assertIn(
            "suite('phase16-unified-execution'", source
        )

        for module in modules:
            self.assertIn(module, source)

    def test_enterprise_workflows_suite_registered(self):
        label = 'phase16-enterprise-workflows'

        modules = [
            'enterprise_workflows.bindings_test',
            'enterprise_workflows.synthesis_test',
            'enterprise_workflows.langflow_integrity_test',
            'enterprise_workflows.schema_two_integration_test',
            'enterprise_workflows.real_evidence_integration_test',
            'enterprise_workflows.configurable_test',
            'enterprise_workflows.runtime_contracts_test',
            'enterprise_workflows.execution_contracts_test',
            'enterprise_workflows.schema_three_integration_test.SchemaThreeTests',
            'enterprise_workflows.schema_three_evidence_test.SchemaThreeEvidenceTests',
            'enterprise_workflows.governed_tools_test',
            'enterprise_workflows.schema_four_integration_test.SchemaFourTests',
            'enterprise_workflows.artifact_workflow_test',
            'enterprise_workflows.schema_five_integration_test.SchemaFiveTests',
            'core.lifecycle_test.LifecycleTests',
            'core.quality_provenance_test.QualityProvenanceTests',
            'core.quality_provenance_test.QualityProvenanceExportTests',
        ]

        for public in (False, True):
            plan = suite_inventory.load(
                public=public,
                phase16=True,
            )
            self.assertEqual(
                plan['django'][label],
                modules,
            )

        for module in modules:
            path = common.ROOT / 'backend' / (
                ('.'.join(module.split('.')[:-1]) if module.rsplit('.',1)[-1][0].isupper() else module).replace('.', '/') + '.py'
            )
            self.assertTrue(path.is_file())

        for earlier in (
            suite_inventory.load(),
            suite_inventory.load(phase15=True),
        ):
            self.assertNotIn(label, earlier['django'])

        helper_plan = helper.plan(phase16=True)

        suites = {
            row['label']: row['modules']
            for row in helper_plan['django']
        }

        self.assertEqual(suites[label], modules)

        source = (
            common.ROOT / 'scripts/operations/ci.py'
        ).read_text(encoding='utf-8')

        self.assertIn(
            "suite('phase16-enterprise-workflows'",
            source,
        )

        for module in modules:
            self.assertIn(module, source)


    def test_cross_surface_integration_registered(self):
        label='phase16-cross-surface'
        for public in (False,True):
            self.assertEqual(suite_inventory.load(public=public,phase16=True)['django'][label],['core.cross_surface_integration_test'])
        self.assertNotIn(label,suite_inventory.load()['django'])
        source=(common.ROOT/'scripts/operations/ci.py').read_text(encoding='utf-8')
        self.assertIn("suite('phase16-cross-surface'",source)
        self.assertTrue((common.ROOT/'backend/core/cross_surface_integration_test.py').is_file())
        label='phase16-document-completion'
        for public in (False,True):
            self.assertEqual(suite_inventory.load(public=public,phase16=True)['django'][label],['artifacts.document_completion_test'])
        self.assertNotIn(label,suite_inventory.load()['django'])
        self.assertNotIn(label,suite_inventory.load(phase15=True)['django'])
        self.assertIn("suite('phase16-document-completion'",source)
        self.assertTrue((common.ROOT/'backend/artifacts/document_completion_test.py').is_file())
        suites={row['label']:row['modules'] for row in helper.plan(phase16=True)['django']}
        self.assertEqual(suites[label], ['artifacts.document_completion_test'])

    def test_advanced_ai_suite_is_complete_and_run_by_ci(self):
        label='phase16-advanced-ai'
        modules=suite_inventory.ADVANCED_AI_TESTS
        for public in (False,True):
            self.assertEqual(suite_inventory.load(public=public,phase16=True)['django'][label],modules)
        self.assertNotIn(label,suite_inventory.load()['django'])
        self.assertNotIn(label,suite_inventory.load(phase15=True)['django'])
        self.assertEqual(len(modules),len(set(modules)))
        for module in modules:
            self.assertTrue((common.ROOT/'backend'/(module.replace('.','/')+'.py')).is_file(),module)
        # Every knowledge test file must run in some suite, so a new one cannot be missed.
        plan=suite_inventory.load(public=True,phase16=True)
        listed={m for group in ('unit','django') for suite in plan[group].values() for m in suite}|set(suite_inventory.SHARED_COOLDOWN_TESTS)
        found={'knowledge.'+p.stem for pattern in ('test_*.py','*_test.py') for p in (common.ROOT/'backend/knowledge').glob(pattern)}
        self.assertEqual(found-listed,set())
        source=(common.ROOT/'scripts/operations/ci.py').read_text(encoding='utf-8')
        self.assertIn("suite('phase16-advanced-ai',backend+['manage.py','test',*suite_inventory.ADVANCED_AI_TESTS",source)
        self.assertIn("'manage.py','test',*suite_inventory.SHARED_COOLDOWN_TESTS",source)


if __name__ == '__main__':
    unittest.main()
