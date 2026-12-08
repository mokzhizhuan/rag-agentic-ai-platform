"""Authenticated, no-store, manual local readiness snapshot."""
import os
from time import monotonic
from django.conf import settings
from django.db import connection, transaction
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
import requests
from .integration import SCHEMA, ENGINES, row, probe
from ai_frameworks.langgraph_agent.security import safe_owner


def database_probe():
    start = monotonic()
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('SET LOCAL statement_timeout = 2000')
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
            vector = cursor.fetchone()[0] is True
            if vector:
                cursor.execute("SELECT '[1,0]'::vector <=> '[1,0]'::vector")
                vector = cursor.fetchone()[0] == 0
        return row('postgresql', 'verified' if vector else 'unavailable',
                   'SQL and synthetic cosine-distance query succeeded.' if vector else 'Vector extension or synthetic cosine-distance check failed.',
                   round((monotonic()-start)*1000,2))
    except Exception:
        return row('postgresql', 'unavailable', 'Database readiness query failed.', round((monotonic()-start)*1000,2))


def configuration_checks():
    from ai_frameworks.langgraph_agent.advanced.registry import configured_transport
    from ai_frameworks.langflow.config import get_langflow_config, is_langflow_enabled
    from ai_frameworks.langflow.rag_views import is_rag_api_enabled
    from config.secret_manager import is_openai_configured
    from knowledge.embeddings import config
    checks = []
    try:
        transport = configured_transport()
        checks.append(row('agent_transport','configured', 'MCP selected.' if transport == 'mcp' else 'Native selected.'))
    except Exception:
        checks.append(row('agent_transport','misconfigured','Invalid agent transport configuration.'))
    try:
        provider, model = config()
        checks.append(row('agent_embeddings','configured' if provider == 'ollama' and bool(model.strip()) else 'misconfigured',
                          'Local embedding configuration required for agent knowledge tools.'))
    except Exception:
        checks.append(row('agent_embeddings','misconfigured','Invalid embedding configuration.'))
    try:
        if not is_langflow_enabled() or not is_rag_api_enabled():
            checks.append(row('langflow_rag','disabled','Langflow RAG is disabled by configuration.'))
        else:
            get_langflow_config(rag=True)
            checks.append(row('langflow_rag','configured','RAG workflow configuration accepted; execution not tested.'))
    except Exception:
        checks.append(row('langflow_rag','misconfigured','Langflow RAG configuration not accepted.'))
    try:
        checks.append(row('openai','configured' if is_openai_configured() else 'not_checked','Optional provider; no external request made.'))
    except Exception:
        checks.append(row('openai','misconfigured','Optional provider configuration unavailable.'))
    return checks


def snapshot(*, authenticated=False):
    checks = [row('django_api','verified' if authenticated else 'not_checked',
                  'Django readiness handler executed.' if authenticated else 'Django CLI executed; HTTP listener not tested.'),
              row('keycloak_session','verified' if authenticated else 'not_checked',
                  'Authenticated request accepted.' if authenticated else 'CLI does not verify a user session.'),database_probe()]
    with requests.Session() as session:
        # Do not inherit proxy credentials or netrc authentication.
        session.trust_env = False
        checks.extend([probe('keycloak',settings.KEYCLOAK_JWKS_URL,session.get),
                       probe('ollama',os.getenv('OLLAMA_BASE_URL','http://host.docker.internal:11434'),session.get),
                       probe('langflow',os.getenv('LANGFLOW_BASE_URL','http://langflow:7860'),session.get)])
    checks.extend(configuration_checks())
    checks.extend([row('agent_worker','not_checked','Separate container; verify process and run acceptance.'),
                   row('generation_worker','not_checked','Separate container; verify process and job acceptance.'),
                   row('mcp_execution','not_checked','Run the local MCP smoke diagnostic separately.')])
    return {'schema':SCHEMA,'framework_routes':list(ENGINES),'checks':checks}


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def system_readiness(request):
    try:
        safe_owner(getattr(request.user,'sub',None))
    except ValueError:
        return Response({'detail':'Access denied.'},status=403,headers={'Cache-Control':'no-store'})
    if request.query_params:
        return Response({'detail':'Unsupported readiness parameters.'},status=400,headers={'Cache-Control':'no-store'})
    return Response(snapshot(authenticated=True),headers={'Cache-Control':'no-store'})
