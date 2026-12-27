"""Explicit Phase 13 suite inventory; the Phase 11 plan remains unchanged."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRANCH = 'phase13-production-ai-engineering'
PHASE15_BRANCH = 'phase15-ai-evaluation-quality'
PHASE16_BRANCH = 'phase16-unified-ai-platform'
PRIVATE_MODULE = 'ai_frameworks.evaluation.import_evaluation_v2_test'
WORKSPACE_CONTRACT_TESTS = ['workspace-contracts', '/tmp/workspace-contracts', ['workspace-contracts.test.cjs']]
REQUEST_POLLING_TESTS = ['request-polling', '/tmp/request-polling-contracts', ['request-polling.test.cjs']]
CONNECTION_TESTS = ['connection', '/tmp/connection-contracts', ['connection.test.cjs']]
DASHBOARD_TESTS = ['dashboard', '/tmp/dashboard-contracts', ['dashboard.test.cjs']]
WORKFLOW_CONTRACT_TESTS = ['workflow-contracts', '/tmp/workflow-contracts', ['workflow-contracts.test.cjs']]
FIXTURE = '/tmp/phase10-9-7E-8I-integrated-bundle-v2.json'

# RAG workspace batches 1-12, plus the shared retrieval security checks.
ADVANCED_AI_TESTS = [
    'knowledge.ai_observability_integration_test',
    'knowledge.answer_access_test',
    'knowledge.answer_planner_test',
    'knowledge.case_review_test',
    'knowledge.judge_comparison_test',
    'knowledge.evidence_routing_test',
    'knowledge.trial_findings_test',
    'artifacts.trial_findings_test',
    'knowledge.compact_route_test',
    'core.latency_parts_test',
    'core.list_queries_test',
    'knowledge.score_answers_test',
    'knowledge.evidence_time_test',
    'knowledge.shared_work_test',
    'knowledge.ai_search_api_test',
    'knowledge.document_layout_test',
    'knowledge.embedding_cache_test',
    'knowledge.governance_integration_test',
    'knowledge.graph_store_integration_test',
    'knowledge.layout_answers_integration_test',
    'knowledge.ml_search_integration_test',
    'knowledge.model_router_integration_test',
    'knowledge.production_benchmark_integration_test',
    'knowledge.research_integration_test',
    'knowledge.route_reliability_integration_test',
    'chat.provider_retry_test',
    'chat.memory_test',
    'enterprise_workflows.tool_requests_test',
    'chat.research_execution_test',
    'connectors.connectors_test',
    'core.owner_isolation_test',
    'knowledge.evidence_judge_test',
    'core.access_enforcement_test',
    'core.trace_integration_test',
    'core.check_restore_test',
    'knowledge.reliability_integration_test',
    'knowledge.reliability_review_test',
    'knowledge.retrieval_security_test',
    'knowledge.test_adaptive_agent',
    'knowledge.test_advanced_search',
    'knowledge.test_benchmark_cases',
    'knowledge.test_conflicts',
    'knowledge.test_embedding_upgrade',
    'knowledge.test_entailment',
    'knowledge.test_entity_extraction',
    'knowledge.test_evaluation_dashboard',
    'knowledge.test_evaluation_stats',
    'knowledge.test_evidence_graph',
    'knowledge.test_governance',
    'knowledge.test_lab_service',
    'knowledge.test_ml_retrieval',
    'knowledge.test_model_router',
    'knowledge.test_passage_diversity',
    'knowledge.test_query_planner',
    'knowledge.test_research_agent',
    'knowledge.test_workflow_gateway',
    'knowledge.transfer_bounds_test',
]

# Needs a real Redis, so CI starts the cache service for it.
SHARED_COOLDOWN_TESTS = ['knowledge.route_health_redis_test']


def load(public=False, phase15=False, phase16=False):
    plan = json.loads((ROOT / 'scripts/operations/regression-plan.json').read_text(encoding='utf-8'))
    if public:
        # Explicitly exclude only the privately held fixture module, never skip it silently.
        plan['django']['historical-evaluation'].remove(PRIVATE_MODULE)
    if phase15 or phase16:
        plan['django']['phase14-workflows'] = [
            'enterprise_workflows.validation_test', 'enterprise_workflows.integration_test',
            'knowledge.answer_grounding_test']
        plan['django']['phase15-quality'] = [
            'ai_frameworks.evaluation.quality_contract_test',
            'ai_frameworks.evaluation.grounded_capture_test',
            'ai_frameworks.evaluation.graph_flow_grounding_test',
            'ai_frameworks.evaluation.question_intent_test',
            'ai_frameworks.evaluation.quality_integration_test']
    if phase16:
        plan['django']['phase16-capabilities'] = [
            'ai_frameworks.capabilities_test',
            'core.capability_api_test',
            'core.provider_catalog_test']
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
        plan['django']['phase16-cross-surface'] = ['core.cross_surface_integration_test']
        plan['django']['phase16-document-completion'] = ['artifacts.document_completion_test']
        plan['django']['phase16-advanced-ai'] = list(ADVANCED_AI_TESTS)
    if phase16:
        plan['frontend_groups'].extend([WORKSPACE_CONTRACT_TESTS, REQUEST_POLLING_TESTS, WORKFLOW_CONTRACT_TESTS, CONNECTION_TESTS, DASHBOARD_TESTS])
    return plan
