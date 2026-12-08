"""Pure helpers. A digest binds approval to an exact settled operation, not a secret MAC."""
import hashlib
import json
from ai_frameworks.langgraph_agent.advanced.registry import validate_arguments


def operation_digest(*, run_id, owner, objective, mode, node, state, tool, arguments, transport, approval_id=None, expires_at=None):
    if transport not in ('native','mcp'):
        raise ValueError('Invalid transport.')
    args = validate_arguments(tool, arguments)
    raw = json.dumps(dict(run_id=str(run_id), owner=owner, objective=objective, mode=mode,
                          node=node, state=state, tool=tool, arguments=args, transport=transport, approval_id=approval_id, expires_at=expires_at),
                     sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(raw.encode('ascii')).hexdigest()
