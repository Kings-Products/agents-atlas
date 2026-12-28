"""The arithmetic the drawings share: heights of the nodes, their places and the lines.

`static/flow.js` repeats the vertical part when nodes are filtered out, so the two must stay alike.
"""

import re
from dataclasses import dataclass
from math import ceil

TOP = 45
GAP = 8
BOTTOM = 24
HEAD = 14
LINE = 20.3
# A browser may break a line after a space, or after a hyphen that a digit does not follow.
_BREAKS = re.compile(r"(?<= )|(?<=-)(?!\d)")


@dataclass(frozen=True, slots=True)
class Wire:
    """A line of a drawing: every place where one node calls, runs or only mentions another."""

    ident: str
    kind: str
    source: int | str
    """The number of a node, or the id of one of the drawing of hooks."""
    target: int | str
    path: str
    tip: str | None
    x: str
    """The horizontal positions of the path, for the script to redraw it."""
    offsets: str
    label: str
    href: str | None
    hidden: bool
    """The page starts with one of its ends hidden."""


def wrapped(name: str, chars: int) -> int:
    """How many lines a name takes in a node that fits `chars` characters in one."""
    lines, used = 1, 0
    for part in _BREAKS.split(name):
        length = len(part.rstrip())
        if used and used + length > chars:
            lines, used = lines + 1, 0
        if length > chars:
            lines += ceil(length / chars) - 1
            used = (length - 1) % chars + 1
        else:
            used += len(part)
    return lines


def stack(heights: dict[str, list[float]]) -> tuple[dict[str, list[float]], float]:
    """The top of every node, each column spread over the height of the tallest one."""
    inner = max(sum(h) + GAP * max(len(h) - 1, 0) for h in heights.values())
    tops: dict[str, list[float]] = {}
    for kind, found in heights.items():
        tops[kind] = []
        if not found:
            continue
        free = inner - sum(found) - GAP * (len(found) - 1)
        y = TOP + free / (2 * len(found))
        for tall in found:
            tops[kind].append(y)
            y += tall + GAP + free / len(found)
    return tops, inner
