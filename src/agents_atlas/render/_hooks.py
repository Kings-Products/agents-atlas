"""The hooks of a plugin or skill as the pages show them: when, on what, and what they run."""

import re
import shlex
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..model import Hook, ItemRef, Plugin
from ._context import SiteContext
from ._links import PageLinks, github_url
from ._views import Ref, ref

_TOOL_EVENTS = {
    "PreToolUse": ("Before", "runs"),
    "PostToolUse": ("After", "runs"),
    "PostToolUseFailure": ("After", "fails"),
    "PermissionRequest": ("When", "asks for permission"),
    "PermissionDenied": ("When", "is denied permission"),
    "PreSkillShellCommand": None,
}
"""The events whose matcher names tools, with the words around the tool in their sentence."""
_PHRASES = {
    "PreToolUse": "Before a tool runs",
    "PostToolUse": "After a tool runs",
    "PostToolUseFailure": "After a tool fails",
    "PermissionRequest": "When a tool asks for permission",
    "PermissionDenied": "When a tool is denied permission",
    "PreSkillShellCommand": "Before a skill runs a shell command",
    "SessionStart": "When a session starts",
    "SessionEnd": "When a session ends",
    "Setup": "When setup runs",
    "UserPromptSubmit": "When the user sends a prompt",
    "UserPromptExpansion": "When a typed command expands into a prompt",
    "Notification": "When a notification is sent",
    "SubagentStart": "When a subagent starts",
    "SubagentStop": "When a subagent finishes",
    "Stop": "When Claude finishes answering",
    "StopFailure": "When an answer ends in an error",
    "Interrupt": "When Claude is interrupted",
    "InstructionsLoaded": "When instructions are loaded",
    "ConfigChange": "When a setting changes",
    "DirectoryAdded": "When a folder is added",
    "FileChanged": "When a watched file changes",
    "PreCompact": "Before the conversation is compacted",
    "PostCompact": "After the conversation is compacted",
    "PreModelSwitch": "Before the model changes",
    "PostModelSwitch": "After the model changes",
    "Elicitation": "When an MCP server asks for input",
    "ElicitationResult": "When an MCP server gets its answer",
    "PostToolBatch": "After a batch of tools runs",
    "MessageDisplay": "When a message is shown",
    "TaskCreated": "When a task is created",
    "TaskCompleted": "When a task is completed",
    "TeammateIdle": "When a teammate goes idle",
    "CwdChanged": "When the working folder changes",
    "WorktreeCreate": "When a worktree is created",
    "WorktreeRemove": "When a worktree is removed",
}
_NO_MATCHER = frozenset(
    {
        "UserPromptSubmit",
        "PostToolBatch",
        "MessageDisplay",
        "TaskCreated",
        "TaskCompleted",
        "Stop",
        "TeammateIdle",
        "CwdChanged",
        "WorktreeCreate",
        "WorktreeRemove",
    }
)
"""Events whose matcher Claude Code ignores, so it is not shown."""
_NAMES = re.compile(r"[\w\- ,|]*", re.ASCII)
_SHORT = 60
NOTE = (
    "Commands that Claude Code runs by itself when something happens. The model does not decide "
    "it, and no skill or agent calls them."
)
SKILL_NOTE = (
    "Commands that Claude Code runs by itself while this {kind} is active. The model does not "
    "decide it."
)


@dataclass(frozen=True, slots=True)
class HookRun:
    """What a hook runs."""

    kind: str
    """`script`, a file named by its command; `code`, a text shown as code; or `words`."""
    text: str
    href: str | None = None
    key: str = ""
    """All of what runs, which tells apart two that read the same."""


