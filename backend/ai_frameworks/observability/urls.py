from django.urls import path
from .views import overview, export_run
urlpatterns = [path("", overview), path("<int:pk>/export/", export_run),
               path("<int:pk>/export/<str:provider>/", export_run)]
