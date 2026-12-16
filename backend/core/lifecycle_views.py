"""Authenticated read-only monitoring endpoints."""
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from . import lifecycle as service


def respond(request, fn, *args, filtered=False):
    owner=getattr(request.user,'sub',None)
    if type(owner) is not str or not owner or owner!=owner.strip() or len(owner)>120:
        response=Response({'detail':'Invalid identity.'},status=403)
    else:
        try:
            if not filtered and request.query_params: raise service.InvalidQuery('Unexpected filter.')
            result=fn(owner,request.query_params) if filtered else fn(*args,owner)
            response=Response(result) if result is not None else Response({'detail':'Not found.'},status=404)
        except service.InvalidQuery:
            response=Response({'detail':'Invalid lifecycle request.'},status=400)
    response['Cache-Control']='no-store'
    return response

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def capabilities(request): return respond(request,lambda owner:service.catalog())

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def summary(request): return respond(request,service.summary,filtered=True)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def activities(request): return respond(request,service.activities,filtered=True)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def detail(request,kind,ident): return respond(request,service.detail,kind,ident)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def timeline(request,kind,ident): return respond(request,service.timeline,kind,ident)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def diagnostics(request): return respond(request,service.diagnostics,filtered=True)
