"""Django settings for the tool server process. Reads only, unless the approved call is a write."""
import os

from ai_frameworks.langgraph_agent.mcp_local.django_settings import *  # noqa: F401,F403
from ai_frameworks.langgraph_agent.mcp_local.django_settings import DATABASES

INSTALLED_APPS = ["knowledge", "chat", "artifacts", "enterprise_workflows", "connectors"]
if os.environ.get("RAG_MCP_TOOL_WRITES") == "1":
    DATABASES["default"]["OPTIONS"]["options"] = "-c statement_timeout=10000"
