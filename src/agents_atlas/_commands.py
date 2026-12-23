"""Finds the commands of other repositories that a skill runs, from the config rules."""

import re
from collections.abc import Sequence

from ._config import CommandRule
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
        pattern = re.compile(rf"(?<![\w./-]){re.escape(rule.prefix)} +([a-z][\w-]*)")
        for number, line, code in _code(text):
            for name in pattern.findall(code):
                command = f"{rule.prefix} {name}"
                found.setdefault(command, _command(rule, name, number, line))
    return tuple(sorted(found.values(), key=lambda item: (item.line, item.command)))


def _command(rule: CommandRule, name: str, number: int, line: str) -> Command:
    folder = rule.folders.get(name)
    url = f"https://github.com/{rule.repository}"
    if folder:
        url = f"{url}/tree/HEAD/{folder}"
    return Command(
        f"{rule.prefix} {name}", rule.repository, folder, url, number, line.strip()[:_EXCERPT]
    )


def _code(text: str) -> list[tuple[int, str, str]]:
    """List `(line number, line, code in it)`."""
    result = []
    fenced = False
    for number, line in enumerate(text.split("\n"), start=1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif fenced:
            result.append((number, line, line))
        else:
            result.extend((number, line, code) for code in re.findall(r"`([^`]+)`", line))
    return result
