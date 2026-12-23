"""Bounded in-process cache of query vectors. Question text is never retained."""
import hashlib
import json
import time
from collections import OrderedDict
from threading import Lock


class VectorCache:
    def __init__(self, size=512, ttl=900, clock=time.monotonic):
        self.size, self.ttl, self.clock = size, ttl, clock
        self.entries, self.lock = OrderedDict(), Lock()
        self.hits = self.misses = 0

    @staticmethod
    def _key(*parts):
        return hashlib.sha256(json.dumps(parts).encode()).digest()

    def get_many(self, owner, provider, model, texts, embed):
        """Embed only missing texts, in one provider call. Owners never share entries."""
        keys = [self._key(owner, provider, model, text) for text in texts]
        found, missing = {}, {}
        with self.lock:
            for key, text in zip(keys, texts):
                entry = self.entries.get(key)
                if entry and entry[0] > self.clock():
                    self.entries.move_to_end(key)
                    found[key] = entry[1]
                    self.hits += 1
                elif key not in missing:
                    missing[key] = text
                    self.misses += 1
        if missing:
            vectors = embed(list(missing.values()))
            if len(vectors) != len(missing):
                raise ValueError("Unexpected embedding count")
            with self.lock:
                for key, vector in zip(missing, vectors):
                    found[key] = tuple(vector)
                    self.entries[key] = self.clock() + self.ttl, found[key]
                    self.entries.move_to_end(key)
                while len(self.entries) > self.size:
                    self.entries.popitem(last=False)
        return [list(found[key]) for key in keys]

    def clear(self):
        with self.lock:
            self.entries.clear()
            self.hits = self.misses = 0
