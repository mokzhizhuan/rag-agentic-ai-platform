from django.urls import path
from .views import overview, export_run
urlpatterns = [path("", overview), path("<int:pk>/export/", export_run)]
