"""Finds the commands of other repositories that a skill runs, from the config rules."""

import re
from collections.abc import Sequence
from urllib.parse import quote

from . import _markdown
from ._config import COMMAND_NAME, CommandRule
from .model import Command

_EXCERPT = 200


def find_commands(text: str, rules: Sequence[CommandRule]) -> tuple[Command, ...]:
    """List the commands named in inline code or code blocks, each at its first line.

    Prose is not scanned, so a prefix that is also an ordinary word makes no false command.

    Args:
        text: The whole skill file.
        rules: The `commands` of the config, in order; the first rule to name a command wins.
    """
    found: dict[str, Command] = {}
    for rule in rules:
        pattern = re.compile(rf"(?<![\w./-]){re.escape(rule.prefix)} +({COMMAND_NAME})")
        for number, line, start, code in _code(text):
            for match in pattern.finditer(code):
                name = match[1]
                if name in rule.ignore:
                    continue
                command = f"{rule.prefix} {name}"
                excerpt = _excerpt(line, start + match.start(), start + match.end())
                found.setdefault(command, _command(rule, name, number, excerpt))
    return tuple(sorted(found.values(), key=lambda item: (item.line, item.command)))


def _excerpt(line: str, start: int, end: int) -> str:
    """The start of the line, or a part further in when the command is past it."""
    indent = len(line) - len(line.lstrip())
    text = line.strip()
    start, end = start - indent, end - indent
    if end <= _EXCERPT:
        return text[:_EXCERPT]
    first = max(0, min(start, end - _EXCERPT // 2))
    return f"…{text[first : first + _EXCERPT - 1]}"


def _command(rule: CommandRule, name: str, number: int, excerpt: str) -> Command:
    folder = rule.folders.get(name)
    url = f"https://github.com/{rule.repository}"
    if folder:
        url = f"{url}/tree/HEAD/{quote(folder)}"
    return Command(f"{rule.prefix} {name}", rule.repository, folder, url, number, excerpt)


def _code(text: str) -> list[tuple[int, str, int, str]]:
    """List `(line number, line, where the code starts in it, code)`."""
    result = []
    for line in _markdown.lines(text):
        if line.fenced:
            result.append((line.number, line.text, 0, line.text))
            continue
        spans = re.finditer(r"`([^`]+)`", line.text)
        result.extend((line.number, line.text, span.start(1), span[1]) for span in spans)
    return result
