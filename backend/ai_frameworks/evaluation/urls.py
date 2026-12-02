
from django.urls import path

from .views import (
    evaluation_overview,
    evaluation_detail,
)


app_name = "evaluation"


urlpatterns = [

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
