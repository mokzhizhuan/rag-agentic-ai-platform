"""Minimal read-only Django settings for the trusted knowledge MCP subprocess.

No JWT signing material, HTTP routes, API keys, or unrelated Django apps are needed.
"""
import os
import secrets

SECRET_KEY = secrets.token_urlsafe(32)
INSTALLED_APPS = ['knowledge', 'connectors']
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
USE_TZ = True
DATABASES = {'default': {
    'ENGINE': 'django.db.backends.postgresql',
    **{key: os.environ['RAG_MCP_DB_' + key] for key in ('NAME', 'USER', 'PASSWORD', 'HOST', 'PORT')},
    'OPTIONS': {'connect_timeout': 5, 'options': '-c default_transaction_read_only=on -c statement_timeout=30000'},
}}
