
from django.urls import path
from . import quality_views

from .views import (
    evaluation_overview,
    evaluation_detail,
)


app_name = "evaluation"


urlpatterns = [
    path('quality/datasets/', quality_views.datasets),
    path('quality/jobs/', quality_views.jobs),
    path('quality/jobs/<uuid:job_id>/', quality_views.job_detail),
    path('quality/jobs/<uuid:job_id>/cancel/', quality_views.job_cancel),
    path('quality/review/<str:kind>/<uuid:run_id>/', quality_views.execution_review),

    path(
        "",
        evaluation_overview,
        name="overview",
    ),

    path(
        "<int:pk>/",
        evaluation_detail,
        name="detail",
    ),
]
