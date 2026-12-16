"""Point-in-time agent boundaries; no model or provider calls."""


def cancellation_requested(callback):
    """Only exact Boolean signals are valid; absence means no cancellation."""
    flag = False if callback is None else callback()
    if type(flag) is not bool:
        raise ValueError('Invalid cancellation signal.')
    return flag


def require_not_cancelled(callback):
    from .mcp_local.protocol import MCPError
    try:
        flag = cancellation_requested(callback)
    except ValueError:
        raise MCPError('mcp_config_error') from None
    if flag:
        raise MCPError('mcp_cancelled')


def authorize_evidence(passages, owner):
    """Reuse the canonical MCP check for bounded advanced/multi evidence."""
    from .security import safe_owner
    safe_owner(owner)
    if type(passages) is not list or len(passages) > 8:
        raise ValueError('Invalid agent evidence.')
    if passages:
        from .mcp_local.client import verify_scope
        verify_scope(passages, owner)
