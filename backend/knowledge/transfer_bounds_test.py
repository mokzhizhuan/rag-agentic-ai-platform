import io
import hashlib
import unittest
from knowledge.transfer_bounds import *

class TransferBoundsTests(unittest.TestCase):
    def test_full_chunk(self):
        self.assertEqual(validate_chunk(CHUNK_BYTES, 0, CHUNK_BYTES), CHUNK_BYTES)
    def test_tail(self):
        self.assertEqual(validate_chunk(CHUNK_BYTES+1, CHUNK_BYTES, 1), CHUNK_BYTES+1)
    def test_target(self):
        self.assertEqual(validate_chunk(TARGET_LIMIT, TARGET_LIMIT-CHUNK_BYTES, CHUNK_BYTES, limit=TARGET_LIMIT), TARGET_LIMIT)
    def test_default_limit(self):
        with self.assertRaises(ValueError): validate_chunk(TARGET_LIMIT, 0, CHUNK_BYTES)
    def test_bad_chunks(self):
        for args in [(0,0,1),(10,1,9),(10,0,9),(10,0,11),(10,-1,10),(True,0,1),(10,10,0)]:
            with self.subTest(args=args), self.assertRaises(ValueError): validate_chunk(*args)
    def test_digest(self):
        self.assertEqual(digest_stream(io.BytesIO(b'abc'),3),hashlib.sha256(b'abc').hexdigest())
    def test_short(self):
        with self.assertRaises(ValueError): digest_stream(io.BytesIO(b'a'),2)
    def test_long(self):
        with self.assertRaises(ValueError): digest_stream(io.BytesIO(b'ab'),1)
    def test_bounded_reads(self):
        class Bounded(io.BytesIO):
            def read(self,n=-1):
                assert 0 < n <= 65536
                return super().read(n)
        data=b'x'*200000
        self.assertEqual(digest_stream(Bounded(data),len(data)),hashlib.sha256(data).hexdigest())

if __name__ == '__main__': unittest.main(verbosity=2)
