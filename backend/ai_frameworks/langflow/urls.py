from django.urls import path

from .views import run_workflow


urlpatterns = [
    path(
        "run/",
        run_workflow,
        name="langflow-run",
    ),
]