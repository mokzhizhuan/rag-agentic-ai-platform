"""Who is asking right now. Separate from sign-in, so background and tool processes can import it alone."""
from contextvars import ContextVar

current_roles = ContextVar("current_roles", default=None)  # (subject, roles) of the request being answered.
