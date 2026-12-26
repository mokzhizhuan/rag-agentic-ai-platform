from django.urls import include, path
from core.operational_health import live, ready
from core.views import health, me, provider_catalog, provider_info
from core.integration_views import system_readiness
from core.capability_views import ai_capabilities

from knowledge.views import documents, document_detail, passage, passage_picture, reindex, semantic_search
from knowledge.lab_views import research_lab
from knowledge import ai_views
from knowledge.comparison_views import retrieval_comparison
urlpatterns = [
    path('api/health/', health),
    path('api/workflows/', include('enterprise_workflows.urls')),
    path('api/connectors/', include('connectors.urls')),
    path('api/lifecycle/', include('core.lifecycle_urls')),
    path('api/quality-provenance/', include('core.quality_provenance_urls')),
    path('api/health/live/', live),
    path('api/health/ready/', ready),
    path('api/diagnostics/system-readiness/', system_readiness),
    path('api/auth/me/', me),
    path('api/ai/provider/', provider_info),
    path('api/ai/providers/', provider_catalog),
    path('api/ai/capabilities/', ai_capabilities),
    path('api/knowledge/documents/', documents),
    path('api/knowledge/documents/<int:pk>/', document_detail),
    path('api/knowledge/documents/<int:pk>/passages/<int:chunk_id>/', passage),
    path('api/knowledge/documents/<int:pk>/passages/<int:chunk_id>/picture/', passage_picture),
    path('api/knowledge/reindex/', reindex),
    path('api/knowledge/search/', semantic_search),
    path('api/knowledge/research-lab/', research_lab),
    path('api/knowledge/ai-search/', ai_views.search),
    path('api/knowledge/ai-metrics/', ai_views.metrics),
    path('api/knowledge/retrieval-comparison/', retrieval_comparison),
    
]

from chat.views import conversations, conversation_detail, ask , memories, memory_detail
urlpatterns += [
    path('api/chat/', include("chat.urls")),
    path('api/chat/conversations/', conversations),
    path('api/chat/conversations/<int:pk>/', conversation_detail),
    path('api/chat/ask/', ask),
    path("api/chat/memories/", memories),
    path("api/chat/memories/<int:pk>/", memory_detail),
    path("api/artifacts/", include("artifacts.urls")),
    path(
        "api/benchmarks/",
        include("ai_frameworks.benchmarks.urls"),
    ),
    path(
        "api/evaluation/",
        include("ai_frameworks.evaluation.urls"),
    ),
    path(
        "api/langflow/",
        include("ai_frameworks.langflow.urls"),
    ),
]

urlpatterns += [path("api/observability/", include("ai_frameworks.observability.urls"))]

# Candidate policy adapter retains existing DRF permissions.
from core.rbac import install_candidate_permissions
install_candidate_permissions(urlpatterns)
