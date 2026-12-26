"""Bounded in-process cache of query vectors. Question text is never retained."""
import hashlib
import json
import time
from collections import OrderedDict
from threading import Event, Lock

from core.ai_resources import has_turn


class VectorCache:
    def __init__(self, size=512, ttl=900, clock=time.monotonic):
        self.size, self.ttl, self.clock = size, ttl, clock
        self.entries, self.lock, self.running = OrderedDict(), Lock(), {}
        self.hits = self.misses = 0

    @staticmethod
    def _key(*parts):
        return hashlib.sha256(json.dumps(parts).encode()).digest()

    def get_many(self, owner, provider, model, texts, embed):
        """Embed only missing texts, in one provider call. Owners never share entries."""
        keys = [self._key(owner, provider, model, text) for text in texts]
        found, missing, others = {}, {}, {}
        with self.lock:
            for key, text in zip(keys, texts):
                entry = self.entries.get(key)
                if entry and entry[0] > self.clock():
                    self.entries.move_to_end(key)
                    found[key] = entry[1]
                    self.hits += 1
                elif key in self.running and key not in missing:
                    others[key] = self.running[key], text  # The same person is asking for it right now.
                elif key not in missing:
                    missing[key] = text
                    self.misses += 1
            done = Event()
            self.running.update(dict.fromkeys(missing, done))
        if missing:
            try:
                vectors = embed(list(missing.values()))
                if len(vectors) != len(missing):
                    raise ValueError("Unexpected embedding count")
            except BaseException:
                self._finished(missing, done)
                raise
            with self.lock:
                for key, vector in zip(missing, vectors):
                    found[key] = tuple(vector)
                    self.entries[key] = self.clock() + self.ttl, found[key]
                    self.entries.move_to_end(key)
                while len(self.entries) > self.size:
                    self.entries.popitem(last=False)
            self._finished(missing, done)
        late = {}
        for key, (event, text) in others.items():
            event.wait(0 if has_turn() else 30)
            with self.lock:
                entry = self.entries.get(key)
            if entry:
                found[key] = entry[1]
                self.hits += 1
            else:  # The other request failed; ask once more ourselves.
                late[key] = text
        if late:
            vectors = embed(list(late.values()))
            if len(vectors) != len(late):
                raise ValueError("Unexpected embedding count")
            found.update((key, tuple(vector)) for key, vector in zip(late, vectors))
        return [list(found[key]) for key in keys]

    def _finished(self, keys, done):
        with self.lock:
            for key in keys:
                self.running.pop(key, None)
        done.set()

    def clear(self):
        with self.lock:
            self.entries.clear()
            self.hits = self.misses = 0
