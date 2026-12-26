"""Sources an administrator allows, and who may use each one. Read from RAG_SOURCES (JSON).

    [{"id": "handbook", "name": "Staff handbook", "kind": "folder", "path": "/srv/handbook", "allow": ["rag-user"]},
     {"id": "docs", "name": "Product docs", "kind": "repository", "url": "https://api.github.com",
      "repository": "acme/docs", "branch": "main", "allow": ["user:SUBJECT"], "secret": "docs_token"}]

"allow" holds roles, user:<subject> or "*". "secret" names a Docker secret, never a value.
People choose files inside these sources; they can never enter a path or an address.
"""
import json
import os
import re

KINDS = {"folder": {"path"}, "repository": {"url", "repository", "branch"}}
_COMMON, _OPTIONAL = {"id", "name", "kind", "allow"}, {"repository": {"secret", "private_network"}, "folder": set()}


def load():
    text = os.getenv("RAG_SOURCES", "").strip()
    if not text:
        return {}
    try:
        rows = json.loads(text)
        found = {}
        for row in rows:
            required = _COMMON | KINDS[row["kind"]]
            if (not required <= set(row) <= required | _OPTIONAL[row["kind"]] or not re.fullmatch(r"[a-z0-9-]{1,60}", row["id"])
                    or row["id"] in found or not isinstance(row["name"], str) or not 1 <= len(row["name"]) <= 80
                    or not isinstance(row["allow"], list) or not all(isinstance(a, str) and a for a in row["allow"])
                    or not re.fullmatch(r"[a-z0-9_]{0,60}", row.get("secret", ""))):
                raise ValueError
            found[row["id"]] = row
        return found
    except (ValueError, KeyError, TypeError):
        # The value itself may hold server paths, so it is not repeated.
        raise ValueError("RAG_SOURCES is not valid. See docs/CONNECTORS.md.") from None


def permitted(source, owner, roles):
    return any(a == "*" or a == f"user:{owner}" or a in (roles or ()) for a in source["allow"])


def usable(owner, roles):
    return {key: s for key, s in load().items() if permitted(s, owner, roles)}
