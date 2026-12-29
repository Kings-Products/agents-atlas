"""YAML loading that never raises past `ParseError`, front matter, and JSON-safe values.

Plain scalars follow YAML 1.2 (core schema): `on`, `off`, `yes` and `no` are strings. Claude Code
accepts front matter that strict YAML rejects, typically a `description` holding `: ` unquoted, so
`split_front_matter` then falls back to reading one `key: value` per line and reports why.
"""

import datetime
import math
import re
from dataclasses import dataclass
from typing import Any, ClassVar

import yaml

from ._unicode import clean

# The C loader is several times faster; the pure Python one is the fallback when libyaml is absent.
_BaseLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

_BOOL = re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$")
_INT = re.compile(r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$")
_FLOAT = re.compile(
    r"^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
    r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$"
)
_FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*$\n?", re.DOTALL | re.MULTILINE)
_KEY = re.compile(r"^([A-Za-z_][\w-]*):(?:[ \t]+(.*)|[ \t]*)$")
_BLOCK_MARKERS = ("", "|", ">", "|-", ">-", "|+", ">+")

_REPLACED_TAGS = frozenset(
    {
        "tag:yaml.org,2002:bool",
        "tag:yaml.org,2002:int",
        "tag:yaml.org,2002:float",
        "tag:yaml.org,2002:timestamp",
        "tag:yaml.org,2002:value",
        "tag:yaml.org,2002:merge",
    }
)

# A tree that aliases expand past this many values is an attack, not a plugin file.
MAX_NODES = 500_000
MAX_DEPTH = 200


class ParseError(Exception):
    """A file that cannot be used; the message is the reason reported in `skipped`."""


def _construct_int(loader: yaml.SafeLoader, node: yaml.Node) -> int:
    """Build an int from a YAML 1.2 core integer: decimal with any leading zeros, `0o` or `0x`.

    Raises:
        ValueError: The number has more digits than the interpreter can write as text.
    """
    text = str(loader.construct_scalar(node))
    if text[:2] in ("0o", "0x"):
        number = int(text[2:], 8 if text[1] == "o" else 16)
    else:
        number = int(text, 10)
    # Base 8 and 16 parse past the digit limit, and printing the number later would then crash.
    str(number)
    return number


def _core_resolvers() -> dict[str, list[tuple[str, re.Pattern[str]]]]:
    """Copy the base loader's implicit resolvers without the YAML 1.1 ones that 1.2 changed."""
    copied = {}
    for first, resolvers in _BaseLoader.yaml_implicit_resolvers.items():
        kept = [item for item in resolvers if item[0] not in _REPLACED_TAGS]
        if kept:
            copied[first] = kept
    return copied


class _Yaml12Loader(_BaseLoader):
    """A safe loader whose implicit scalars (bool, int, float, null) follow YAML 1.2 core."""

    yaml_implicit_resolvers = _core_resolvers()


def _register_implicit(tag: str, pattern: re.Pattern[str], first: str) -> None:
    """Resolve plain scalars that match `pattern` and start with one of `first` to `tag`."""
    for char in first:
        _Yaml12Loader.yaml_implicit_resolvers.setdefault(char, []).append((tag, pattern))


class _TextLoader(_BaseLoader):
    """A safe loader that keeps every plain scalar as the text the file writes."""

    yaml_implicit_resolvers: ClassVar = {}


# An explicit `!!int` would still build a number, which can be too long to write back as text.
for _tag in ("bool", "int", "float"):
    _TextLoader.add_constructor(f"tag:yaml.org,2002:{_tag}", _BaseLoader.construct_scalar)


_register_implicit("tag:yaml.org,2002:bool", _BOOL, "tTfF")
_register_implicit("tag:yaml.org,2002:int", _INT, "-+0123456789")
_register_implicit("tag:yaml.org,2002:float", _FLOAT, "-+0123456789.")
_Yaml12Loader.add_constructor("tag:yaml.org,2002:int", _construct_int)


def load_yaml(text: str, scalars_as_text: bool = False) -> Any:
    """Parse YAML text with the YAML 1.2 rules.

    Args:
        text: The document.
        scalars_as_text: Keep `1.10`, `007`, `true` or `null` as the file writes them, instead of
            reading a number, a boolean or nothing.

    Raises:
        ParseError: The text is not valid YAML, or is nested too deeply to read.
    """
    try:
        _check_depth(text)
        return yaml.load(text, Loader=_TextLoader if scalars_as_text else _Yaml12Loader)
    except yaml.YAMLError as error:
        message = str(error).strip()
        detail = message.splitlines()[0] if message else type(error).__name__
        raise ParseError(f"invalid YAML: {detail}") from error
    except (RecursionError, ValueError) as error:
        raise ParseError(f"unreadable: {error or type(error).__name__}") from error
    except (AttributeError, IndexError, KeyError, TypeError) as error:
        # A tag such as `!!bool maybe` makes the constructor of PyYAML fail this way.
        raise ParseError(f"unreadable: a value does not fit its tag ({error!r})") from error


def repeated_keys(text: str) -> list[str]:
    """The keys written more than once in one mapping of a text that `load_yaml` has read.

    Keys are compared as written. Loading keeps only the last one and says nothing.
    """
    pending = [yaml.compose(text, Loader=_TextLoader)]
    seen: set[int] = set()
    found: dict[str, None] = {}
    while pending:
        node = pending.pop()
        # An alias is the same node again: looking at each once keeps the walk as long as the file.
        if id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, yaml.MappingNode):
            keys: set[tuple[str, str]] = set()
            for key, value in node.value:
                pending.append(value)
                if not isinstance(key, yaml.ScalarNode):
                    continue
                if (key.tag, key.value) in keys:
                    found[clean(key.value)] = None
                keys.add((key.tag, key.value))
        elif isinstance(node, yaml.SequenceNode):
            pending.extend(node.value)
    return sorted(found)


