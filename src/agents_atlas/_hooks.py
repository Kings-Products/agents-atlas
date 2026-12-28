"""Reads the hooks of a plugin and of the front matter of its skills.

A plugin adds `hooks/hooks.json`, what the `hooks` key of its manifest holds (a path, a map by
event, or a list of both) and the `hooks` map of its marketplace entry, whose entries take the
place of the manifest's for an event both declare. A file of another shape, such as one that only
has `modules`, has no hooks. Nothing of a hook is ever run.
"""

import json
import math
import posixpath
import re
import shlex
import stat
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from ._address import address, without_secrets
from ._discovery import MARKETPLACE_FILE, PLUGIN_FILE, Layout
from ._files import FileError, Tree
from ._unicode import clean, clean_tree
from .model import Hook

HOOKS_FILE = "hooks/hooks.json"
_SECRET_KEYS = frozenset({"headers", "env", "environment"})
_ADDRESS_KEYS = ("url", "uri")
# What one file may add to the site: aliases let a small file declare gigabytes.
_MAX_HOOKS = 200
_MAX_FILE_CHARS = 500_000
_MAX_TEXT = 10_000
_MAX_ARGS = 100
_MAX_DEPTH = 20
_MAX_VALUES = 2000
_ROOT = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT(?::-[^}]*)?\}|\$CLAUDE_PLUGIN_ROOT\b")
_SCRIPT_END = re.compile(r"\.(bash|bat|cjs|cmd|js|mjs|php|pl|ps1|py|rb|sh|ts|zsh)$", re.IGNORECASE)
_OPERATOR = re.compile(r"[();<>|&]+")
_ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*=")
_INTERPRETERS = re.compile(
    r"(ba|z|da)?sh|node|python(\d+(\.\d+)?)?|ruby|perl|php|deno|bun|tsx|pwsh|powershell"
)
_SHELLS = re.compile(r"(ba|z|da)?sh")
# A group of short options holding one of these takes code or a module, not a script.
_SHELL_CODE = re.compile(r"-[A-Za-z]*c[A-Za-z]*")
_OTHER_CODE = re.compile(r"-[A-Za-z]*[cemp]|-[Cc]ommand|--eval|--print")
# Their value is a file too, so which one is the script is not certain.
_VALUE_OPTIONS = frozenset(
    {"-r", "--require", "--import", "--loader", "--experimental-loader", "--rcfile", "--init-file"}
)
_PREFIXES = frozenset(
    {"if", "then", "else", "elif", "do", "while", "!", "{", "exec", "env", "nohup", "time", "sudo"}
)
_RUNNERS = frozenset({"npx", "bunx"})
_RUN_RUNNERS = frozenset({"uv", "poetry", "pipenv", "deno", "bun"})

_Entry = tuple[str, str | None, dict[str, Any]]
"""The event, the matcher and the handler of one hook as declared."""


def plugin_hooks(tree: Tree, plugin: str, folder: str, layout: Layout) -> list[Hook]:
    """Every hook of a plugin, in the order of its files; a bad part is reported and left out.

    Args:
        tree: The repository that holds the plugin.
        plugin: Its name.
        folder: Its folder inside the tree, empty for the root.
        layout: What its manifest and entry declare.
    """
    reader = _Reader(tree, folder)
    manifest_file = posixpath.join(folder, PLUGIN_FILE)
    found: list[tuple[str, _Entry]] = []
    default = posixpath.join(folder, HOOKS_FILE)
    if tree.exists(default):
        found += reader.file(default)
    found_manifest = reader.declared(plugin, layout.manifest_hooks, manifest_file, default)
    entry = reader.inline(layout.entry_hooks, MARKETPLACE_FILE, f"plugin {plugin}: ")
    declared = layout.entry_hooks if isinstance(layout.entry_hooks, dict) else {}
    replaced = {clean(str(event)) for event in declared}
    found += [item for item in found_manifest if item[1][0] not in replaced]
    found += entry
    return [reader.hook(source, item) for source, item in found]


def front_matter_hooks(tree: Tree, path: str, folder: str, value: Any) -> tuple[Hook, ...]:
    """The hooks of the front matter of a skill or command.

    Args:
        tree: The repository.
        path: The file with the front matter.
        folder: The folder of its plugin, which the scripts are relative to.
        value: The `hooks` of the front matter.
    """
    reader = _Reader(tree, folder)
    return tuple(reader.hook(source, item) for source, item in reader.inline(value, path))


