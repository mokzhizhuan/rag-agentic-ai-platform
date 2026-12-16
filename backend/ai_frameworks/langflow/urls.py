
from django.urls import path

from .views import run_workflow
from .rag_views import run_rag_workflow


urlpatterns = [
    path(
        "run/",
        run_workflow,
        name="langflow-run",
    ),
    path(
        "rag/",
        run_rag_workflow,
        name="langflow-rag",
    ),
]