def _check_depth(text: str) -> None:
    """Refuse a document nested past `MAX_DEPTH` before it is built.

    Building a tree recurses once per level, and a deep enough one overflows the C stack of the
    interpreter, which a `RecursionError` cannot catch. The events of the parser are flat, so
    counting their starts and ends costs no recursion.

    Raises:
        ParseError: The nesting is too deep.
        yaml.YAMLError: The text is not valid YAML.
    """
    loader = _Yaml12Loader(text)
    depth = 0
    try:
        while loader.check_event():
            event = loader.get_event()
            if isinstance(event, yaml.CollectionStartEvent):
                depth += 1
                if depth > MAX_DEPTH:
                    raise ParseError("nested too deeply")
            elif isinstance(event, yaml.CollectionEndEvent):
                depth -= 1
    finally:
        loader.dispose()


def jsonable(value: Any) -> Any:
    """Make a parsed YAML tree JSON-safe: string keys, ISO dates, finite numbers, plain values.

    Raises:
        ParseError: The tree contains itself through an alias, or aliases expand it past
            `MAX_NODES` values.
    """
    try:
        return _Converter().convert(value)
    except RecursionError as error:
        raise ParseError("nested too deeply") from error


class _Converter:
    """Converts one tree, counting values against alias bombs and watching the path for cycles."""

    def __init__(self) -> None:
        self._seen = 0
        self._path: set[int] = set()

    def convert(self, value: Any) -> Any:
        """Convert a value and everything below it."""
        self._seen += 1
        if self._seen > MAX_NODES:
            raise ParseError("aliases expand into too many values")
        if isinstance(value, dict | list | tuple | set):
            return self._container(value)
        if isinstance(value, datetime.date | datetime.datetime):
            return value.isoformat()
        if isinstance(value, float) and not math.isfinite(value):
            return _non_finite(value)
        if isinstance(value, str):
            return clean(value)
        if value is None or isinstance(value, int | float | bool):
            return value
        return str(value)

    def _container(self, value: dict[Any, Any] | list[Any] | tuple[Any, ...] | set[Any]) -> Any:
        if id(value) in self._path:
            raise ParseError("an alias refers to the node that contains it")
        self._path.add(id(value))
        try:
            if isinstance(value, dict):
                return {_text_key(key): self.convert(item) for key, item in value.items()}
            return [self.convert(item) for item in value]
        finally:
            self._path.discard(id(value))


def _non_finite(value: float) -> str:
    """Spell `.nan`, `.inf` and `-.inf` as YAML does, since JSON has no such numbers."""
    if math.isnan(value):
        return ".nan"
    return ".inf" if value > 0 else "-.inf"


def _text_key(key: Any) -> str:
    """Spell a mapping key the way YAML 1.2 would: `null`, booleans lower-case, else as text."""
    if key is None:
        return "null"
    if isinstance(key, bool):
        return "true" if key else "false"
    if isinstance(key, float) and not math.isfinite(key):
        return _non_finite(key)
    return clean(key if isinstance(key, str) else str(key))


@dataclass(frozen=True, slots=True)
class FrontMatter:
    """A Markdown file split into its front matter and its body."""

    data: dict[str, Any] | None
    """`None` when the file has no front matter."""
    body: str
    body_line: int
    """Line of the file where `body` starts, counted from 1."""
    error: str | None = None
    """Why strict YAML rejected the front matter, when `data` came from the tolerant reading."""


def split_front_matter(text: str) -> FrontMatter:
    """Split `text` into front matter and body; a front matter that is bad never raises."""
    found = _FRONT_MATTER.match(text)
    header, rest = (found[1], text[found.end() :]) if found else (None, text)
    body = rest.lstrip("\n")
    first = text.count("\n", 0, len(text) - len(body)) + 1
    body = body.rstrip()
    if header is None:
        return FrontMatter(None, body, first)
    try:
        data = load_yaml(header)
        if data is None:
            data = {}
        if not isinstance(data, dict):
            raise ParseError("front matter is not a YAML mapping")
        return FrontMatter(jsonable(data), body, first)
    except ParseError as error:
        return FrontMatter(_tolerant_mapping(header), body, first, str(error))


def _tolerant_mapping(header: str) -> dict[str, Any]:
    """Read one `key: value` per line; indented lines continue the key above them."""
    entries: list[tuple[str, str, list[str]]] = []
    for line in header.split("\n"):
        found = _KEY.match(line)
        if found:
            entries.append((found[1], (found[2] or "").strip(), []))
        elif entries and line.strip() and (line[0] in " \t" or line.startswith("- ")):
            entries[-1][2].append(line.strip())
    return {key: _tolerant_value(value, more) for key, value, more in entries}


def _tolerant_value(value: str, more: list[str]) -> Any:
    """Join a value with its continuation lines, or read them as a list."""
    if value in _BLOCK_MARKERS and more and all(line.startswith("- ") for line in more):
        return [_unquoted(line[2:].strip()) for line in more]
    if value in _BLOCK_MARKERS:
        return " ".join(more)
    return _unquoted(" ".join([value, *more]))


def _unquoted(value: str) -> str:
    """Drop one pair of quotes around the whole value."""
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value
