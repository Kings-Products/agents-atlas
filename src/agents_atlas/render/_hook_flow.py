"""The drawing of the hooks of a plugin: what happens, the hook it starts and what that runs.

Nothing calls a hook, so it has columns of its own, apart from the calls of skills and agents.
"""

import textwrap
from dataclasses import dataclass

from ..model import Plugin
from ._context import SiteContext
from ._geometry import BOTTOM, HEAD, LINE, TOP, Wire, stack, wrapped
from ._hooks import HookRow, HookRun, hook_count, hook_rows, moment_phrase, seconds, takes_tools
from ._links import PageLinks
from ._views import Ref

MAX_COLUMN = 60
MAX_LINES = 250
# Left edge and width of each column in a drawing 1070 wide, and in the narrower one of 730, both
# as percentages of the drawing.
_PLACES = {"moments": (32, 321), "hooks-col": (434, 260), "scripts-col": (777, 261)}
_NARROW = {"moments": (1.0, 33.0), "hooks-col": (39.0, 24.0), "scripts-col": (67.0, 32.0)}
_WIDTH = 1070
_WIDEST = 400
_MOMENT_CHARS, _HOOK_CHARS, _RUN_CHARS = 30, 20, 22
_DETAIL_LINE, _DETAIL_GAP = 20, 6


@dataclass(frozen=True, slots=True)
class HookNode:
    """A box of the drawing."""

    ident: str
    classes: str
    y: float
    height: float
    lines: tuple[str, ...]
    """The lines of the sentence of a moment."""
    details: tuple[tuple[str, str], ...]
    """Smaller lines below, each a word of the site and a text of the file, shown as code."""
    ref: Ref | None
    run: HookRun | None
    text: str
    """What the filter of the page matches."""


@dataclass(frozen=True, slots=True)
class HookColumn:
    """One column of the drawing."""

    kind: str
    title: str
    left: float
    width: float
    narrow_left: float
    narrow_width: float
    widest: int
    nodes: list[HookNode]


@dataclass(frozen=True, slots=True)
class HookGraph:
    """The drawing and the list of the hooks of one plugin."""

    name: str
    plugin: Ref
    count: int
    note: str
    height: float
    columns: list[HookColumn]
    wires: list[Wire]
    rows: list[tuple[str, HookRow, str]]
    """Each row with the id of its entry and what the filter of the page matches."""
    too_big: str | None


@dataclass(slots=True)
class _Box:
    """A node before it has a place."""

    lines: tuple[str, ...]
    """The lines the sentence of a moment is broken in; none for the other nodes."""
    details: tuple[tuple[str, str], ...]
    words: list[str]
    ref: Ref | None = None
    run: HookRun | None = None
    name_lines: int = 0
    """How many lines the node breaks the name of a hook or of what it runs in."""

    @property
    def height(self) -> float:
        below = _DETAIL_GAP + _DETAIL_LINE * len(self.details) if self.details else 0
        return round(HEAD + LINE * (self.name_lines or len(self.lines)) + below, 1)


def hook_graph(
    ctx: SiteContext, links: PageLinks, plugin: Plugin, plugin_link: Ref, prefix: str
) -> HookGraph | None:
    """Build the drawing of the hooks of a plugin, or None when it has none.

    Args:
        ctx: The site.
        links: Link builder of the page.
        plugin: The plugin.
        plugin_link: The linked name of the plugin.
        prefix: Start of the ids of the drawing, unlike that of any other on the page.
    """
    rows = hook_rows(ctx, links, plugin, ctx.hooks_of(plugin))
    if not rows:
        return None
    count = sum(row.count for row in rows)
    page = f"{links.plugin(plugin.name)}#hooks"
    boxes: dict[str, dict[object, _Box]] = {"moments": {}, "hooks-col": {}, "scripts-col": {}}
    lines: list[tuple[object, object, str]] = []
    listed = []
    for number, row in enumerate(rows):
        words = _words(plugin.name, row)
        moment = _moment(row)
        key = (moment.lines, moment.details)
        boxes["moments"].setdefault(key, moment).words += words
        run_key = (row.run.kind, row.run.key or row.run.text)
        boxes["scripts-col"].setdefault(run_key, _run_box(row)).words += words
        boxes["hooks-col"][number] = _hook_box(row, page, words)
        lines.append((key, number, run_key))
        listed.append((f"{prefix}-{number}", row, " ".join(words).lower()))
    title = "Scripts" if all(row.run.kind == "script" for row in rows) else "What runs"
    titles = {"moments": "What happens", "hooks-col": "Hooks", "scripts-col": title}
    too_big = None
    longest = max(len(found) for found in boxes.values())
    if longest > MAX_COLUMN or 2 * len(rows) > MAX_LINES:
        too_big = (
            f"Too big to draw so that it can be read ({longest} nodes in one column, "
            f"{2 * len(rows)} lines), so it is only listed."
        )
    columns, wires, height = [], [], 0.0
    if not too_big:
        columns, placed, height = _columns(boxes, titles, prefix)
        wires = _wires(placed, lines, listed, rows)
    them = "it" if count == 1 else "them"
    return HookGraph(
        name=f"{plugin.name} hooks",
        plugin=plugin_link,
        count=count,
        note=f"{hook_count(count)}. No skill or agent calls {them}.",
        height=height,
        columns=columns,
        wires=wires,
        rows=listed,
        too_big=too_big,
    )


