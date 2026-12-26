from django.urls import path

from .views import compare_frameworks, reliability_reports


urlpatterns = [
    path("reliability/", reliability_reports, name="reliability-reports"),
    path(
        "compare/",
        compare_frameworks,
        name="compare-frameworks",
    ),
]