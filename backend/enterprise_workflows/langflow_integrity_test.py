"""Offline tests for the enterprise Langflow integrity boundary."""

import copy
import unittest
from unittest.mock import patch

from enterprise_workflows import langflow_integrity as guard


def fixture():

    return {
        'id': 'synthetic-flow',
        'locked': False,
        'data': {
            'nodes': [
                {
                    'id': guard.OLLAMA_NODE,
                    'type': 'genericNode',
                    'data': {
                        'node': {
                            'last_updated': 'original',
                            'template': {
                                'model_name': {
                                    'value': 'llama3.2:latest'
                                },
                                'base_url': {
                                    'value':
                                        'http://host.docker.internal:11434'
                                },
                                'code': {'value': 'synthetic code'},
                                'tool_model_enabled': {'value': False},
                            },
                        },
                    },
                },
                *[
                    {
                        'id': ident,
                        'type': 'genericNode',
                        'data': {'node': {'template': {}}},
                    }
                    for ident in ('input', 'prompt', 'output')
                ],
            ],
            'edges': [
                {
                    'source': a,
                    'target': b,
                    'data': {},
                    'sourceHandle': 'source',
                    'targetHandle': 'target',
                }
                for a, b in (
                    ('input', 'prompt'),
                    ('prompt', guard.OLLAMA_NODE),
                    (guard.OLLAMA_NODE, 'output'),
                )
            ],
        },
    }


class IntegrityTests(unittest.TestCase):

    def setUp(self):

        self.flow = fixture()

        expected = guard.fingerprint(self.flow)

        p = patch.object(guard, 'EXPECTED_SHA256', expected)
        p.start()
        self.addCleanup(p.stop)

    def verify(self, flow):

        return guard.verify_graph(flow, 'synthetic-flow')

    def test_matching_graph(self):

        result = self.verify(self.flow)

        self.assertTrue(result['graph_matches'])
        self.assertFalse(result['enterprise_execution_authorized'])

    def test_timestamp_ignored(self):

        self.flow['data']['nodes'][0]['data']['node'][
            'last_updated'
        ] = 'changed'

        self.assertTrue(self.verify(self.flow)['graph_matches'])

    def test_other_metadata_not_ignored(self):

        self.flow['data']['nodes'][1]['data']['node'][
            'last_updated'
        ] = 'unexpected'

        with self.assertRaises(ValueError):
            self.verify(self.flow)

    def test_model_change_rejected(self):

        self.flow['data']['nodes'][0]['data']['node'][
            'template'
        ]['model_name']['value'] = 'different-model'

        with self.assertRaises(ValueError):
            self.verify(self.flow)

    def test_endpoint_change_rejected(self):

        self.flow['data']['nodes'][0]['data']['node'][
            'template'
        ]['base_url']['value'] = 'http://invalid.example'

        with self.assertRaises(ValueError):
            self.verify(self.flow)

    def test_code_change_rejected(self):

        self.flow['data']['nodes'][0]['data']['node'][
            'template'
        ]['code']['value'] = 'changed code'

        with self.assertRaises(ValueError):
            self.verify(self.flow)

    def test_tools_enabled_rejected(self):

        self.flow['data']['nodes'][0]['data']['node'][
            'template'
        ]['tool_model_enabled']['value'] = True

        with self.assertRaises(ValueError):
            self.verify(self.flow)

    def test_edge_change_rejected(self):

        self.flow['data']['edges'][0]['target'] = 'output'

        with self.assertRaises(ValueError):
            self.verify(self.flow)

    def test_extra_node_rejected(self):

        self.flow['data']['nodes'].append({
            'id': 'unexpected',
            'type': 'genericNode',
            'data': {},
        })

        with self.assertRaises(ValueError):
            self.verify(self.flow)

    def test_duplicate_node_rejected(self):

        self.flow['data']['nodes'][1] = copy.deepcopy(
            self.flow['data']['nodes'][0]
        )

        with self.assertRaises(ValueError):
            self.verify(self.flow)

    def test_wrong_flow_id_rejected(self):

        self.flow['id'] = 'different-flow'

        with self.assertRaises(ValueError):
            self.verify(self.flow)

    def test_reordered_graph_matches(self):

        self.flow['data']['nodes'].reverse()
        self.flow['data']['edges'].reverse()

        self.assertTrue(self.verify(self.flow)['graph_matches'])

    def test_locked_flag_does_not_authorize_execution(self):

        self.flow['locked'] = True

        result = self.verify(self.flow)

        self.assertTrue(result['locked'])
        self.assertFalse(result['enterprise_execution_authorized'])

    def test_fingerprint_does_not_modify_input(self):

        before = copy.deepcopy(self.flow)

        guard.fingerprint(self.flow)

        self.assertEqual(self.flow, before)


if __name__ == '__main__':
    unittest.main()