@dataclass(frozen=True, slots=True)
class HookRow:
    """One hook, or several that differ only in their condition."""

    event: str
    phrase: str
    """The event in words; its name when this version does not know it."""
    matcher: str | None
    tools: list[str]
    """The names of the matcher, or the whole of one that is a pattern."""
    conditions: list[str]
    run: HookRun
    how: list[str]
    count: int
    background: bool
    timeout: float | None
    skill: Ref | None
    """The skill or command whose front matter declares it."""
    more: str | None
    """The name of the fold with the whole of it, or None when there is nothing more."""
    code: str | None
    code_label: str
    settings: list[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class HookEvent:
    """The rows of one event."""

    name: str
    phrase: str
    known: bool
    rows: list[HookRow]

    @property
    def span(self) -> int:
        """How many rows of the table it takes."""
        return sum(2 if row.more else 1 for row in self.rows)


@dataclass(frozen=True, slots=True)
class HookTable:
    """Everything the section of hooks draws."""

    events: list[HookEvent]
    column: str | None
    """Title of the column of matchers and conditions, or None when no row has either."""
    note: str
    count: int


def event_phrase(event: str) -> str:
    """The event in words, or its name when it is not one this version knows."""
    return _PHRASES.get(event, event)


def moment_phrase(event: str, tools: Sequence[str], matcher: str | None) -> str:
    """The event in words with the tools it is about, when the matcher names them."""
    words = _TOOL_EVENTS.get(event)
    if not (words and tools and matcher and _NAMES.fullmatch(matcher)):
        return event_phrase(event)
    before, after = words
    several = f"{', '.join(tools[:-1])} or {tools[-1]}"
    named = f"the {tools[0]} tool" if len(tools) == 1 else several
    return f"{before} {named} {after}"


def takes_tools(event: str) -> bool:
    """Whether the matcher of an event names tools."""
    return event in _TOOL_EVENTS


def matched(event: str, matcher: str | None) -> list[str]:
    """What a matcher names, one by one; a pattern is kept whole."""
    if not matcher or matcher == "*" or event in _NO_MATCHER:
        return []
    if not _NAMES.fullmatch(matcher):
        return [matcher]
    return [name.strip() for name in re.split(r"[|,]", matcher) if name.strip()]


def seconds(timeout: float) -> str:
    """A timeout as written, with its unit."""
    return f"Timeout {timeout} s"


def hook_count(number: int) -> str:
    """`1 hook`, `2 hooks`."""
    return f"{number} hook{'' if number == 1 else 's'}"


def hook_rows(
    ctx: SiteContext,
    links: PageLinks,
    plugin: Plugin,
    hooks: Sequence[tuple[Hook, ItemRef | None]],
) -> list[HookRow]:
    """The rows of some hooks, those of one event together, in the order of their declaration.

    Args:
        ctx: The site.
        links: Link builder of the page.
        plugin: The plugin that holds them.
        hooks: Each hook with the skill or command that declares it, if any.
    """
    grouped: dict[object, list[tuple[Hook, ItemRef | None]]] = {}
    for number, (hook, owner) in enumerate(hooks):
        # Without a condition two equal hooks stay two: nothing tells that they are one.
        alone = number if hook.condition is None else None
        key = (replace(hook, condition=None), owner, alone)
        grouped.setdefault(key, []).append((hook, owner))
    events: dict[str, int] = {}
    for hook, _ in hooks:
        events.setdefault(hook.event, len(events))
    found = sorted(grouped.values(), key=lambda same: events[same[0][0].event])
    return _told_apart([_row(ctx, links, plugin, same) for same in found])


def _told_apart(rows: list[HookRow]) -> list[HookRow]:
    """The rows with a longer text for what reads the same as something else that runs."""
    keys: dict[tuple[str, str], dict[str, int]] = {}
    for row in rows:
        same = keys.setdefault((row.run.kind, row.run.text), {})
        same.setdefault(row.run.key, len(same) + 1)
    longer = [
        _longer(row.run) if len(keys[row.run.kind, row.run.text]) > 1 else None for row in rows
    ]
    # What still reads the same after that is numbered.
    shown: dict[str, set[str]] = {}
    for row, text in zip(rows, longer, strict=True):
        if text is not None:
            shown.setdefault(text, set()).add(row.run.key)
    found = []
    for row, text in zip(rows, longer, strict=True):
        if text is not None:
            if len(shown[text]) > 1:
                text = f"{text} ({keys[row.run.kind, row.run.text][row.run.key]})"
            row = replace(row, run=replace(row.run, text=text))
        found.append(row)
    return found


def _longer(run: HookRun) -> str:
    """A text that says more of what runs than its name."""
    match run.kind:
        case "script":
            return _short(run.key)
        case "words":
            return f"{run.text}: {_short(run.key)}"
    return run.text


def hook_table(rows: list[HookRow], note: str) -> HookTable:
    """The table of a section of hooks."""
    events: dict[str, list[HookRow]] = {}
    for row in rows:
        events.setdefault(row.event, []).append(row)
    return HookTable(
        events=[
            HookEvent(name, event_phrase(name), name in _PHRASES, found)
            for name, found in events.items()
        ],
        column=_column(rows),
        note=note,
        count=sum(row.count for row in rows),
    )


def _column(rows: list[HookRow]) -> str | None:
    named = [row for row in rows if row.tools]
    conditions = any(row.conditions for row in rows)
    if not named:
        return "Condition" if conditions else None
    title = "Tool" if all(takes_tools(row.event) for row in named) else "Matcher"
    return f"{title} and condition" if conditions else title


def _row(
    ctx: SiteContext,
    links: PageLinks,
    plugin: Plugin,
    same: list[tuple[Hook, ItemRef | None]],
) -> HookRow:
    hook, owner = same[0]
    conditions = list(dict.fromkeys(h.condition for h, _ in same if h.condition))
    code, label = _code(hook)
    settings = list(hook.settings)
    return HookRow(
        event=hook.event,
        phrase=event_phrase(hook.event),
        matcher=hook.matcher,
        tools=matched(hook.event, hook.matcher),
        conditions=conditions,
        run=_run(plugin, hook),
        how=_how(hook, len(same), len(conditions)),
        count=len(same),
        background=hook.background or hook.rewakes,
        timeout=hook.timeout,
        skill=ref(ctx, links, owner) if owner else None,
        more=_more(code, label, settings),
        code=code,
        code_label=label,
        settings=settings,
    )


def _run(plugin: Plugin, hook: Hook) -> HookRun:
    match hook.type:
        case "command" if hook.script:
            href = github_url(plugin, hook.script_path) if hook.script_path else None
            key = hook.script_path or _command_line(hook)
            return HookRun("script", hook.script, href, key)
        case "command" if hook.command:
            line = _command_line(hook)
            return HookRun("code", _short(line), key=line)
        case "command":
            return HookRun("words", "No command")
        case "http" if hook.url:
            return HookRun("code", _short(hook.url), key=hook.url)
        case "http":
            return HookRun("words", "An address")
        case "mcp_tool" if hook.server or hook.tool:
            named = ": ".join(filter(None, [hook.server, hook.tool]))
            return HookRun("code", named, key=f"{named} {hook.settings}")
        case "mcp_tool":
            return HookRun("words", "An MCP tool")
        case "prompt":
            return HookRun("words", "A prompt to a model", key=hook.prompt or "")
        case "agent":
            return HookRun("words", "An agent", key=hook.prompt or "")
    return HookRun("code", hook.type, key=f"{hook.type} {hook.settings}")


def _how(hook: Hook, count: int, conditions: int) -> list[str]:
    kinds = {"http": "HTTP request", "mcp_tool": "MCP tool"}
    how = [kinds[hook.type]] if hook.type in kinds else []
    if hook.model:
        how.append(f"Model {hook.model}")
    if count > 1:
        how.append(
            f"{count} hooks, one for each condition" if count == conditions else f"{count} hooks"
        )
    if hook.timeout is not None:
        how.append(seconds(hook.timeout))
    if hook.rewakes:
        how.append("In the background, then tells Claude")
    elif hook.background:
        how.append("In the background")
    return how


def _command_line(hook: Hook) -> str:
    return " ".join([hook.command or "", *(shlex.quote(arg) for arg in hook.args)])


def _short(text: str) -> str:
    """A text in one line, without its middle when it is long: the ends tell more apart."""
    line = " ".join(text.split())
    if len(line) <= _SHORT:
        return line
    half = _SHORT // 2
    return f"{line[:half].rstrip()} … {line[-half:].lstrip()}"


def _code(hook: Hook) -> tuple[str | None, str]:
    if hook.command:
        return _command_line(hook), "command"
    if hook.prompt:
        return hook.prompt, "prompt"
    return None, ""


def _more(code: str | None, label: str, settings: list[tuple[str, str]]) -> str | None:
    if code is None:
        return "Settings" if settings else None
    return f"Full {label} and settings" if settings else f"Full {label}"
