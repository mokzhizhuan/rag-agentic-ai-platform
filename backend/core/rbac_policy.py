"""Which capability each API route needs, and which capabilities each role has.

The base role for people is rag-user: everything a person does with their own content. The other roles add
measuring, operating and auditing. No role opens another person's content; each view checks the owner as well.
"""
_PERSONAL = ['chat', 'knowledge.read', 'knowledge.write', 'artifact.read', 'artifact.write', 'workflow', 'agent']
ROLES = {
    'rag-user': _PERSONAL,
    'rag-admin': [*_PERSONAL, 'engineering', 'evaluation.read', 'evaluation.write', 'observability.read', 'observability.export',
                  'diagnostics.read', 'integration.read', 'audit.read'],
    'rag-ai-engineer': ['chat', 'knowledge.read', 'agent', 'engineering', 'evaluation.read', 'evaluation.write', 'observability.read', 'diagnostics.read'],
    'rag-auditor': ['evaluation.read', 'observability.read', 'diagnostics.read', 'audit.read'],
    'rag-content-creator': ['chat', 'artifact.read', 'artifact.write'],
    'rag-knowledge-manager': ['chat', 'knowledge.read', 'knowledge.write'],
    'rag-operator': ['observability.read', 'diagnostics.read', 'integration.read'],
    'rag-workflow-designer': ['chat', 'knowledge.read', 'workflow'],
}
# 'public' needs no sign-in, 'authenticated' any signed-in person. Everything not listed is refused.
ROUTES = {route: {'methods': methods} for route, methods in {
    'api/ai/capabilities/': {'GET': 'authenticated'},
    'api/ai/provider/': {'GET': 'authenticated'},
    'api/ai/providers/': {'GET': 'authenticated'},
    'api/artifacts/': {'GET': 'artifact.read', 'POST': 'artifact.write'},
    'api/artifacts/<int:pk>/': {'DELETE': 'artifact.write', 'GET': 'artifact.read', 'PATCH': 'artifact.write'},
    'api/artifacts/<int:pk>/download/': {'GET': 'artifact.read'},
    'api/artifacts/<int:pk>/preview/': {'GET': 'artifact.read'},
    'api/artifacts/<int:pk>/validate-project/': {'GET': 'artifact.read', 'POST': 'artifact.write'},
    'api/artifacts/characters/': {'GET': 'artifact.read', 'POST': 'artifact.write'},
    'api/artifacts/characters/<int:pk>/': {'DELETE': 'artifact.write'},
    'api/artifacts/jobs/': {'GET': 'artifact.read', 'POST': 'artifact.write'},
    'api/artifacts/jobs/<int:pk>/': {'DELETE': 'artifact.write', 'GET': 'artifact.read'},
    'api/artifacts/jobs/<int:pk>/remove-failed/': {'DELETE': 'artifact.write'},
    'api/artifacts/jobs/failed/': {'DELETE': 'artifact.write'},
    'api/auth/me/': {'GET': 'authenticated'},
    'api/benchmarks/reliability/': {'GET': 'authenticated'},
    'api/benchmarks/compare/': {'POST': 'engineering'},
    'api/chat/agent-runs/': {'GET': 'agent', 'POST': 'agent'},
    'api/chat/agent-runs/<uuid:run_id>/': {'DELETE': 'agent', 'GET': 'agent'},
    'api/chat/agent-runs/<uuid:run_id>/approvals/<uuid:approval_id>/': {'POST': 'agent'},
    'api/chat/agent-runs/<uuid:run_id>/cancel/': {'POST': 'agent'},
    'api/chat/agent-runs/<uuid:run_id>/resume/': {'POST': 'agent'},
    'api/chat/ask-stream/': {'POST': 'chat'},
    'api/chat/ask/': {'POST': 'knowledge.read'},
    'api/chat/conversations/': {'GET': 'chat'},
    'api/chat/conversations/<int:pk>/': {'DELETE': 'chat', 'GET': 'chat'},
    'api/chat/conversations/<int:pk>/checkpoints/': {'DELETE': 'chat', 'GET': 'chat'},
    'api/chat/folders/': {'POST': 'chat'},
    'api/chat/folders/<int:pk>/': {'DELETE': 'chat', 'PATCH': 'chat'},
    'api/chat/memories/': {'DELETE': 'chat', 'GET': 'chat', 'POST': 'chat'},
    'api/chat/memories/<int:pk>/': {'DELETE': 'chat', 'PATCH': 'chat'},
    'api/chat/organization/': {'GET': 'chat'},
    'api/chat/organization/conversations/<int:pk>/': {'PATCH': 'chat'},
    'api/chat/organization/conversations/<int:pk>/title/': {'POST': 'chat'},
    'api/chat/organization/titles/': {'PATCH': 'chat', 'POST': 'chat'},
    'api/diagnostics/system-readiness/': {'GET': 'diagnostics.read'},
    'api/connectors/': {'GET': 'knowledge.read', 'POST': 'knowledge.write'},
    'api/connectors/<uuid:connection_id>/': {'DELETE': 'knowledge.write', 'GET': 'knowledge.read', 'PUT': 'knowledge.write'},
    'api/connectors/<uuid:connection_id>/files/': {'GET': 'knowledge.read'},
    'api/connectors/<uuid:connection_id>/stop/': {'POST': 'knowledge.write'},
    'api/connectors/<uuid:connection_id>/sync/': {'POST': 'knowledge.write'},
    'api/evaluation/': {'GET': 'evaluation.read'},
    'api/evaluation/<int:pk>/': {'GET': 'evaluation.read'},
    'api/evaluation/quality/datasets/': {'GET': 'evaluation.read', 'POST': 'evaluation.write'},
    'api/evaluation/quality/jobs/': {'GET': 'evaluation.read', 'POST': 'evaluation.write'},
    'api/evaluation/quality/jobs/<uuid:job_id>/': {'GET': 'evaluation.read', 'DELETE': 'evaluation.write'},
    'api/evaluation/quality/jobs/<uuid:job_id>/cancel/': {'POST': 'evaluation.write'},
    'api/evaluation/quality/review/<str:kind>/<uuid:run_id>/': {'GET': 'evaluation.read'},
    'api/health/': {'GET': 'public'},
    'api/health/live/': {'GET': 'public'},
    'api/health/ready/': {'GET': 'public'},
    'api/knowledge/ai-metrics/': {'GET': 'engineering'},
    'api/knowledge/ai-search/': {'POST': 'engineering'},
    'api/knowledge/documents/': {'GET': 'knowledge.read', 'POST': 'knowledge.write'},
    'api/knowledge/documents/<int:pk>/': {'DELETE': 'knowledge.write', 'GET': 'knowledge.read'},
    'api/knowledge/documents/<int:pk>/passages/<int:chunk_id>/': {'GET': 'knowledge.read'},
    'api/knowledge/documents/<int:pk>/passages/<int:chunk_id>/picture/': {'GET': 'knowledge.read'},
    'api/knowledge/reindex/': {'GET': 'knowledge.read', 'POST': 'knowledge.write'},
    'api/knowledge/research-lab/': {'POST': 'engineering'},
    'api/knowledge/retrieval-comparison/': {'POST': 'engineering'},
    'api/knowledge/search/': {'POST': 'knowledge.read'},
    'api/langflow/rag/': {'POST': 'engineering'},
    'api/langflow/run/': {'POST': 'engineering'},
    'api/lifecycle/activities/': {'GET': 'diagnostics.read'},
    'api/lifecycle/activities/<str:kind>/<str:ident>/': {'GET': 'diagnostics.read'},
    'api/lifecycle/activities/<str:kind>/<str:ident>/timeline/': {'GET': 'diagnostics.read'},
    'api/lifecycle/capabilities/': {'GET': 'diagnostics.read'},
    'api/lifecycle/diagnostics/': {'GET': 'diagnostics.read'},
    'api/lifecycle/summary/': {'GET': 'diagnostics.read'},
    'api/observability/': {'GET': 'observability.read'},
    'api/observability/<int:pk>/export/': {'POST': 'observability.export'},
    'api/observability/<int:pk>/export/<str:provider>/': {'POST': 'observability.export'},
    'api/observability/agent-evaluation/': {'GET': 'observability.read'},
    'api/observability/agents/': {'GET': 'observability.read'},
    'api/quality-provenance/capabilities/': {'GET': 'audit.read'},
    'api/quality-provenance/comparison/': {'GET': 'audit.read'},
    'api/quality-provenance/evaluations/': {'GET': 'audit.read'},
    'api/quality-provenance/summary/': {'GET': 'audit.read'},
    'api/quality-provenance/workflows/<uuid:ident>/': {'GET': 'audit.read'},
    'api/quality-provenance/workflows/<uuid:ident>/artifact/': {'GET': 'audit.read'},
    'api/quality-provenance/workflows/<uuid:ident>/evidence/': {'GET': 'audit.read'},
    'api/workflows/definitions/': {'GET': 'workflow', 'POST': 'workflow'},
    'api/workflows/definitions/<uuid:workflow_id>/versions/': {'GET': 'workflow', 'POST': 'workflow'},
    'api/workflows/definitions/<uuid:workflow_id>/versions/<int:number>/publish/': {'POST': 'workflow'},
    'api/workflows/tools/': {'GET': 'authenticated'},
    'api/workflows/tools/requests/': {'POST': 'authenticated'},
    'api/workflows/tools/requests/<uuid:request_id>/': {'DELETE': 'authenticated'},
    'api/workflows/tools/requests/<uuid:request_id>/decision/': {'POST': 'authenticated'},
    'api/workflows/tools/requests/<uuid:request_id>/reconcile/': {'POST': 'authenticated'},
    'api/workflows/runs/': {'GET': 'workflow', 'POST': 'workflow'},
    'api/workflows/runs/<uuid:run_id>/': {'DELETE': 'workflow', 'GET': 'workflow'},
    'api/workflows/runs/<uuid:run_id>/approvals/<uuid:approval_id>/': {'POST': 'workflow'},
    'api/workflows/runs/<uuid:run_id>/artifact/': {'GET': 'workflow'},
    'api/workflows/runs/<uuid:run_id>/cancel/': {'POST': 'workflow'},
}.items()}


def capabilities(roles):
    if not isinstance(roles, (list, tuple, set, frozenset)):
        return frozenset()
    return frozenset(c for r in roles if isinstance(r, str) for c in ROLES.get(r, ()))


def decision(route, method, authenticated, roles):
    method = 'GET' if method == 'HEAD' else method
    row = ROUTES.get(route)
    if not row or method not in row['methods']:
        return False, 'unclassified'
    required = row['methods'][method]
    if required == 'public':
        return True, 'public'
    if not authenticated:
        return False, 'authentication_required'
    if required != 'authenticated' and required not in capabilities(roles):
        return False, 'capability_required'
    return True, 'allowed'


WORKFLOW_STEPS = {
    'retrieve': {'knowledge.read'}, 'approve': {'workflow'}, 'evaluate': {'workflow'},  # The check of the run's own answer.
    'synthesize': {'chat'}, 'tool': {'agent', 'knowledge.read'}, 'artifact': {'artifact.write'},
}


def workflow_requirements(operations):
    required = {'workflow'}
    for operation in operations:
        if operation not in WORKFLOW_STEPS:
            raise ValueError('Unclassified workflow operation.')
        required.update(WORKFLOW_STEPS[operation])
    return frozenset(required)
