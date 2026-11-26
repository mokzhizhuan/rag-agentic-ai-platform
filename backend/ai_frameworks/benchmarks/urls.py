from django.urls import path

from .views import compare_frameworks


urlpatterns = [
    path(
        "compare/",
        compare_frameworks,
        name="compare-frameworks",
    ),
]