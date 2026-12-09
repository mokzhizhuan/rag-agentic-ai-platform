"""JSON-only serializer for the opt-in shared Django cache alias."""
import json


class JsonCacheSerializer:
    def dumps(self, value):
        return json.dumps(value, allow_nan=False, separators=(',', ':')).encode('utf-8')

    def loads(self, value):
        return json.loads(value)
