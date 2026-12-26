from django.urls import path

from . import views

urlpatterns = [
    path("", views.connections),
    path("<uuid:connection_id>/", views.connection_detail),
    path("<uuid:connection_id>/files/", views.files),
    path("<uuid:connection_id>/sync/", views.start_sync),
    path("<uuid:connection_id>/stop/", views.stop_sync),
]
