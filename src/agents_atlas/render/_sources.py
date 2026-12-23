"""Sections of a skill or agent file kept with their Markdown, for the pages to show."""

import re

from markdown_it import MarkdownIt

from .. import _markdown
from .._plugin import _INPUT, _LIMITS, _OUTPUT

_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])[ \t]+")


def limits(body: str) -> list[str]:
    """The entries of the section of what an item never does, as written."""
    lines = _markdown.lines(body)
    return _entries(_markdown.section_text(_markdown.section(lines, _LIMITS, steps_too=False)))


def inputs(body: str) -> list[str]:
    """The entries of the input section, as written."""
    lines = _markdown.lines(body)
    return _entries(_markdown.section_text(_markdown.section(lines, _INPUT)))


def outputs(body: str) -> str:
    """The output section, as written."""
    lines = _markdown.lines(body)
    return _markdown.section_text(_markdown.section(lines, _OUTPUT))


def _entries(text: str) -> list[str]:
    """The top-level list entries of a text, each with what is indented below it."""
    rows = text.split("\n")
    entries = []
    for token in MarkdownIt("commonmark", {"html": False}).parse(text):
        if token.type == "list_item_open" and token.level == 1 and token.map:
            start, end = token.map
            first = rows[start]
            marker = _MARKER.match(first)
            width = marker.end() if marker else 0
            rest = [
                row[min(width, len(row) - len(row.lstrip())) :] for row in rows[start + 1 : end]
            ]
            entries.append("\n".join([first[width:], *rest]).strip())
    return entries
