from django.urls import path
from . import tool_views, views

urlpatterns = [
    path('definitions/', views.definitions),
    path('definitions/<uuid:workflow_id>/versions/', views.versions),
    path('definitions/<uuid:workflow_id>/versions/<int:number>/publish/', views.publish),
    path('tools/', tool_views.tools),
    path('tools/requests/', tool_views.requests),
    path('tools/requests/<uuid:request_id>/', tool_views.detail),
    path('tools/requests/<uuid:request_id>/decision/', tool_views.decision),
    path('tools/requests/<uuid:request_id>/reconcile/', tool_views.reconcile),
    path('runs/', views.runs),
    path('runs/<uuid:run_id>/', views.detail),
    path('runs/<uuid:run_id>/cancel/', views.cancel_run),
    path('runs/<uuid:run_id>/artifact/', views.artifact_download),
    path('runs/<uuid:run_id>/approvals/<uuid:approval_id>/', views.approval),
]
