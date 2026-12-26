import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent


def _secret(name):
    """From the environment, or from the Docker secret of the same name, so commands run in the container work too."""
    file = Path('/run/secrets') / name.lower()
    value = os.getenv(name) or (file.read_text('utf-8').strip() if file.is_file() else '')
    if not value:
        raise KeyError(name)
    return value


SECRET_KEY = _secret('DJANGO_SECRET_KEY')
# Explicit local debugging opt-in; never expose debug pages by default.
DEBUG = os.getenv('DJANGO_DEBUG', '0') == '1'
ALLOWED_HOSTS = os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost').split(',')
from core.access import read_mode
# Roles are enforced. A server that can be reached under another name never starts without them.
RAG_ACCESS_MODE = read_mode(os.environ, public=os.getenv('DJANGO_TRUST_HTTPS_PROXY') == '1'
                            or bool({h.strip() for h in ALLOWED_HOSTS} - {'localhost', '127.0.0.1', '[::1]', 'backend', 'testserver', ''}))
if os.getenv('DJANGO_TRUST_HTTPS_PROXY') == '1':
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'rest_framework',
    'corsheaders',

    'core',
    'knowledge',
    'chat',
    'enterprise_workflows',
    'connectors.apps.ConnectorsConfig',
    'artifacts',

    'ai_frameworks.observability.apps.ObservabilityConfig',

    'ai_frameworks.evaluation.apps.EvaluationConfig',
]

MIDDLEWARE = [
    'core.operational_log.RequestTelemetry',
    'django.middleware.security.SecurityMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
]
ROOT_URLCONF = 'config.urls'
TEMPLATES = []
WSGI_APPLICATION = 'config.wsgi.application'
DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql',
    'NAME': os.getenv('POSTGRES_DB', 'ragdb'),
    'USER': os.getenv('POSTGRES_USER', 'raguser'),
    'PASSWORD': _secret('POSTGRES_PASSWORD'),
    'HOST': os.getenv('POSTGRES_HOST', 'db'),
    'PORT': os.getenv('POSTGRES_PORT', '5432')}}
from config.database_pool import configure_database
configure_database(DATABASES['default'])
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
STATIC_URL = 'static/'
MEDIA_ROOT = os.getenv('MEDIA_ROOT', str(BASE_DIR / 'media'))
MEDIA_URL = '/media/'
DATA_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 3 * 1024 * 1024
CORS_ALLOWED_ORIGINS = os.getenv('CORS_ALLOWED_ORIGINS', 'http://localhost:5174').split(',')
CORS_EXPOSE_HEADERS = ['Retry-After', 'X-Request-ID']
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['core.authentication.KeycloakJWTAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
    'DEFAULT_THROTTLE_CLASSES': ['core.quotas.OwnerQuotaThrottle'],
}
KEYCLOAK_JWKS_URL = os.environ['KEYCLOAK_JWKS_URL']
KEYCLOAK_ISSUER = os.environ['KEYCLOAK_ISSUER']
KEYCLOAK_AUDIENCE = os.environ['KEYCLOAK_AUDIENCE']

# Phase 13: opt-in shared alias; preserve the application's default cache.
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
if os.getenv('RAG_PHASE13_DJANGO_CACHE', '0') == '1':
    from redis.backoff import NoBackoff
    from redis.retry import Retry
    CACHES['phase13_shared'] = {
        'BACKEND': 'django.core.cache.backends.redis.RedisCache',
        'LOCATION': 'redis://redis-cache:6379/1',
        'KEY_PREFIX': 'rag-phase13:django',
        'TIMEOUT': 120,
        'OPTIONS': {
            'serializer': 'config.cache_serializers.JsonCacheSerializer',
            'socket_connect_timeout': 0.2,
            'socket_timeout': 0.2,
            'retry': Retry(NoBackoff(), 0),
            'max_connections': 4,
        },
    }

# Dedicated allowlisted operational events; existing loggers remain unchanged.
LOGGING = {
    'version': 1, 'disable_existing_loggers': False,
    'handlers': {'operations': {'class': 'logging.StreamHandler', 'stream': 'ext://sys.stderr'}},
    'loggers': {'rag.operations': {'handlers': ['operations'], 'level': 'INFO', 'propagate': False}},
}
