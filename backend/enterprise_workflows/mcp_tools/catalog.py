"""The fixed list of tools the local MCP server offers. No URLs, commands or files are accepted."""
import hashlib
import json
from dataclasses import dataclass

import jsonschema

from ai_frameworks.langgraph_agent.security import safe_text

MAX_RESULT = 16384


def _object(required, **properties):
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


@dataclass(frozen=True)
class Tool:
    description: str
    revision: int
    writes: bool
    arguments: dict
    result: dict


TOOLS = {
    "library_overview": Tool(
        "List your own documents: name, status and number of passages.", 1, False,
        _object([], contains={"type": "string", "minLength": 1, "maxLength": 80},
                limit={"type": "integer", "minimum": 1, "maximum": 20}),
        _object(["total", "documents"], total={"type": "integer", "minimum": 0},
                documents={"type": "array", "maxItems": 20, "items": _object(
                    ["document_id", "filename", "status", "passages"],
                    document_id={"type": "integer", "minimum": 1}, filename={"type": "string", "maxLength": 255},
                    status={"type": "string", "maxLength": 20}, passages={"type": "integer", "minimum": 0})})),
    "create_draft": Tool(
        "Save a private draft note in this workspace. Nothing is sent anywhere.", 1, True,
        _object(["title", "body"], title={"type": "string", "minLength": 1, "maxLength": 120},
                body={"type": "string", "minLength": 1, "maxLength": 4000}),
        _object(["draft_id", "created"], draft_id={"type": "integer", "minimum": 1}, created={"type": "boolean"})),
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def definition(name):
    """Exactly what the server must advertise for this tool."""
    tool = TOOLS[name]
    return {"name": name, "description": tool.description, "inputSchema": tool.arguments, "outputSchema": tool.result,
            "annotations": {"readOnlyHint": not tool.writes, "destructiveHint": False, "idempotentHint": True,
                            "openWorldHint": False}}


def version(name):
    """Changes whenever the behaviour revision or any part of the definition changes."""
    return f"{TOOLS[name].revision}-{digest(definition(name))[:12]}"


def clean_arguments(name, value):
    if name not in TOOLS or type(value) is not dict:
        raise ValueError("Unknown tool or invalid arguments.")
    value = {k: safe_text(v, 4000, multiline=k == "body") if isinstance(v, str) else v for k, v in value.items()}
    _check(value, TOOLS[name].arguments)
    return value


def clean_result(name, value):
    _check(value, TOOLS[name].result)
    if len(canonical(value)) > MAX_RESULT:
        raise ValueError("Tool result is too large.")
    return value


def _check(value, schema):
    try:
        jsonschema.validate(value, schema)
    except jsonschema.ValidationError:
        raise ValueError("Value does not match the tool's schema.") from None  # never repeat the private value
