from django.urls import path
from .views import overview, export_run
from .agent_views import agents, agent_evaluation
urlpatterns = [path("", overview), path("agents/", agents), path("agent-evaluation/", agent_evaluation), path("<int:pk>/export/", export_run),
               path("<int:pk>/export/<str:provider>/", export_run)]
