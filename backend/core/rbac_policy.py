"""R6 candidate policy; review flags deliberately block strict test decisions."""
ROLES = {'rag-admin': ['agent',
               'artifact.read',
               'artifact.write',
               'audit.read',
               'chat',
               'diagnostics.read',
               'engineering',
               'evaluation.read',
               'evaluation.write',
               'integration.read',
               'knowledge.read',
               'knowledge.write',
               'observability.export',
               'observability.read',
               'workflow'],
 'rag-ai-engineer': ['chat',
                     'knowledge.read',
                     'agent',
                     'engineering',
                     'evaluation.read',
                     'evaluation.write',
                     'observability.read',
                     'diagnostics.read'],
 'rag-auditor': ['evaluation.read', 'observability.read', 'diagnostics.read', 'audit.read'],
 'rag-content-creator': ['chat', 'artifact.read', 'artifact.write'],
 'rag-knowledge-manager': ['chat', 'knowledge.read', 'knowledge.write'],
 'rag-operator': ['observability.read', 'diagnostics.read', 'integration.read'],
 'rag-user': ['chat', 'knowledge.read'],
 'rag-workflow-designer': ['chat', 'knowledge.read', 'workflow']}
ROUTES = {'api/ai/capabilities/': {'methods': {'GET': 'authenticated'},
                          'review_required': [],
                          'target': 'ai_capabilities'},
 'api/ai/provider/': {'methods': {'GET': 'authenticated'}, 'review_required': [], 'target': 'provider_info'},
 'api/ai/providers/': {'methods': {'GET': 'authenticated'}, 'review_required': [], 'target': 'provider_catalog'},
 'api/artifacts/': {'methods': {'GET': 'artifact.read', 'POST': 'artifact.write'},
                    'review_required': ['job authorization context and referenced conversation/document '
                                        'permissions'],
                    'target': 'views.artifacts'},
 'api/artifacts/<int:pk>/': {'methods': {'DELETE': 'artifact.write',
                                         'GET': 'artifact.read',
                                         'PATCH': 'artifact.write'},
                             'review_required': [],
                             'target': 'views.artifact_detail'},
 'api/artifacts/<int:pk>/download/': {'methods': {'GET': 'artifact.read'},
                                      'review_required': [],
                                      'target': 'views.download_artifact'},
 'api/artifacts/<int:pk>/preview/': {'methods': {'GET': 'artifact.read'},
                                     'review_required': [],
                                     'target': 'views.preview_artifact'},
 'api/artifacts/<int:pk>/validate-project/': {'methods': {'GET': 'artifact.read', 'POST': 'artifact.write'},
                                              'review_required': ['job authorization context and referenced '
                                                                  'conversation/document permissions'],
                                              'target': 'project_validation_views.validate_zip_artifact'},
 'api/artifacts/characters/': {'methods': {'GET': 'artifact.read', 'POST': 'artifact.write'},
                               'review_required': ['job authorization context and referenced '
                                                   'conversation/document permissions'],
                               'target': 'character_profiles'},
 'api/artifacts/characters/<int:pk>/': {'methods': {'DELETE': 'artifact.write'},
                                        'review_required': [],
                                        'target': 'character_profile_detail'},
 'api/artifacts/jobs/': {'methods': {'GET': 'artifact.read', 'POST': 'artifact.write'},
                         'review_required': ['job authorization context and referenced conversation/document '
                                             'permissions'],
                         'target': 'job_views.generation_jobs'},
 'api/artifacts/jobs/<int:pk>/': {'methods': {'DELETE': 'artifact.write', 'GET': 'artifact.read'},
                                  'review_required': [],
                                  'target': 'job_views.generation_job_detail'},
 'api/artifacts/jobs/<int:pk>/remove-failed/': {'methods': {'DELETE': 'artifact.write'},
                                                'review_required': [],
                                                'target': 'job_views.remove_failed_generation_job'},
 'api/artifacts/jobs/failed/': {'methods': {'DELETE': 'artifact.write'},
                                'review_required': [],
                                'target': 'job_views.remove_all_failed_generation_jobs'},
 'api/auth/me/': {'methods': {'GET': 'authenticated'}, 'review_required': [], 'target': 'me'},
 'api/benchmarks/reliability/': {'methods': {'GET': 'authenticated'}, 'review_required': [],
                                 'target': 'reliability_reports'},
 'api/benchmarks/compare/': {'methods': {'POST': 'engineering'},
                             'review_required': ['provider and retrieval dependencies'],
                             'target': 'compare_frameworks'},
 'api/chat/agent-runs/': {'methods': {'GET': 'agent', 'POST': 'agent'},
                          'review_required': ['durable admission, approval and worker role context'],
                          'target': 'durable_views.runs'},
 'api/chat/agent-runs/<uuid:run_id>/': {'methods': {'DELETE': 'agent', 'GET': 'agent'},
                                        'review_required': ['durable admission, approval and worker role '
                                                            'context'],
                                        'target': 'durable_views.run_detail'},
 'api/chat/agent-runs/<uuid:run_id>/approvals/<uuid:approval_id>/': {'methods': {'POST': 'agent'},
                                                                     'review_required': ['durable admission, '
                                                                                         'approval and '
                                                                                         'worker role '
                                                                                         'context'],
                                                                     'target': 'durable_views.approval_decision'},
 'api/chat/agent-runs/<uuid:run_id>/cancel/': {'methods': {'POST': 'agent'},
                                               'review_required': ['durable admission, approval and worker '
                                                                   'role context'],
                                               'target': 'durable_views.run_cancel'},
 'api/chat/agent-runs/<uuid:run_id>/resume/': {'methods': {'POST': 'agent'},
                                               'review_required': ['durable admission, approval and worker '
                                                                   'role context'],
                                               'target': 'durable_views.run_resume'},
 'api/chat/ask-stream/': {'methods': {'POST': 'chat'},
                          'review_required': ['request mode, retrieval and tool dependency permissions'],
                          'target': 'views.ask_stream'},
 'api/chat/ask/': {'methods': {'POST': 'chat'},
                   'review_required': ['request mode, retrieval and tool dependency permissions'],
                   'target': 'views.ask'},
 'api/chat/conversations/': {'methods': {'GET': 'chat'},
                             'review_required': [],
                             'target': 'views.conversations'},
 'api/chat/conversations/<int:pk>/': {'methods': {'DELETE': 'chat', 'GET': 'chat'},
                                      'review_required': [],
                                      'target': 'views.conversation_detail'},
 'api/chat/conversations/<int:pk>/checkpoints/': {'methods': {'DELETE': 'chat', 'GET': 'chat'},
                                                  'review_required': [],
                                                  'target': 'views.graph_checkpoints'},
 'api/chat/folders/': {'methods': {'POST': 'chat'},
                       'review_required': [],
                       'target': 'organization_views.folders'},
 'api/chat/folders/<int:pk>/': {'methods': {'DELETE': 'chat', 'PATCH': 'chat'},
                                'review_required': [],
                                'target': 'organization_views.folder_detail'},
 'api/chat/memories/': {'methods': {'DELETE': 'chat', 'GET': 'chat', 'POST': 'chat'},
                        'review_required': [],
                        'target': 'memories'},
 'api/chat/memories/<int:pk>/': {'methods': {'DELETE': 'chat', 'PATCH': 'chat'},
                                 'review_required': [],
                                 'target': 'memory_detail'},
 'api/chat/organization/': {'methods': {'GET': 'chat'},
                            'review_required': [],
                            'target': 'organization_views.organization'},
 'api/chat/organization/conversations/<int:pk>/': {'methods': {'PATCH': 'chat'},
                                                   'review_required': [],
                                                   'target': 'organization_views.update_conversation'},
 'api/chat/organization/conversations/<int:pk>/title/': {'methods': {'POST': 'chat'},
                                                         'review_required': [],
                                                         'target': 'organization_views.title_suggestion'},
 'api/chat/organization/titles/': {'methods': {'PATCH': 'chat', 'POST': 'chat'},
                                   'review_required': [],
                                   'target': 'organization_views.bulk_titles'},
 'api/diagnostics/system-readiness/': {'methods': {'GET': 'diagnostics.read'},
                                       'review_required': [],
                                       'target': 'system_readiness'},
 'api/connectors/': {'methods': {'GET': 'knowledge.read', 'POST': 'knowledge.write'}, 'review_required': [], 'target': 'views.connections'},
 'api/connectors/<uuid:connection_id>/': {'methods': {'DELETE': 'knowledge.write', 'GET': 'knowledge.read', 'PUT': 'knowledge.write'}, 'review_required': [], 'target': 'views.connection_detail'},
 'api/connectors/<uuid:connection_id>/files/': {'methods': {'GET': 'knowledge.read'}, 'review_required': [], 'target': 'views.files'},
 'api/connectors/<uuid:connection_id>/stop/': {'methods': {'POST': 'knowledge.write'}, 'review_required': [], 'target': 'views.stop_sync'},
 'api/connectors/<uuid:connection_id>/sync/': {'methods': {'POST': 'knowledge.write'}, 'review_required': [], 'target': 'views.start_sync'},
 'api/evaluation/': {'methods': {'GET': 'evaluation.read'},
                     'review_required': [],
                     'target': 'evaluation_overview'},
 'api/evaluation/<int:pk>/': {'methods': {'GET': 'evaluation.read'},
                              'review_required': [],
                              'target': 'evaluation_detail'},
 'api/evaluation/quality/datasets/': {'methods': {},
                                      'review_required': ['confirm dynamic decorator methods and '
                                                          'job/evidence dependencies'],
                                      'target': 'quality_views.datasets'},
 'api/evaluation/quality/jobs/': {'methods': {},
                                  'review_required': ['confirm dynamic decorator methods and job/evidence '
                                                      'dependencies'],
                                  'target': 'quality_views.jobs'},
 'api/evaluation/quality/jobs/<uuid:job_id>/': {'methods': {},
                                                'review_required': ['confirm dynamic decorator methods and '
                                                                    'job/evidence dependencies'],
                                                'target': 'quality_views.job_detail'},
 'api/evaluation/quality/jobs/<uuid:job_id>/cancel/': {'methods': {},
                                                       'review_required': ['confirm dynamic decorator '
                                                                           'methods and job/evidence '
                                                                           'dependencies'],
                                                       'target': 'quality_views.job_cancel'},
 'api/evaluation/quality/review/<str:kind>/<uuid:run_id>/': {'methods': {},
                                                             'review_required': ['confirm dynamic decorator '
                                                                                 'methods and job/evidence '
                                                                                 'dependencies'],
                                                             'target': 'quality_views.execution_review'},
 'api/health/': {'methods': {'GET': 'public'}, 'review_required': [], 'target': 'health'},
 'api/health/live/': {'methods': {'GET': 'public'}, 'review_required': [], 'target': 'live'},
 'api/health/ready/': {'methods': {'GET': 'public'}, 'review_required': [], 'target': 'ready'},
 'api/knowledge/ai-metrics/': {'methods': {'GET': 'engineering'},
                               'review_required': [],
                               'target': 'metrics'},
 'api/knowledge/ai-search/': {'methods': {'POST': 'engineering'},
                               'review_required': [],
                               'target': 'search'},
 'api/knowledge/documents/': {'methods': {'GET': 'knowledge.read', 'POST': 'knowledge.write'},
                              'review_required': [],
                              'target': 'documents'},
 'api/knowledge/documents/<int:pk>/': {'methods': {'DELETE': 'knowledge.write', 'GET': 'knowledge.read'},
                                       'review_required': [],
                                       'target': 'document_detail'},
 'api/knowledge/documents/<int:pk>/passages/<int:chunk_id>/': {'methods': {'GET': 'knowledge.read'},
                                                               'review_required': [],
                                                               'target': 'passage'},
 'api/knowledge/documents/<int:pk>/passages/<int:chunk_id>/picture/': {'methods': {'GET': 'knowledge.read'},
                                                                       'review_required': [],
                                                                       'target': 'passage_picture'},
 'api/knowledge/reindex/': {'methods': {'GET': 'knowledge.read', 'POST': 'knowledge.write'},
                            'review_required': [],
                            'target': 'reindex'},
 'api/knowledge/research-lab/': {'methods': {'POST': 'engineering'},
                               'review_required': [],
                               'target': 'research_lab'},
 'api/knowledge/retrieval-comparison/': {'methods': {'POST': 'engineering'},
                                         'review_required': [],
                                         'target': 'retrieval_comparison'},
 'api/knowledge/search/': {'methods': {'POST': 'knowledge.read'},
                           'review_required': [],
                           'target': 'semantic_search'},
 'api/langflow/rag/': {'methods': {'POST': 'engineering'},
                       'review_required': ['flow operation and evidence dependencies'],
                       'target': 'run_rag_workflow'},
 'api/langflow/run/': {'methods': {'POST': 'engineering'},
                       'review_required': ['flow operation and evidence dependencies'],
                       'target': 'run_workflow'},
 'api/lifecycle/activities/': {'methods': {'GET': 'diagnostics.read'},
                               'review_required': ['mixed resource kinds and per-resource permissions'],
                               'target': 'views.activities'},
 'api/lifecycle/activities/<str:kind>/<str:ident>/': {'methods': {'GET': 'diagnostics.read'},
                                                      'review_required': ['mixed resource kinds and '
                                                                          'per-resource permissions'],
                                                      'target': 'views.detail'},
 'api/lifecycle/activities/<str:kind>/<str:ident>/timeline/': {'methods': {'GET': 'diagnostics.read'},
                                                               'review_required': ['mixed resource kinds and '
                                                                                   'per-resource '
                                                                                   'permissions'],
                                                               'target': 'views.timeline'},
 'api/lifecycle/capabilities/': {'methods': {'GET': 'diagnostics.read'},
                                 'review_required': ['mixed resource kinds and per-resource permissions'],
                                 'target': 'views.capabilities'},
 'api/lifecycle/diagnostics/': {'methods': {'GET': 'diagnostics.read'},
                                'review_required': ['mixed resource kinds and per-resource permissions'],
                                'target': 'views.diagnostics'},
 'api/lifecycle/summary/': {'methods': {'GET': 'diagnostics.read'},
                            'review_required': ['mixed resource kinds and per-resource permissions'],
                            'target': 'views.summary'},
 'api/observability/': {'methods': {'GET': 'observability.read'},
                        'review_required': [],
                        'target': 'overview'},
 'api/observability/<int:pk>/export/': {'methods': {'POST': 'observability.export'},
                                        'review_required': ['external trace export policy and owner '
                                                            'isolation'],
                                        'target': 'export_run'},
 'api/observability/<int:pk>/export/<str:provider>/': {'methods': {'POST': 'observability.export'},
                                                       'review_required': ['external trace export policy and '
                                                                           'owner isolation'],
                                                       'target': 'export_run'},
 'api/observability/agent-evaluation/': {'methods': {'GET': 'observability.read'},
                                         'review_required': [],
                                         'target': 'agent_evaluation'},
 'api/observability/agents/': {'methods': {'GET': 'observability.read'},
                               'review_required': [],
                               'target': 'agents'},
 'api/quality-provenance/capabilities/': {'methods': {'GET': 'audit.read'},
                                          'review_required': ['mixed resource kinds and per-resource '
                                                              'permissions'],
                                          'target': 'v.capabilities'},
 'api/quality-provenance/comparison/': {'methods': {'GET': 'audit.read'},
                                        'review_required': ['mixed resource kinds and per-resource '
                                                            'permissions'],
                                        'target': 'v.comparison'},
 'api/quality-provenance/evaluations/': {'methods': {'GET': 'audit.read'},
                                         'review_required': ['mixed resource kinds and per-resource '
                                                             'permissions'],
                                         'target': 'v.evaluations'},
 'api/quality-provenance/summary/': {'methods': {'GET': 'audit.read'},
                                     'review_required': ['mixed resource kinds and per-resource permissions'],
                                     'target': 'v.summary'},
 'api/quality-provenance/workflows/<uuid:ident>/': {'methods': {'GET': 'audit.read'},
                                                    'review_required': ['mixed resource kinds and '
                                                                        'per-resource permissions'],
                                                    'target': 'v.workflow'},
 'api/quality-provenance/workflows/<uuid:ident>/artifact/': {'methods': {'GET': 'audit.read'},
                                                             'review_required': ['mixed resource kinds and '
                                                                                 'per-resource permissions'],
                                                             'target': 'v.workflow'},
 'api/quality-provenance/workflows/<uuid:ident>/evidence/': {'methods': {'GET': 'audit.read'},
                                                             'review_required': ['mixed resource kinds and '
                                                                                 'per-resource permissions'],
                                                             'target': 'v.workflow'},
 'api/workflows/definitions/': {'methods': {'GET': 'workflow', 'POST': 'workflow'},
                                'review_required': ['compiled operation dependencies, approval and worker '
                                                    'authorization; artifact access'],
                                'target': 'views.definitions'},
 'api/workflows/definitions/<uuid:workflow_id>/versions/': {'methods': {'GET': 'workflow',
                                                                        'POST': 'workflow'},
                                                            'review_required': ['compiled operation '
                                                                                'dependencies, approval and '
                                                                                'worker authorization; '
                                                                                'artifact access'],
                                                            'target': 'views.versions'},
 'api/workflows/definitions/<uuid:workflow_id>/versions/<int:number>/publish/': {'methods': {'POST': 'workflow'},
                                                                                 'review_required': ['compiled '
                                                                                                     'operation '
                                                                                                     'dependencies, '
                                                                                                     'approval '
                                                                                                     'and '
                                                                                                     'worker '
                                                                                                     'authorization; '
                                                                                                     'artifact '
                                                                                                     'access'],
                                                                                 'target': 'views.publish'},
 'api/workflows/tools/': {'methods': {'GET': 'authenticated'},
  'review_required': ['tool allowlist, approver and owner checks in enterprise_workflows.tool_requests'],
  'target': 'tool_views.tools'},
 'api/workflows/tools/requests/': {'methods': {'POST': 'authenticated'},
  'review_required': ['tool allowlist, approver and owner checks in enterprise_workflows.tool_requests'],
  'target': 'tool_views.requests'},
 'api/workflows/tools/requests/<uuid:request_id>/': {'methods': {'DELETE': 'authenticated'},
  'review_required': ['tool allowlist, approver and owner checks in enterprise_workflows.tool_requests'],
  'target': 'tool_views.detail'},
 'api/workflows/tools/requests/<uuid:request_id>/decision/': {'methods': {'POST': 'authenticated'},
  'review_required': ['tool allowlist, approver and owner checks in enterprise_workflows.tool_requests'],
  'target': 'tool_views.decision'},
 'api/workflows/tools/requests/<uuid:request_id>/reconcile/': {'methods': {'POST': 'authenticated'},
  'review_required': ['tool allowlist, approver and owner checks in enterprise_workflows.tool_requests'],
  'target': 'tool_views.reconcile'},
 'api/workflows/runs/': {'methods': {'GET': 'workflow', 'POST': 'workflow'},
                         'review_required': ['compiled operation dependencies, approval and worker '
                                             'authorization; artifact access'],
                         'target': 'views.runs'},
 'api/workflows/runs/<uuid:run_id>/': {'methods': {'DELETE': 'workflow', 'GET': 'workflow'},
                                       'review_required': ['compiled operation dependencies, approval and '
                                                           'worker authorization; artifact access'],
                                       'target': 'views.detail'},
 'api/workflows/runs/<uuid:run_id>/approvals/<uuid:approval_id>/': {'methods': {'POST': 'workflow'},
                                                                    'review_required': ['compiled operation '
                                                                                        'dependencies, '
                                                                                        'approval and worker '
                                                                                        'authorization; '
                                                                                        'artifact access'],
                                                                    'target': 'views.approval'},
 'api/workflows/runs/<uuid:run_id>/artifact/': {'methods': {'GET': 'workflow'},
                                                'review_required': ['compiled operation dependencies, '
                                                                    'approval and worker authorization; '
                                                                    'artifact access'],
                                                'target': 'views.artifact_download'},
 'api/workflows/runs/<uuid:run_id>/cancel/': {'methods': {'POST': 'workflow'},
                                              'review_required': ['compiled operation dependencies, approval '
                                                                  'and worker authorization; artifact '
                                                                  'access'],
                                              'target': 'views.cancel_run'}}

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
    if row['review_required']:
        return False, 'context_review_required'
    return True, 'allowed'


WORKFLOW_STEPS = {
    'retrieve': {'knowledge.read'}, 'approve': {'workflow'},
    'synthesize': {'chat'}, 'evaluate': {'evaluation.write'},
    'tool': {'agent', 'knowledge.read'}, 'artifact': {'artifact.write'},
}


def workflow_requirements(operations):
    required = {'workflow'}
    for operation in operations:
        if operation not in WORKFLOW_STEPS:
            raise ValueError('Unclassified workflow operation.')
        required.update(WORKFLOW_STEPS[operation])
    return frozenset(required)