class _Reader:
    def __init__(self, tree: Tree, folder: str) -> None:
        self.tree = tree
        self.folder = folder
        self._budgets: dict[str, _Budget] = {}

    def file(self, path: str) -> list[tuple[str, _Entry]]:
        """The hooks of a JSON file that wraps its map by event in `hooks`."""
        if self.tree.excluded(path):
            return []
        try:
            data = clean_tree(json.loads(self.tree.text(path)))
        except FileError as error:
            self.tree.report(path, str(error))
            return []
        except (ValueError, RecursionError) as error:
            self.tree.report(path, f"invalid JSON: {error}")
            return []
        if not isinstance(data, dict):
            self.tree.report(path, "not a JSON object")
            return []
        return self.inline(data.get("hooks"), path)

    def declared(
        self, plugin: str, value: Any, where: str, default: str
    ) -> list[tuple[str, _Entry]]:
        """The hooks of the `hooks` key of a manifest: a path, a map or a list of them."""
        found = []
        read = set()
        for item in value if isinstance(value, list) else [value]:
            if not isinstance(item, str):
                found += self.inline(item, where)
                continue
            path = PurePosixPath(item)
            if not item or path.is_absolute() or ".." in path.parts:
                self.tree.report(where, f"plugin {plugin}: hooks path is not inside the plugin")
                continue
            if not item.startswith("./"):
                self.tree.report(where, f"plugin {plugin}: hooks path {item!r} must start with ./")
            file = posixpath.join(self.folder, path.as_posix())
            if file == default:
                self.tree.report(
                    where, f"plugin {plugin}: {HOOKS_FILE} is loaded without being listed"
                )
            elif file not in read:
                read.add(file)
                found += self.file(file)
        return found

    def inline(self, value: Any, where: str, prefix: str = "") -> list[tuple[str, _Entry]]:
        """The hooks of a map of events to their entries; nothing for no map at all."""
        if value is None:
            return []
        if not isinstance(value, dict):
            self.tree.report(where, f"{prefix}hooks is not a map of events")
            return []
        return [(where, item) for item in self._within_limits(value, where, prefix)]

    def _within_limits(self, events: dict[str, Any], where: str, prefix: str) -> list[_Entry]:
        """The hooks of one map that fit in what is left of its file; the rest is reported."""
        found: list[_Entry] = []
        budget = self._budgets.setdefault(where, _Budget(_MAX_HOOKS, _MAX_FILE_CHARS))
        for event, matcher, handler in self._entries(events, where, prefix):
            if budget.full:
                break
            entry = budget.entry(event, matcher, handler)
            if entry:
                found.append(entry)
            else:
                self.tree.report(
                    where,
                    f"{prefix}hooks: only the first {budget.kept} are shown, as a file is read up "
                    f"to {_MAX_HOOKS} hooks and {_MAX_FILE_CHARS} characters; the rest, starting "
                    f"in {event[:60]}, is left out",
                )
        if budget.cut:
            self.tree.report(where, f"{prefix}hooks: values too long or too deep are cut at …")
        return found

    def _entries(self, events: dict[str, Any], where: str, prefix: str) -> Iterator[_Entry]:
        for event, matchers in events.items():
            name = clean(str(event))
            said = f"{prefix}hooks of {name}"
            if not isinstance(matchers, list):
                self.tree.report(where, f"{said} are not a list")
                continue
            for entry in matchers:
                handlers = entry.get("hooks") if isinstance(entry, dict) else None
                if not isinstance(handlers, list):
                    self.tree.report(where, f"{said}: an entry has no list of hooks")
                    continue
                matcher = entry.get("matcher")
                if matcher is not None and not isinstance(matcher, str):
                    self.tree.report(where, f"{said}: a matcher is not a text")
                    continue
                for handler in handlers:
                    if isinstance(handler, dict) and _text(handler.get("type")):
                        yield name, clean(matcher) if matcher else None, handler
                    else:
                        self.tree.report(where, f"{said}: a hook has no type")

    def hook(self, source: str, entry: _Entry) -> Hook:
        """The model of one declared hook."""
        event, matcher, handler = entry
        kind = _text(handler.get("type"))
        rest = dict(handler)
        del rest["type"]
        texts = {key: self._take_text(rest, key) for key in _text_keys(kind)}
        command = texts.get("command")
        args = rest.get("args")
        if command and isinstance(args, list) and all(isinstance(item, str) for item in args):
            del rest["args"]
        else:
            args = []
        timeout = rest.get("timeout")
        if _is_number(timeout):
            del rest["timeout"]
        else:
            timeout = None
        flags = {key: rest.get(key) is True for key in ("async", "asyncRewake")}
        for key, on in flags.items():
            if on:
                del rest[key]
        script = _script_of(command, args, self._is_file) if command else None
        url = texts.get("url")
        return Hook(
            event=event,
            matcher=matcher,
            type=kind,
            condition=self._take_text(rest, "if"),
            command=command,
            args=tuple(args),
            url=address(url) if url else None,
            server=texts.get("server"),
            tool=texts.get("tool"),
            prompt=texts.get("prompt"),
            model=texts.get("model"),
            timeout=timeout,
            background=flags["async"],
            rewakes=flags["asyncRewake"],
            settings=_settings(rest),
            script=posixpath.basename(script.path) if script else None,
            script_path=self._in_repository(script.path) if script and script.rooted else None,
            source=clean(source),
        )

    def _take_text(self, rest: dict[str, Any], key: str) -> str | None:
        """Take a key out of a handler when it is a text; anything else stays a setting."""
        value = rest.get(key)
        if not (isinstance(value, str) and value.strip()):
            return None
        del rest[key]
        return clean(value.strip())

    def _is_file(self, script: str) -> bool:
        return self._in_repository(script) is not None

    def _in_repository(self, script: str) -> str | None:
        """The path from the root of a script of the plugin that is a file of it."""
        path = posixpath.normpath(posixpath.join(self.folder, script))
        if self.tree.excluded(path):
            return None
        found = self.tree.info(path)
        return clean(path) if found and stat.S_ISREG(found.st_mode) else None


