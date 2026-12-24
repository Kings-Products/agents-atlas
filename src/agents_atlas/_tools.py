"""Groups the tools of an agent by the service they reach."""

import re
from typing import Any

from .model import ToolGroup

_BUILT_IN = {
    "Files": ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Glob", "Grep", "LS"),
    "Terminal": ("Bash", "BashOutput", "KillShell"),
    "Web": ("WebFetch", "WebSearch"),
}
_SERVERS = (("Browser", ("chrome", "playwright", "browser")), ("Email", ("gmail", "mail")))
_SEPARATOR = re.compile(r"[(),]")
# A name with what it holds in parentheses, which may have spaces: `Bash(git add:*)`.
_SPACED = re.compile(r"(?:[^\s()]|\([^()]*\)?)+")


def group_tools(declared: Any) -> tuple[ToolGroup, ...] | None:
    """Group a `tools` value, a comma-separated text or a list; `None` means every tool."""
    if declared is None:
        return None
    names = declared if isinstance(declared, list) else _split(str(declared))
    groups: dict[str, list[str]] = {}
    for name in (str(item).strip() for item in names):
        if name:
            service, short = _service(name)
            groups.setdefault(service, []).append(short)
    return tuple(ToolGroup(service, tuple(tools)) for service, tools in groups.items())


def split_tools(declared: Any) -> tuple[str, ...]:
    """List an `allowed-tools` value: a list, or a text split at commas and spaces."""
    if isinstance(declared, list):
        found = [str(item) for item in declared]
    else:
        text = "" if declared is None else str(declared)
        found = [part for piece in _split(text) for part in _SPACED.findall(piece)]
    return tuple(name.strip() for name in found if name.strip())


def _split(text: str) -> list[str]:
    """Split at the commas outside parentheses."""
    parts, start, depth = [], 0, 0
    for found in _SEPARATOR.finditer(text):
        if found[0] == "(":
            depth += 1
        elif found[0] == ")":
            depth = max(depth - 1, 0)
        elif not depth:
            parts.append(text[start : found.start()])
            start = found.end()
    return [*parts, text[start:]]


def _service(name: str) -> tuple[str, str]:
    """Return the service of a tool and the name to show."""
    if name.startswith("mcp__"):
        _, server, *tool = name.split("__", 2)
        return _server_service(server), tool[0] if tool else "*"
    base = name.split("(", 1)[0]
    for service, tools in _BUILT_IN.items():
        if base in tools:
            return service, name
    return "Other", name


def _server_service(server: str) -> str:
    """Name the service of an MCP server such as `claude_ai_Notion`."""
    lowered = server.lower()
    for service, marks in _SERVERS:
        if any(mark in lowered for mark in marks):
            return service
    name = re.sub(r"^(claude_ai_|plugin_)", "", server)
    return name.replace("_", " ").replace("-", " ").strip()
