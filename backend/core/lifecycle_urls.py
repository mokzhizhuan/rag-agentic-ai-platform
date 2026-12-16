from django.urls import path
from . import lifecycle_views as views
urlpatterns = [
    path('capabilities/',views.capabilities),
    path('summary/',views.summary),
    path('activities/',views.activities),
    path('activities/<str:kind>/<str:ident>/',views.detail),
    path('activities/<str:kind>/<str:ident>/timeline/',views.timeline),
    path('diagnostics/',views.diagnostics),
]