def _text_keys(kind: str) -> tuple[str, ...]:
    """The keys of a handler that the model keeps apart, by type."""
    return {
        "command": ("command",),
        "http": ("url",),
        "mcp_tool": ("server", "tool"),
        "prompt": ("prompt", "model"),
        "agent": ("prompt", "model"),
    }.get(kind, ())


@dataclass(frozen=True, slots=True)
class _Script:
    path: str
    rooted: bool
    """Whether it is written below the plugin's root; else it is relative to where the hook runs."""


def _script_of(command: str, args: list[str], is_file: Callable[[str], bool]) -> _Script | None:
    """The script a command runs, or None when that cannot be told for sure.

    It is what a part of the command runs, directly or through an interpreter, and the scripts
    handed right after it, which a wrapper runs in turn. A file below the plugin's root wins over
    any other, and two different ones leave it untold.
    """
    segments = _segments(command, args)
    if segments is None:
        return None
    rooted, others = set(), set()
    for words in segments:
        script = _script_of_segment(words, is_file)
        if script:
            (rooted if script.rooted else others).add(script)
    found = rooted or others
    return found.pop() if len(found) == 1 else None


def _segments(command: str, args: list[str]) -> list[list[str]] | None:
    """The words of each command of a command line, without its redirections and comments."""
    command = _ROOT.sub("${CLAUDE_PLUGIN_ROOT}", command)
    if args:
        return [[command, *args]]
    # The lines of a here-document read like commands and are not.
    if "<<" in command:
        return None
    words: list[str] = []
    for line in command.splitlines():
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = ""
        try:
            tokens = list(lexer)
        except ValueError:
            return None
        comment = next((i for i, token in enumerate(tokens) if token.startswith("#")), None)
        words += [*tokens[:comment], ";"]
    segments: list[list[str]] = [[]]
    skip = False
    for word in words:
        if _OPERATOR.fullmatch(word):
            skip = "<" in word or ">" in word
            if not skip:
                segments.append([])
            elif segments[-1] and segments[-1][-1].isdigit():
                segments[-1].pop()
        elif skip:
            skip = False
        else:
            segments[-1].append(word)
    return segments


def _script_of_segment(words: list[str], is_file: Callable[[str], bool]) -> _Script | None:
    words = list(words)
    while words and (words[0] in _PREFIXES or _ASSIGNMENT.match(words[0])):
        del words[0]
    if len(words) > 1 and words[0] in _RUNNERS:
        del words[0]
    elif len(words) > 2 and words[0] in _RUN_RUNNERS and words[1] == "run":
        del words[:2]
    if not words:
        return None
    program = posixpath.basename(words[0])
    if _INTERPRETERS.fullmatch(program):
        del words[0]
        code = _SHELL_CODE if _SHELLS.fullmatch(program) else _OTHER_CODE
        while words and words[0].startswith("-"):
            option = words.pop(0)
            if code.fullmatch(option) or option in _VALUE_OPTIONS:
                return None
    elif "/" not in words[0]:
        return None
    script = _as_script(words[0], is_file) if words else None
    for word in words[1:] if script else []:
        handed = _as_script(word, is_file)
        if not (handed and handed.rooted and _SCRIPT_END.search(handed.path)):
            break
        script = handed
    return script


