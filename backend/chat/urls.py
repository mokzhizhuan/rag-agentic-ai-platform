from django.urls import path
from . import views, durable_views, organization_views
urlpatterns = [
    path('organization/', organization_views.organization),
    path('organization/titles/', organization_views.bulk_titles),
    path('organization/conversations/<int:pk>/title/', organization_views.title_suggestion),
    path('organization/conversations/<int:pk>/', organization_views.update_conversation),
    path('folders/', organization_views.folders),
    path('folders/<int:pk>/', organization_views.folder_detail),
    path("agent-runs/", durable_views.runs),
    path("agent-runs/<uuid:run_id>/", durable_views.run_detail),
    path("agent-runs/<uuid:run_id>/cancel/", durable_views.run_cancel),
    path("agent-runs/<uuid:run_id>/resume/", durable_views.run_resume),
    path("agent-runs/<uuid:run_id>/approvals/<uuid:approval_id>/", durable_views.approval_decision),
    path('conversations/', views.conversations),
    path('conversations/<int:pk>/', views.conversation_detail),
    path('conversations/<int:pk>/checkpoints/', views.graph_checkpoints),
    path('ask/', views.ask),
    path('ask-stream/', views.ask_stream),
]
