"""Cooperative cancellation at trusted, sequential execution boundaries.

This is not a provider interrupt, database checkpoint, or concurrency lock.
The caller must report in-flight work accurately and settle pending tools.
"""
from typing import Literal

from .state import AdvancedAgentState
from .lifecycle import TERMINAL, VALID, acknowledge_cancel

CheckpointDecision = Literal["continue", "deferred", "stopped"]


def cancellation_checkpoint(
    state: AdvancedAgentState, *, operation_in_flight: bool
) -> CheckpointDecision:
    """Check cancellation before dispatch or after an operation settles.

    Never clear pending tool state or refund a reserved attempt here.
    "deferred" means wait for settlement, not permission to dispatch.
    "continue" is not a budget reservation or authorization check.
    """
    status = state["status"]
    requested = state["cancel_requested"]
    if not isinstance(status, str) or status not in VALID:
        raise ValueError("Invalid execution status.")
    if type(requested) is not bool or type(operation_in_flight) is not bool:
        raise ValueError("Invalid cancellation checkpoint flag.")
    if status in TERMINAL:
        return "stopped"
    if operation_in_flight or state["pending_tool_call"] is not None:
        return "deferred"
    if requested:
        acknowledge_cancel(state)
        return "stopped"
    if status != "running":
        raise ValueError("Only a running execution may continue.")
    return "continue"
