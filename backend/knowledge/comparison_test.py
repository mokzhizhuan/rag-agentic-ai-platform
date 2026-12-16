from unittest import TestCase
from .comparison import normalize_request, _evidence


class ComparisonTests(TestCase):
    def test_defaults(self):
        result = normalize_request({'question': '  Bluebird? '})
        self.assertEqual(result['question'], 'Bluebird?')
        self.assertEqual(result['profiles'], ['standard', 'advanced', 'deep'])
        self.assertIsNone(result['document_ids'])
        self.assertTrue(result['adaptive'])
        self.assertEqual(result['top_k'], 8)

    def test_invalid_options(self):
        for values in ({'owner_sub':'b'}, {'profiles':[]}, {'profiles':['deep','deep']},
                       {'profiles':['unknown']}, {'profiles':[[]]}, {'top_k':True}, {'top_k':9},
                       {'adaptive':1}, {'score_gap':float('nan')}, {'score_gap':0}, {'max_chars':12001},
                       {'document_ids':[]}, {'document_ids':[True]}, {'document_ids':[1,1]},
                       {'metadata_filters':{'document__owner_sub':'b'}}, {'answer':'a'*16001},
                       {'question':'x'}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                normalize_request({'question':'Bluebird?', **values})

    def test_copy_and_order(self):
        data = {'question':'Bluebird?', 'profiles':['deep','standard'], 'document_ids':[3],
                'metadata_filters':{'format':'xlsx'}}
        result = normalize_request(data)
        self.assertEqual(result['profiles'], ['deep','standard'])
        result['profiles'].pop(); result['document_ids'].append(4); result['metadata_filters'].clear()
        self.assertEqual(data['profiles'], ['deep','standard'])
        self.assertEqual(data['document_ids'], [3])
        self.assertEqual(data['metadata_filters'], {'format':'xlsx'})

    def test_evidence_projection(self):
        row = {'chunk_id':1,'document_id':2,'filename':'a.xlsx','page':None,'chunk_index':0,
               'text':'omitted original','chunk_metadata':{'parent_text':'omitted parent',
                'source':{'worksheet':'Inventory','row':2,'owner_sub':'b','secret':'private'}}}
        result = _evidence(row, 'excerpt', .5, 1)
        self.assertEqual(result['text'], 'excerpt')
        self.assertEqual(result['source'], {'worksheet':'Inventory','row':2})
        self.assertNotIn('chunk_metadata', result)
