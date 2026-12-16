"""Read-only local readiness probes. No user-controlled URLs, bodies or secrets.

Connectivity is not inference, workflow or worker health. This module can be
unit-tested without Django; the database/configuration adapter lives separately.
"""
import re
from urllib.parse import urlsplit
from time import monotonic

SCHEMA = 'system-readiness-v1'
ENGINES = ('custom', 'langchain', 'langgraph', 'llamaindex', 'langflow')


def local_probe_url(kind, value):
    """Only the explicitly supported local deployment endpoints are probed."""
    if type(value) is not str or len(value) > 240 or any(c.isspace() or ord(c)<32 or ord(c)==127 or c=='\\' for c in value):
        return None
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        return None
    if (url.scheme != 'http' or url.username is not None or url.password is not None
            or url.query or url.fragment or url.netloc != f'{url.hostname}:{port}'):
        return None
    if kind == 'keycloak' and url.hostname in ('keycloak', 'localhost', '127.0.0.1') and port in (8080, 8180):
        if re.fullmatch(r'/realms/[A-Za-z0-9_-]{1,80}/protocol/openid-connect/certs', url.path):
            return value
    if kind == 'ollama' and url.hostname in ('host.docker.internal','ollama','localhost','127.0.0.1') and port == 11434 and url.path in ('', '/'):
        return value.rstrip('/') + '/api/tags'
    if kind == 'langflow' and url.hostname == 'langflow' and port == 7860 and url.path in ('', '/'):
        return value.rstrip('/') + '/health'
    return None


def row(component, status, note, elapsed_ms=None):
    result = {'component': component, 'status': status, 'note': note}
    if elapsed_ms is not None:
        result['elapsed_ms'] = elapsed_ms
    return result


def probe(kind, configured_url, getter):
    url = local_probe_url(kind, configured_url)
    if url is None:
        return row(kind, 'not_checked', 'Endpoint outside supported local probe configuration.')
    start = monotonic()
    try:
        # Never read the response body, follow redirects, attach a token, or
        # return a private endpoint, raw exception, or provider response.
        with getter(url, timeout=(2, 2), allow_redirects=False, stream=True) as response:
            ok = response.status_code == 200
    except Exception:
        ok = False
    return row(kind, 'reachable' if ok else 'unavailable',
               'HTTP 200 from local endpoint; functionality not tested.' if ok else 'Local endpoint did not return HTTP 200.',
               round((monotonic() - start)*1000, 2))


def worker_process_observed(expected, cmdline):
    """This detects a worker PID 1 command, not progress or future liveness."""
    if expected not in ('agent_worker', 'generation_worker') or type(cmdline) is not bytes:
        return False
    args = cmdline.rstrip(b'\0').split(b'\0')
    if len(args) == 4 and args[1] == b'-u':
        args.pop(1)
    return (len(args) == 3 and args[0].rsplit(b'/',1)[-1] in (b'python',b'python3',b'python3.11',b'python3.12',b'python3.13')
            and args[1].rsplit(b'/',1)[-1] == b'manage.py' and args[2] == expected.encode())
