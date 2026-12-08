from django.urls import path
from . import views, durable_views
urlpatterns = [
    path("agent-runs/", durable_views.runs),
    path("agent-runs/<uuid:run_id>/", durable_views.run_detail),
    path("agent-runs/<uuid:run_id>/cancel/", durable_views.run_cancel),
    path("agent-runs/<uuid:run_id>/approvals/<uuid:approval_id>/", durable_views.approval_decision),
    path('conversations/', views.conversations),
    path('conversations/<int:pk>/', views.conversation_detail),
    path('conversations/<int:pk>/checkpoints/', views.graph_checkpoints),
    path('ask/', views.ask),
    path('ask-stream/', views.ask_stream),
]
