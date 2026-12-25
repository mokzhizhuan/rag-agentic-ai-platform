"""Runs one tool call against the local MCP server over the real protocol."""
import os
import sys
from importlib.metadata import version as installed

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ai_frameworks.langgraph_agent.mcp_local.client import ROOT, child_env

from .catalog import TOOLS, clean_result, definition

TIMEOUT = 20
COMMAND = ["-B", "-m", "enterprise_workflows.mcp_tools.server"]


class ToolError(Exception):
    """``sent`` is True once the call may have reached the tool, so a write may have happened."""

    def __init__(self, code, sent=False):
        super().__init__(code)
        self.code, self.sent = code, sent


async def _call(name, arguments, environment, state):
    server = StdioServerParameters(command=sys.executable, args=COMMAND, env=environment, cwd=str(ROOT),
                                   encoding_error_handler="strict")
    with open(os.devnull, "w") as errors:
        async with stdio_client(server, errlog=errors) as (reader, writer), ClientSession(reader, writer) as session:
            hello = await session.initialize()
            offered = {t.name: t.model_dump(by_alias=True, exclude_none=True, mode="json")
                       for t in (await session.list_tools()).tools}
            if offered != {n: definition(n) for n in TOOLS}:
                raise ToolError("tool_changed")
            state["sent"] = True
            answer = await session.call_tool(name, arguments)
            if answer.is_error:
                raise ToolError("tool_failed", sent=True)
            return clean_result(name, answer.structured_content), {
                "protocol": hello.protocol_version, "server": hello.server_info.name, "sdk": installed("mcp")}


def _find(error):
    """The SDK wraps failures in task groups."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return error


def call_tool(name, arguments, owner, request_id):
    """Return (result, exchange). The owner and request are fixed outside the call."""
    environment = child_env(owner, knowledge=True)
    environment.update(RAG_MCP_TOOL_REQUEST=str(request_id), RAG_MCP_TOOL_NAME=name,
                       RAG_MCP_TOOL_WRITES="1" if TOOLS[name].writes else "0")
    state = {"sent": False}

    async def run():
        with anyio.fail_after(TIMEOUT):
            return await _call(name, arguments, environment, state)
    try:
        return anyio.run(run)
    except BaseException as error:
        cause = _find(error)
        if isinstance(cause, (KeyboardInterrupt, SystemExit)):
            raise
        if isinstance(cause, ToolError):
            raise cause from None
        code = "tool_timeout" if isinstance(cause, TimeoutError) else "tool_unavailable"
        raise ToolError(code, state["sent"]) from None
