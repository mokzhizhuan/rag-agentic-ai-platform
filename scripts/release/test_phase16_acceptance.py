"""Phase 16 regression plan contracts; no live services required."""

import unittest
from unittest.mock import patch
import io
import json

import common
import docker_validation as helper
import phase13_plan


class Phase16RegressionTests(unittest.TestCase):

    def test_phase16_extends_phase15(self):
        old = phase13_plan.load(phase15=True)
        new = phase13_plan.load(phase16=True)

        self.assertEqual(
            set(new['django']) - set(old['django']),
            {'phase16-capabilities', 'phase16-unified-execution', 'phase16-enterprise-workflows',
             'phase16-cross-surface', 'phase16-document-completion'},
        )

        for label, modules in old['django'].items():
            self.assertEqual(new['django'][label], modules)

        for group in ('backend', 'unit'):
            self.assertEqual(old[group], new[group])
        self.assertEqual(new['frontend_groups'], old['frontend_groups'] + [phase13_plan.PHASE169_FRONTEND, phase13_plan.PHASE1610_FRONTEND, phase13_plan.PHASE1611Q_FRONTEND])
        self.assertTrue((common.ROOT / 'frontend/tsconfig.phase169-test.json').is_file())
        self.assertTrue((common.ROOT / 'frontend/tests/phase169.test.cjs').is_file())
        self.assertTrue((common.ROOT / 'frontend/tsconfig.phase1610-test.json').is_file())
        self.assertTrue((common.ROOT / 'frontend/tests/phase1610.test.cjs').is_file())
        self.assertTrue((common.ROOT / 'frontend/tsconfig.phase1611q-test.json').is_file())
        self.assertTrue((common.ROOT / 'frontend/tests/phase1611q.test.cjs').is_file())
        self.assertIn('phase13_plan.PHASE1611Q_FRONTEND', (common.ROOT / 'scripts/phase13/ci.py').read_text(encoding='utf-8'))
        self.assertIn('phase13_plan.PHASE1610_FRONTEND', (common.ROOT / 'scripts/phase13/ci.py').read_text(encoding='utf-8'))
        self.assertIn('phase13_plan.PHASE169_FRONTEND', (common.ROOT / 'scripts/phase13/ci.py').read_text(encoding='utf-8'))

    def test_exact_capability_modules(self):
        plan = phase13_plan.load(phase16=True)

        self.assertEqual(
            plan['django']['phase16-capabilities'],
            [
                'ai_frameworks.capabilities_test',
                'core.capability_api_test',
            ],
        )

        for module in plan['django']['phase16-capabilities']:
            path = common.ROOT / 'backend' / (
                module.replace('.', '/') + '.py'
            )
            self.assertTrue(path.is_file())

    def test_older_plans_do_not_include_phase16(self):
        for plan in (
            phase13_plan.load(),
            phase13_plan.load(phase15=True),
        ):
            self.assertNotIn(
                'phase16-capabilities', plan['django']
            )

    def test_public_plan_excludes_only_private_fixture(self):
        local = phase13_plan.load(phase16=True)

        local['django']['historical-evaluation'].remove(
            phase13_plan.PRIVATE_MODULE
        )

        self.assertEqual(
            phase13_plan.load(public=True, phase16=True),
            local,
        )

    def test_phase16_preserves_six_idle_guards(self):
        previous = helper.plan(phase15=True)
        current = helper.plan(phase16=True)

        self.assertEqual(current['idle_count'], 6)
        self.assertEqual(current['idle'], previous['idle'])
        self.assertEqual(current['sql'], previous['sql'])

        compile(current['idle'], '<idle>', 'exec')

    def test_phase16_helper_contains_capability_suite(self):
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

    def test_hosted_ci_contains_phase16_suite(self):
        path = common.ROOT / 'scripts/phase13/ci.py'
        source = path.read_text(encoding='utf-8')

        self.assertIn("suite('phase16-capabilities'", source)
        self.assertIn('ai_frameworks.capabilities_test', source)
        self.assertIn('core.capability_api_test', source)
        self.assertIn("suite('phase15-quality'", source)
        self.assertIn("suite('phase14-workflows'", source)

    def test_phase16_branch_and_schema_selection(self):
        path = common.ROOT / 'scripts/release/regression.ps1'
        source = path.read_text(encoding='utf-8')

        self.assertIn(phase13_plan.PHASE16_BRANCH, source)
        self.assertIn('phase16-regression-v1', source)
        self.assertIn('plan-phase16', source)

    def test_candidate_guard_recognizes_phase16(self):
        path = common.ROOT / 'scripts/release/common.ps1'
        source = path.read_text(encoding='utf-8')

        self.assertIn(phase13_plan.PHASE16_BRANCH, source)


    def test_unified_execution_suite_registered(self):
        modules = [
            'ai_frameworks.unified_execution_test',
            'ai_frameworks.unified_database_test',
        ]

        plan = phase13_plan.load(phase16=True)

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
            phase13_plan.load(),
            phase13_plan.load(phase15=True),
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
            common.ROOT / 'scripts/phase13/ci.py'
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
            plan = phase13_plan.load(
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
            phase13_plan.load(),
            phase13_plan.load(phase15=True),
        ):
            self.assertNotIn(label, earlier['django'])

        helper_plan = helper.plan(phase16=True)

        suites = {
            row['label']: row['modules']
            for row in helper_plan['django']
        }

        self.assertEqual(suites[label], modules)

        source = (
            common.ROOT / 'scripts/phase13/ci.py'
        ).read_text(encoding='utf-8')

        self.assertIn(
            "suite('phase16-enterprise-workflows'",
            source,
        )

        for module in modules:
            self.assertIn(module, source)


    def test_phase1611_cross_surface_registered(self):
        label='phase16-cross-surface'
        for public in (False,True):
            self.assertEqual(phase13_plan.load(public=public,phase16=True)['django'][label],['core.phase1611_integration_test'])
        self.assertNotIn(label,phase13_plan.load()['django'])
        source=(common.ROOT/'scripts/phase13/ci.py').read_text(encoding='utf-8')
        self.assertIn("suite('phase16-cross-surface'",source)
        self.assertTrue((common.ROOT/'backend/core/phase1611_integration_test.py').is_file())
        label='phase16-document-completion'
        for public in (False,True):
            self.assertEqual(phase13_plan.load(public=public,phase16=True)['django'][label],['artifacts.phase1611m_test'])
        self.assertNotIn(label,phase13_plan.load()['django'])
        self.assertNotIn(label,phase13_plan.load(phase15=True)['django'])
        self.assertIn("suite('phase16-document-completion'",source)
        self.assertTrue((common.ROOT/'backend/artifacts/phase1611m_test.py').is_file())
        suites={row['label']:row['modules'] for row in helper.plan(phase16=True)['django']}
        self.assertEqual(suites[label], ['artifacts.phase1611m_test'])


if __name__ == '__main__':
    unittest.main()
