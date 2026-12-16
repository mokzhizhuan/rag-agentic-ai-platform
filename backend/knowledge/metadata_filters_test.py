import unittest
from .metadata_filters import normalize_filters, apply_metadata_filters


class MetadataFilterTests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(normalize_filters(None), {})
        self.assertEqual(normalize_filters({}), {})

    def test_invalid(self):
        for value in ({'owner_sub':'b'}, {'page__gte':1}, {'format':'exe'}, {'row_min':True}, {'page_min':0}, {'section':''}, {'row_max':1,'row_min':2}, []):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_filters(value)

    def test_copy(self):
        original = {'format':'xlsx','worksheet':'Infrastructure','row_min':2}
        result = normalize_filters(original)
        self.assertEqual(result, original)
        self.assertIsNot(result, original)

    def test_conjunction(self):
        from unittest.mock import MagicMock
        qs = MagicMock(); qs.filter.return_value = qs
        self.assertIs(apply_metadata_filters(qs, {'format':'pdf','page_min':2}), qs)
        self.assertEqual([c.kwargs for c in qs.filter.call_args_list],
                         [{'document__filename__iendswith':'.pdf'}, {'page__gte':2}])
