"""Offline bounded transfer primitives; not connected to HTTP or storage admission."""
import hashlib

CHUNK_BYTES = 4 * 1024 * 1024
INITIAL_LIMIT = 100 * 1024 * 1024
TARGET_LIMIT = 2 * 1024 * 1024 * 1024


def validate_chunk(total, offset, length, *, limit=INITIAL_LIMIT):
    if any(type(x) is not int for x in (total, offset, length, limit)):
        raise ValueError('Integer transfer sizes required')
    if not 0 < limit <= TARGET_LIMIT or not 0 < total <= limit:
        raise ValueError('Invalid transfer size')
    if not 0 <= offset < total or offset % CHUNK_BYTES:
        raise ValueError('Invalid transfer offset')
    if length != min(CHUNK_BYTES, total - offset):
        raise ValueError('Invalid chunk length')
    return offset + length


def digest_stream(source, expected_size, *, limit=INITIAL_LIMIT):
    if type(expected_size) is not int or type(limit) is not int or not 0 < expected_size <= limit <= TARGET_LIMIT:
        raise ValueError('Invalid transfer size')
    digest = hashlib.sha256()
    remaining = expected_size
    while remaining:
        block = source.read(min(65536, remaining))
        if not block or len(block) > remaining:
            raise ValueError('Unexpected file length')
        digest.update(block)
        remaining -= len(block)
    if source.read(1):
        raise ValueError('Unexpected trailing data')
    return digest.hexdigest()
