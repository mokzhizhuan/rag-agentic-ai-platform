from django.urls import path
from . import quality_provenance_views as v
urlpatterns=[path('capabilities/',v.capabilities),path('summary/',v.summary),path('evaluations/',v.evaluations),path('comparison/',v.comparison),path('workflows/<uuid:ident>/',v.workflow),path('workflows/<uuid:ident>/evidence/',v.workflow,{'section':'evidence'}),path('workflows/<uuid:ident>/artifact/',v.workflow,{'section':'artifact'})]