def _as_script(word: str, is_file: Callable[[str], bool]) -> _Script | None:
    """The word as a script: a path with a script's extension, or a file of the plugin."""
    rooted = _ROOT.match(word)
    path = word[rooted.end() :].lstrip("/") if rooted else word.removeprefix("./")
    if not posixpath.basename(path) or "://" in path:
        return None
    if not (_SCRIPT_END.search(path) or (rooted and is_file(path))):
        return None
    return _Script(clean(path), bool(rooted))


class _Budget:
    """What one file may still add, over all its maps, and what of it was cut or left out."""

    def __init__(self, hooks: int, characters: int) -> None:
        self.hooks = hooks
        self.left = characters
        self.kept = 0
        self.cut = False
        self.full = False
        """Whether a hook did not fit, which ends the reading of the file."""

    def entry(self, event: str, matcher: str | None, handler: dict[str, Any]) -> _Entry | None:
        """A hook bounded in size, or None when it does not fit whole in what is left."""
        if self.kept < self.hooks:
            entry = (
                self.text(event),
                self.text(matcher) if matcher else None,
                self.handler(handler),
            )
            if self.left >= 0:
                self.kept += 1
                return entry
        self.full = True
        return None

    def text(self, value: str) -> str:
        """A text up to the limit of one value, counted against what is left."""
        kept = value[:_MAX_TEXT]
        self.left -= len(kept)
        if len(kept) == len(value):
            return value
        self.cut = True
        return f"{kept}…"

    def name(self, key: object) -> str:
        """The name of a key, which may be an address with credentials."""
        return clean(self.text(without_secrets(str(key))))

    def handler(self, handler: dict[str, Any]) -> dict[str, Any]:
        """A copy of a handler bounded in size, without the secrets it may hold."""
        values = [_MAX_VALUES]
        copy = {}
        for key, value in handler.items():
            if key == "args" and isinstance(value, list) and len(value) > _MAX_ARGS:
                value = value[:_MAX_ARGS]
                self.cut = True
            name = self.name(key)
            if _as_written(handler, key, value):
                copy[name] = (
                    [clean(self.text(item)) for item in value]
                    if isinstance(value, list)
                    else clean(self.text(value))
                )
            else:
                copy[name] = self._safe(str(key), value, values, 0, False)
        return copy

    def _safe(self, key: str, value: Any, values: list[int], depth: int, url: bool) -> Any:
        """A value with only the names of headers and variables, and addresses without secrets."""
        values[0] -= 1
        if values[0] < 0 or depth > _MAX_DEPTH or self.left < 0:
            self.cut = True
            return "…"
        name = key.strip().lower()
        url = url or name.endswith(_ADDRESS_KEYS)
        if name in _SECRET_KEYS:
            held = value if isinstance(value, dict) else ()
            names = ", ".join(clean(without_secrets(str(n))) for n in held)
            return f"{self.text(names)} (values not shown)" if names else "(not shown)"
        if isinstance(value, dict | list):
            return self._safe_items(key, value, values, depth, url)
        if isinstance(value, str):
            if url:
                return clean(self.text(address(value) or "(not shown)"))
            return clean(self.text(without_secrets(value)))
        if isinstance(value, float) and not math.isfinite(value):
            return str(value)
        return value

    def _safe_items(
        self, key: str, value: dict | list, values: list[int], depth: int, url: bool
    ) -> Any:
        """The items that still fit, followed by … when some do not."""
        room = max(values[0], 0)
        more = len(value) > room
        self.cut = self.cut or more
        if isinstance(value, dict):
            kept = {
                self.name(k): self._safe(str(k), item, values, depth + 1, url)
                for k, item in list(value.items())[:room]
            }
            return {**kept, "…": "…"} if more else kept
        found = [self._safe(key, item, values, depth + 1, url) for item in value[:room]]
        return [*found, "…"] if more else found


def _as_written(handler: dict[str, Any], key: str, value: Any) -> bool:
    """Whether a value is what the hook runs, so no address in it is rewritten."""
    if key == "args":
        return isinstance(value, list) and all(isinstance(item, str) for item in value)
    if key == "url":
        # The model builder cleans the address of an HTTP hook on its own.
        return isinstance(value, str) and handler.get("type") == "http"
    return key in ("type", "command", "prompt", "if") and isinstance(value, str)


def _settings(rest: dict[str, Any]) -> tuple[tuple[str, str], ...]:
    """The keys of a handler with their values as text."""
    return tuple(
        (
            key,
            value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str),
        )
        for key, value in rest.items()
    )


def _is_number(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    return isinstance(value, int) or math.isfinite(value)


def _text(value: Any) -> str:
    return clean(value.strip()) if isinstance(value, str) else ""
