"""Explicit Phase 13 suite inventory; the Phase 11 plan remains unchanged."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRANCH = 'phase13-production-ai-engineering'
PHASE15_BRANCH = 'phase15-ai-evaluation-quality'
PHASE16_BRANCH = 'phase16-unified-ai-platform'
PRIVATE_MODULE = 'ai_frameworks.evaluation.import_evaluation_v2_test'
PHASE169_FRONTEND = ['phase169', '/tmp/phase169-contracts', ['phase169.test.cjs']]
PHASE1610_FRONTEND = ['phase1610', '/tmp/phase1610-contracts', ['phase1610.test.cjs']]
PHASE1611Q_FRONTEND = ['phase1611q', '/tmp/phase1611q-contracts', ['phase1611q.test.cjs']]
FIXTURE = '/tmp/phase10-9-7E-8I-integrated-bundle-v2.json'


def load(public=False, phase15=False, phase16=False):
    plan = json.loads((ROOT / 'scripts/phase13/regression-plan.json').read_text(encoding='utf-8'))
    if public:
        # Explicitly exclude only the privately held fixture module, never skip it silently.
        plan['django']['historical-evaluation'].remove(PRIVATE_MODULE)
    if phase15 or phase16:
        plan['django']['phase14-workflows'] = [
            'enterprise_workflows.validation_test', 'enterprise_workflows.integration_test',
            'knowledge.phase14_grounding_test']
        plan['django']['phase15-quality'] = [
            'ai_frameworks.evaluation.quality_contract_test',
            'ai_frameworks.evaluation.grounded_capture_test',
            'ai_frameworks.evaluation.graph_flow_grounding_test',
            'ai_frameworks.evaluation.question_intent_test',
            'ai_frameworks.evaluation.quality_integration_test']
    if phase16:
        plan['django']['phase16-capabilities'] = [
            'ai_frameworks.capabilities_test',
            'core.capability_api_test']
    if phase16:
        plan['django']['phase16-unified-execution'] = [
            'ai_frameworks.unified_execution_test',
            'ai_frameworks.unified_database_test']
    if phase16:
        plan['django']['phase16-enterprise-workflows'] = [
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
    if phase16:
        plan['django']['phase16-cross-surface'] = ['core.phase1611_integration_test']
        plan['django']['phase16-document-completion'] = ['artifacts.phase1611m_test']
    if phase16:
        plan['frontend_groups'].extend([PHASE169_FRONTEND, PHASE1610_FRONTEND, PHASE1611Q_FRONTEND])
    return plan
