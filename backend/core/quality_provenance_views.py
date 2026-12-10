from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from . import quality_provenance as service

def endpoint(fn):
    from functools import wraps
    @wraps(fn)
    def wrapped(request,*args,**kwargs):
        owner=getattr(request.user,'sub',None)
        if type(owner) is not str or not owner or owner.strip()!=owner or len(owner)>120:
            response=Response({'detail':'Invalid identity.'},status=403)
        else:
            try:
                data=fn(request,owner,*args,**kwargs)
                response=Response(data) if data is not None else Response({'detail':'Not found.'},status=404)
            except service.InvalidQuery:
                response=Response({'detail':'Invalid quality request.'},status=400)
        response['Cache-Control']='no-store'
        return response
    return api_view(['GET'])(permission_classes([IsAuthenticated])(wrapped))

@endpoint
def capabilities(request,owner):
    service.params(request.query_params,()); return service.catalog()
@endpoint
def summary(request,owner):
    service.params(request.query_params,()); return service.summary(owner)
@endpoint
def evaluations(request,owner): return service.evaluations(owner,request.query_params)
@endpoint
def comparison(request,owner): return service.comparison(owner,request.query_params)
@endpoint
def workflow(request,owner,ident,section='overview'):
    service.params(request.query_params,()); return service.workflow(owner,ident,section)
