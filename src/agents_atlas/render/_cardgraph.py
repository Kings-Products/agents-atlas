"""A graph of cards: columns by dependency, numbered steps and edges that carry values.

The module knows nothing about what the cards stand for. It takes cards, their steps and tags and
the edges between them, and gives `templates/partials/cardgraph.html` what to draw; the edges are
drawn by `static/cardgraph.js` from the measured cards, styled by `static/cardgraph.css`. Every
text is plain: the template escapes it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

_MIN_WIDTH = 212
_MAX_WIDTH = 300
_SINGLE_WIDTH = 360
_CHAR_WIDTH = 8.6
_PADDING = 32
_MARKER = 18
_LANE = 28
_LANE_FIRST = 14


class LegendKind(StrEnum):
    """What a legend entry shows a sample of."""

    TAG = "tag"
    LINE = "line"
    VALUE = "value"


@dataclass(frozen=True, slots=True)
class Part:
    """A piece of a line: a text, maybe code, maybe a link."""

    text: str
    href: str | None = None
    code: bool = False


@dataclass(frozen=True, slots=True)
class Detail:
    """A line of a card or step; an empty label shows the parts alone."""

    label: str
    parts: tuple[Part, ...]


@dataclass(frozen=True, slots=True)
class Tag:
    """A small mark on a card or step, explained by `legend`."""

    text: str
    legend: str
    title: str = ""


@dataclass(frozen=True, slots=True)
class Step:
    """A numbered step of a card."""

    text: str
    uses: Part | None = None
    tags: tuple[Tag, ...] = ()
    details: tuple[Detail, ...] = ()


@dataclass(frozen=True, slots=True)
class Card:
    """A card; `key` is what the edges name it by."""

    key: str
    title: str
    description: str | None = None
    tags: tuple[Tag, ...] = ()
    details: tuple[Detail, ...] = ()
    steps: tuple[Step, ...] = ()


@dataclass(frozen=True, slots=True)
class Edge:
    """A dependency: `target` comes after `source`, which may pass it values."""

    source: str
    target: str
    values: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Node:
    """A card placed in the graph."""

    card: Card
    number: int
    column: int
    needs: tuple[int, ...]
    """Numbers of the cards it comes after."""
    links: tuple[Detail, ...]
    """What it needs, receives and passes on, in words."""


@dataclass(frozen=True, slots=True)
class LegendItem:
    """An entry of the legend; `text` is the tag of a `TAG` entry."""

    kind: LegendKind
    label: str
    text: str = ""


@dataclass(frozen=True, slots=True)
class CardGraph:
    """Everything the template draws."""

    nodes: tuple[Node, ...]
    columns: tuple[tuple[Node, ...], ...]
    width: int
    style: str
    """The custom properties the script reads."""
    edges: list[dict]
    """The edges that carry values, with the numbers of their cards."""
    legend: tuple[LegendItem, ...]
    order: str
    """The titles in column order, for who does not see the drawing."""


def build_card_graph(cards: Sequence[Card], edges: Sequence[Edge]) -> CardGraph:
    """Lay the cards out in columns, one after the deepest card each depends on.

    An edge that names no card is ignored, and so is, for the columns, one that closes a cycle.

    Args:
        cards: In the order they take inside a column.
        edges: Who comes after whom.
    """
    numbers = {card.key: number for number, card in enumerate(cards)}
    found = [e for e in edges if e.source in numbers and e.target in numbers]
    before = {card.key: [e.source for e in found if e.target == card.key] for card in cards}
    depth = _depths(before)
    drawn = [e for e in found if depth[e.source] < depth[e.target]]
    nodes = tuple(
        Node(
            card=card,
            number=number,
            column=depth[card.key],
            needs=tuple(numbers[e.source] for e in drawn if e.target == card.key),
            links=_links(card.key, found, cards, numbers),
        )
        for number, card in enumerate(cards)
    )
    count = max(depth.values(), default=0) + 1
    columns = tuple(tuple(n for n in nodes if n.column == at) for at in range(count))
    width = _width(cards)
    style = (
        f"--cg-cols: repeat({count}, {width}px); --cg-w: {width}px; "
        f"--cg-lane: {_LANE}px; "
        f"--cg-lane-first: {_LANE_FIRST}px; --cg-marker: {_MARKER}px"
    )
    passed = [
        {"from": numbers[e.source], "to": numbers[e.target], "values": list(e.values)}
        for e in drawn
        if e.values
    ]
    return CardGraph(
        nodes=nodes,
        columns=columns,
        width=width,
        style=style,
        edges=passed,
        legend=_legend(cards, bool(drawn), bool(passed)),
        order=", ".join(node.card.title for column in columns for node in column),
    )


def _depths(before: dict[str, list[str]]) -> dict[str, int]:
    depth: dict[str, int] = {}
    started: set[str] = set()
    for root in before:
        if root in started:
            continue
        started.add(root)
        stack = [(root, iter(before[root]))]
        while stack:
            key, pending = stack[-1]
            for other in pending:
                if other not in started:
                    started.add(other)
                    stack.append((other, iter(before[other])))
                    break
            else:
                done = [depth[other] for other in before[key] if other in depth]
                depth[key] = 1 + max(done) if done else 0
                stack.pop()
    return depth


def _links(
    key: str, edges: Sequence[Edge], cards: Sequence[Card], numbers: dict[str, int]
) -> tuple[Detail, ...]:
    def title(other: str) -> str:
        return cards[numbers[other]].title

    found = []
    needs = [title(e.source) for e in edges if e.target == key]
    if needs:
        found.append(Detail("Needs", (Part(", ".join(needs)),)))
    found += [
        Detail(f"Receives from {title(e.source)}", (Part(", ".join(e.values)),))
        for e in edges
        if e.target == key and e.values
    ]
    found += [
        Detail(f"Passes to {title(e.target)}", (Part(", ".join(e.values)),))
        for e in edges
        if e.source == key and e.values
    ]
    return tuple(found)


def _width(cards: Sequence[Card]) -> int:
    if len(cards) == 1:
        return _SINGLE_WIDTH
    longest = max((len(card.title) for card in cards), default=0)
    return max(_MIN_WIDTH, min(_MAX_WIDTH, int(longest * _CHAR_WIDTH + _PADDING)))


def _legend(cards: Sequence[Card], lines: bool, values: bool) -> tuple[LegendItem, ...]:
    tags: dict[str, Tag] = {}
    for card in cards:
        for tag in (*card.tags, *(tag for step in card.steps for tag in step.tags)):
            tags.setdefault(tag.text, tag)
    found = [LegendItem(LegendKind.TAG, tag.legend, tag.text) for tag in tags.values()]
    if lines:
        found.append(LegendItem(LegendKind.LINE, "comes after"))
    if values:
        found.append(LegendItem(LegendKind.VALUE, "value passed on"))
    return tuple(found)