def _words(plugin: str, row: HookRow) -> list[str]:
    skill = row.skill.name if row.skill else ""
    found = [plugin, row.event, row.matcher or "", *row.conditions, row.run.text, row.phrase, skill]
    return [word for word in found if word]


def _moment(row: HookRow) -> _Box:
    phrase = moment_phrase(row.event, row.tools, row.matcher)
    details = [("only if", condition) for condition in row.conditions]
    # A matcher that the sentence does not say is shown as written.
    if row.tools and (phrase == row.phrase or not takes_tools(row.event)):
        details.insert(0, ("matcher", row.matcher or ""))
    lines = textwrap.wrap(phrase, _MOMENT_CHARS) or [phrase]
    return _Box(tuple(lines), tuple(details), [])


def _hook_box(row: HookRow, page: str, words: list[str]) -> _Box:
    said = [f"{row.count} hooks"] if row.count > 1 else []
    if row.background:
        said.append("in the background")
    elif row.timeout is not None:
        said.append(seconds(row.timeout) if not said else seconds(row.timeout).lower())
    details = []
    if said:
        text = ", ".join(said)
        details.append((text[0].upper() + text[1:], ""))
    if row.skill:
        details.append(("with", row.skill.name))
    ref = Ref("hook", row.event, page)
    return _Box((), tuple(details), list(words), ref, name_lines=wrapped(row.event, _HOOK_CHARS))


def _run_box(row: HookRow) -> _Box:
    return _Box((), (), [], run=row.run, name_lines=wrapped(row.run.text, _RUN_CHARS))


def _columns(
    boxes: dict[str, dict[object, _Box]], titles: dict[str, str], prefix: str
) -> tuple[list[HookColumn], dict[tuple[str, object], HookNode], float]:
    tops, inner = stack(
        {kind: [box.height for box in found.values()] for kind, found in boxes.items()}
    )
    columns, placed = [], {}
    for kind, found in boxes.items():
        left, width = _PLACES[kind]
        narrow_left, narrow_width = _NARROW[kind]
        nodes = []
        for (key, box), y in zip(found.items(), tops[kind], strict=True):
            node = HookNode(
                ident=f"{prefix}{kind[0]}{len(nodes)}",
                classes={"moments": "moment", "hooks-col": "hook", "scripts-col": "script own"}[
                    kind
                ],
                y=round(y, 1),
                height=box.height,
                lines=box.lines,
                details=box.details,
                ref=box.ref,
                run=box.run,
                text=" ".join(dict.fromkeys(box.words)).lower(),
            )
            nodes.append(node)
            placed[kind, key] = node
        columns.append(
            HookColumn(
                kind,
                titles[kind],
                round(100 * left / _WIDTH, 3),
                round(100 * width / _WIDTH, 3),
                narrow_left,
                narrow_width,
                _WIDEST,
                nodes,
            )
        )
    return columns, placed, round(TOP + inner + BOTTOM, 1)


def _wires(
    placed: dict[tuple[str, object], HookNode],
    lines: list[tuple[object, object, object]],
    listed: list[tuple[str, HookRow, str]],
    rows: list[HookRow],
) -> list[Wire]:
    """A line from what happens to the hook and from the hook to what it runs."""
    found = []
    for (moment, number, run), (ident, row, _) in zip(lines, listed, strict=True):
        start = placed["moments", moment]
        middle = placed["hooks-col", number]
        end = placed["scripts-col", run]
        said = f"{' '.join(start.lines)}: {row.event} runs by itself"
        found.append((ident, start, middle, "moments", "hooks-col", said))
        said = f"{row.event} runs {row.run.text}"
        found.append((ident, middle, end, "hooks-col", "scripts-col", said))
    ends: dict[tuple[str, str], list[tuple[float, int]]] = {}
    for number, (_, a, b, *_) in enumerate(found):
        ends.setdefault((a.ident, "r"), []).append((b.y, number))
        ends.setdefault((b.ident, "l"), []).append((a.y, number))
    shift = {}
    for (_, side), joined in ends.items():
        gap = min(6, 24 / len(joined))
        for position, (_, number) in enumerate(sorted(joined)):
            shift[number, side] = round((position - (len(joined) - 1) / 2) * gap, 2)
    middle_of_line = HEAD / 2 + LINE / 2
    wires = []
    for number, (ident, a, b, column_a, column_b, label) in enumerate(found):
        x1 = sum(_PLACES[column_a])
        x2 = _PLACES[column_b][0] - 3
        half = (x2 - x1) / 2
        c1, c2 = x1 + half, x2 - half
        y1 = round(a.y + middle_of_line + shift[number, "r"], 1)
        y2 = round(b.y + middle_of_line + shift[number, "l"], 1)
        wires.append(
            Wire(
                ident=ident,
                kind="calls",
                source=a.ident,
                target=b.ident,
                path=f"M{x1} {y1}C{c1} {y1} {c2} {y2} {x2} {y2}",
                tip=f"M{x2 - 6} {y2 - 4:.1f}L{x2} {y2}L{x2 - 6} {y2 + 4:.1f}",
                x=f"{x1} {c1} {c2} {x2} 1",
                offsets=f"{shift[number, 'r']} {shift[number, 'l']}",
                label=label,
                href=None,
                hidden=False,
            )
        )
    return wires
