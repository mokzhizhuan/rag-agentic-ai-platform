"""Local acceptance; no paid calls, no application data writes."""
import json
import os
import time
import math
import subprocess
import sys
from unittest.mock import patch
import requests


def main():
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    import django
    django.setup()
    from core import ai_resources as r
    from knowledge.embeddings import config, embed
    from chat.providers import stream_generate
    if not r.enabled() or config()[0] != 'ollama':
        raise RuntimeError('Expected enabled local inference and Ollama embeddings.')
    checks = {}
    cfg = r.settings()
    # Child has independent physical PostgreSQL session; no inference under contention.
    env = dict(os.environ, RAG_AI_WAIT_SECONDS='0')
    child = "import django; django.setup(); from core.ai_resources import local_call, ResourceError; import sys;\ntry:\n with local_call(): pass\nexcept ResourceError: sys.exit(17)\n"
    with r.local_call():
        result = subprocess.run([sys.executable, '-c', child], env=env, timeout=20, capture_output=True)
        checks['cross_process_capacity'] = result.returncode == 17
    result = subprocess.run([sys.executable, '-c', child], env=env, timeout=20, capture_output=True)
    checks['slot_released'] = result.returncode == 0
    # Controlled failures affect only this short-lived process, never the server circuit.
    with patch.dict(os.environ, {'RAG_AI_BREAKER_FAILURES':'2','RAG_AI_BREAKER_SECONDS':'1'}):
        for _ in range(2):
            try:
                with r.local_call():
                    raise requests.ConnectionError('synthetic')
            except requests.ConnectionError:
                pass
        try:
            with r.local_call():
                checks['circuit_open'] = False
        except r.ResourceError:
            checks['circuit_open'] = True
        time.sleep(1.1)
        with r.local_call():
            checks['half_open_probe'] = r._state.probing
        checks['circuit_closed'] = r._state.until == 0
    # Synthetic local embedding and chat; no user content, no storage.
    start = time.perf_counter()
    vectors = embed(['phase13 synthetic resource verification'])
    embedding_ms = (time.perf_counter()-start)*1000
    checks['live_embedding'] = len(vectors)==1 and bool(vectors[0]) and all(math.isfinite(x) for x in vectors[0])
    start = time.perf_counter()
    with patch.dict(os.environ, {'OLLAMA_MAX_TOKENS':'24'}):
        answer = ''.join(stream_generate('Reply with the word ready.', [], [], 'ollama', 'Follow the short instruction.'))
    chat_ms = (time.perf_counter()-start)*1000
    checks['live_chat'] = bool(answer.strip())
    # Model inventory is read-only; never report model names or provider URLs.
    base = os.getenv('OLLAMA_BASE_URL','http://host.docker.internal:11434').rstrip('/')
    response = requests.get(base+'/api/ps',timeout=(5,10),allow_redirects=False)
    response.raise_for_status()
    models = response.json()['models']
    inventory = {'loaded_models':len(models), 'reported_size_bytes':sum(int(m.get('size',0)) for m in models),
                 'reported_vram_bytes':sum(int(m.get('size_vram',0)) for m in models)}
    checks['model_inventory'] = isinstance(models,list)
    report = dict(status='pass' if all(checks.values()) else 'fail', checks=checks,
                  embedding_ms=embedding_ms, chat_ms=chat_ms, embedding_dimensions=len(vectors[0]),
                  model_inventory=inventory, config=cfg, paid_calls=False,
                  scope='dedicated PostgreSQL admission sessions; synthetic circuit failures; direct Ollama chat and embedding; no external workflow or SDK live calls')
    print(json.dumps(report,sort_keys=True))
    return 0 if report['status']=='pass' else 1


if __name__=='__main__':
    raise SystemExit(main())
