"""Read-only integrity verification for the reviewed Langflow graph."""

import copy
import hashlib
import json
from hmac import compare_digest

import requests

EXPECTED_SHA256 = (
    'caa578d213ce7df6231c4586315d26eaa0279dfe1a8e94c45f430fd6bfdb998d'
)

OLLAMA_NODE = (
    'ext:ollama:ChatOllamaComponent@official-QJFeK'
)

EXPECTED_BASE_URL = 'http://langflow:7860'


def canonical_graph(flow):

    graph = copy.deepcopy(flow['data'])

    if len(graph['nodes']) != 4 or len(graph['edges']) != 3:
        raise ValueError('Unexpected Langflow graph structure.')

    nodes = []
    seen = set()

    for node in graph['nodes']:

        ident = node['id']

        if ident in seen:
            raise ValueError('Duplicate Langflow node.')

        seen.add(ident)

        item = {
            'id': ident,
            'data': node['data'],
            'type': node['type'],
        }

        if ident == OLLAMA_NODE:

            item['data']['node'].pop(
                'last_updated', None
            )

        nodes.append(item)

    if OLLAMA_NODE not in seen:
        raise ValueError('Missing reviewed Ollama node.')

    edges = [
        {
            'source': edge['source'],
            'target': edge['target'],
            'data': edge['data'],
            'sourceHandle': edge['sourceHandle'],
            'targetHandle': edge['targetHandle'],
        }
        for edge in graph['edges']
    ]

    return {
        'nodes': sorted(
            nodes,
            key=lambda node: node['id'],
        ),
        'edges': sorted(
            edges,
            key=lambda edge: json.dumps(
                edge, sort_keys=True
            ),
        ),
    }


def fingerprint(flow):

    return hashlib.sha256(
        json.dumps(
            canonical_graph(flow),
            sort_keys=True,
            separators=(',', ':'),
            ensure_ascii=False,
            allow_nan=False,
        ).encode('utf-8')
    ).hexdigest()


def verify_graph(flow, flow_id):

    if flow.get('id') != flow_id:
        raise ValueError('Unexpected Langflow identity.')

    actual = fingerprint(flow)

    if not compare_digest(actual, EXPECTED_SHA256):
        raise ValueError('Langflow integrity mismatch.')

    return {
        'graph_sha256': actual,
        'graph_matches': True,
        'locked': flow.get('locked') is True,
        'enterprise_execution_authorized': False,
    }


def inspect_deployed():

    from config.secret_manager import get_langflow_api_key
    from ai_frameworks.langflow.config import get_langflow_config

    config = get_langflow_config(rag=True)

    if config.base_url != EXPECTED_BASE_URL:
        raise ValueError('Unexpected Langflow destination.')

    key = get_langflow_api_key()

    if not key:
        raise ValueError('Langflow credentials unavailable.')

    with requests.Session() as session:

        session.trust_env = False

        try:

            with session.get(
                config.base_url + '/api/v1/flows/' + config.flow_id,
                headers={'x-api-key': key},
                timeout=(10, 30),
                allow_redirects=False,
            ) as response:

                if response.status_code != 200:
                    raise ValueError(
                        'Langflow inspection unavailable.'
                    )

                flow = response.json()

        except requests.RequestException:
            raise ValueError(
                'Langflow inspection failed.'
            ) from None

    return verify_graph(flow, config.flow_id)
