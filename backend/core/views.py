import os
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from core.rbac import profile

@api_view(['GET'])
@permission_classes([AllowAny])
def health(request):
    return Response({'status': 'ok', 'service': 'rag-django-api'})

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def me(request):
    return Response({'sub': request.user.sub, 'username': request.user.username,
                     'email': request.user.email, 'roles': request.user.roles,
                     'rbac': profile(request.user)})

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def provider_info(request):
    provider = os.getenv('AI_PROVIDER', 'ollama').lower()
    if provider not in ('ollama', 'openai'):
        return Response({'error': 'Invalid AI_PROVIDER configuration'}, status=500)
    model = os.getenv('OLLAMA_CHAT_MODEL', 'llama3.2') if provider == 'ollama' else os.getenv('OPENAI_CHAT_MODEL', 'gpt-4.1-mini')
    return Response({'provider': provider, 'model': model, 'status': 'configured_not_connected'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def provider_catalog(request):
    """Provider setup status for the interface. Never contacts a provider or returns a key."""
    from config.text_providers import text_provider_catalog
    response = Response({'schema': 'text-providers-v1', 'providers': text_provider_catalog()})
    response['Cache-Control'] = 'no-store'
    return response
