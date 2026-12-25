"""Local MCP server on stdin/stdout, built on the official SDK. It opens no network port.

One process serves one request for one owner. Both come from the parent process, never from the call.
"""
import os
import sys

import anyio
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError
from mcp.types import INVALID_PARAMS, CallToolResult, ListToolsResult, TextContent, Tool

from .catalog import TOOLS, canonical, clean_arguments, clean_result, definition


def library_overview(owner, request_id, arguments):
    from knowledge.models import KnowledgeDocument
    rows = KnowledgeDocument.objects.filter(owner_sub=owner)
    if "contains" in arguments:
        rows = rows.filter(filename__icontains=arguments["contains"])
    return {"total": rows.count(), "documents": [
        {"document_id": r.pk, "filename": r.filename, "status": r.status, "passages": r.chunk_count}
        for r in rows.order_by("-pk")[:arguments.get("limit", 10)]]}


def create_draft(owner, request_id, arguments):
    """The approval is checked again here, under the same lock that reconciliation uses."""
    from django.db import transaction
    from enterprise_workflows.models import ToolDraft, ToolRequest
    with transaction.atomic():
        request = ToolRequest.objects.select_for_update().get(
            pk=request_id, owner_sub=owner, tool="create_draft", status="running")
        if request.arguments != arguments:
            raise ValueError("Arguments differ from the approved request.")
        draft, created = ToolDraft.objects.get_or_create(request=request, defaults={
            "owner_sub": owner, "title": arguments["title"], "body": arguments["body"]})
    return {"draft_id": draft.pk, "created": created}


HANDLERS = {"library_overview": library_overview, "create_draft": create_draft}


def build(owner, request_id, allowed):
    async def list_tools(ctx, params):
        return ListToolsResult(tools=[Tool.model_validate(definition(name)) for name in TOOLS])

    async def call_tool(ctx, params):
        if params.name != allowed:
            raise MCPError(INVALID_PARAMS, "Tool not allowed for this request.")
        try:
            arguments = clean_arguments(params.name, params.arguments or {})
            result = await anyio.to_thread.run_sync(
                lambda: clean_result(params.name, HANDLERS[params.name](owner, request_id, arguments)))
        except Exception:
            return CallToolResult(content=[TextContent(type="text", text="Tool failed.")], is_error=True)
        return CallToolResult(content=[TextContent(type="text", text=canonical(result))], structured_content=result)

    return Server("rag-workspace-tools", version="1", on_list_tools=list_tools, on_call_tool=call_tool)


async def serve():
    server = build(os.environ["RAG_MCP_OWNER"], os.environ["RAG_MCP_TOOL_REQUEST"], os.environ["RAG_MCP_TOOL_NAME"])
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main():
    from ai_frameworks.langgraph_agent.mcp_local.server import bind_parent
    bind_parent()  # stop with the parent, so an abandoned call cannot finish later
    os.environ["DJANGO_SETTINGS_MODULE"] = "enterprise_workflows.mcp_tools.settings"
    import django
    django.setup()
    anyio.run(serve)
    return 0


if __name__ == "__main__":
    sys.exit(main())
