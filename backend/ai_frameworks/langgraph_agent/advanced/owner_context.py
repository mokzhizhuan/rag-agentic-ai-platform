"""Server-side ownership boundary for the isolated advanced agent.

Only trusted application code may call these helpers with an authenticated user.
Never construct an identity from a model response or request body.
"""
from dataclasses import dataclass
from typing import Callable

from .state import AdvancedAgentState, create_advanced_state


class OwnerAccessDenied(ValueError):
    """Generic denial for invalid identity or inaccessible conversation."""


@dataclass(frozen=True)
class OwnerContext:
    owner_sub: str
    conversation_id: int | None


def resolve_owner_context(user, conversation_id=None, *,
                          owns_conversation: Callable[[str, int], bool]) -> OwnerContext:
    if getattr(user, 'is_authenticated', False) is not True:
        raise OwnerAccessDenied('Agent access denied.')
    owner = getattr(user, 'sub', None)
    if (not isinstance(owner, str) or not owner.strip()
            or owner != owner.strip() or len(owner) > 120):
        raise OwnerAccessDenied('Agent access denied.')
    if conversation_id is not None:
        if type(conversation_id) is not int or conversation_id <= 0:
            raise OwnerAccessDenied('Agent access denied.')
        if owns_conversation(owner, conversation_id) is not True:
            raise OwnerAccessDenied('Agent access denied.')
    return OwnerContext(owner, conversation_id)


def _django_owns_conversation(owner: str, conversation_id: int) -> bool:
    from chat.models import Conversation
    return Conversation.objects.filter(
        pk=conversation_id, owner_sub=owner,
    ).exists()


def create_authorized_state(user, objective: str, *, provider='ollama',
                            conversation_id=None) -> AdvancedAgentState:
    """Use request.user from the authenticated server boundary, never JSON identity."""
    context = resolve_owner_context(
        user, conversation_id, owns_conversation=_django_owns_conversation,
    )
    return create_advanced_state(
        objective, context.owner_sub, provider=provider,
        conversation_id=context.conversation_id,
    )


def require_state_owner(state: AdvancedAgentState, user, *, conversation_id=None,
                        owns_conversation=None) -> OwnerContext:
    """Recheck authorized scope before dispatch, using server-bound conversation ID.

    The optional lookup is for trusted internal callers/tests, never model input.
    This is an authorization check, not a concurrency lock.
    """
    lookup = _django_owns_conversation if owns_conversation is None else owns_conversation
    context = resolve_owner_context(user, conversation_id, owns_conversation=lookup)
    if (state.get('owner_sub') != context.owner_sub
            or type(state.get('conversation_id')) is not type(context.conversation_id)
            or state.get('conversation_id') != context.conversation_id
            or 'conversation_id' not in state):
        raise OwnerAccessDenied('Agent access denied.')
    return context
