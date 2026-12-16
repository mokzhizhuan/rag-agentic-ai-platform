import unittest
from .validation import TEMPLATES, definition, inputs, digest


class ContractTests(unittest.TestCase):
    def test_templates(self):
        for steps in TEMPLATES.values():
            self.assertEqual(definition({'schema': 1, 'steps': steps})['steps'], steps)

    def test_invalid_contracts(self):
        for data in [None, {}, {'schema': True, 'steps': ['retrieve','synthesize']}, {'schema': 1,'steps':['shell']}, {'schema':1,'steps':['synthesize','retrieve']}, {'schema':1,'steps':['retrieve','synthesize'],'url':'http://localhost'}]:
            with self.subTest(data=data), self.assertRaises(ValueError): definition(data)

    def test_input_normalization(self):
        self.assertEqual(inputs({'question':'  example question  ','document_ids':[2,1]}), {'question':'example question','document_ids':[1,2]})

    def test_reject_unknown_identity_and_invalid_ids(self):
        for data in [{'question':'hello','owner_sub':'other'}, {'question':'hello','document_ids':[True]}, {'question':'hello','document_ids':[]}, {'question':'hello','document_ids':[1,1]}, {'question':'hello','document_ids':list(range(1,22))}, {'question':'hello','document_ids':[2147483648]}, {'question':'x'}]:
            with self.subTest(data=data), self.assertRaises(ValueError): inputs(data)

    def test_digest_order_and_binding(self):
        self.assertEqual(digest({'a':1,'b':2}),digest({'b':2,'a':1}))
        self.assertNotEqual(digest({'a':1}),digest({'a':2}))
