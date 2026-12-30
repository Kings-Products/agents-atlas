"""The drawing of the hooks of a plugin: what happens, the hook it starts and what that runs.

Nothing calls a hook, so it has columns of its own, apart from the calls of skills and agents.
"""

import textwrap
from dataclasses import dataclass, replace

from markupsafe import Markup
from yaml2flow import Map, MapColumn, MapItem, MapLabels, MapLink, MapPlace, TrustedLink

from ..model import Plugin
from ._context import SiteContext
from ._drawing import draw
from ._hooks import HookRow, hook_count, hook_rows, moment_phrase, seconds, takes_tools
from ._links import PageLinks
from ._views import Ref

MAX_COLUMN = 60
MAX_LINES = 250
# The columns are those of the drawing of items, moved to give the sentences of moments more room:
# places in a drawing 1070 wide, and in the narrower one of 730.
_PLACES = {
    "moments": MapPlace(32, 321, 7.3, 240.9, widest=400, chars=30),
    "hooks-col": MapPlace(434, 260, 284.7, 175.2, widest=400, chars=20),
    "scripts-col": MapPlace(777, 261, 489.1, 233.6, widest=400, chars=22),
}
_CLASSES = {"moments": ("moment",), "hooks-col": ("hook",), "scripts-col": ("script", "own")}


@dataclass(frozen=True, slots=True)
class HookGraph:
    """The drawing and the list of the hooks of one plugin."""

    name: str
    plugin: Ref
    count: int
    note: str
    drawing: Markup | None
    rows: list[tuple[str, HookRow, str]]
    """Each row with the id of its entry and what the filter of the page matches."""
    too_big: str | None


@dataclass(slots=True)
class _Box:
    """A box of the drawing, and what the filter of the page matches in it."""

    item: MapItem
    words: list[str]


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
    lines: list[tuple[object, object, object]] = []
    listed = []
    for number, row in enumerate(rows):
        words = _words(plugin.name, row)
        moment = _moment(row)
        key = (moment.lines, moment.details)
        boxes["moments"].setdefault(key, _Box(moment, [])).words += words
        run_key = (row.run.kind, row.run.key or row.run.text)
        boxes["scripts-col"].setdefault(run_key, _Box(_run_item(row), [])).words += words
        boxes["hooks-col"][number] = _Box(_hook_item(row, page), list(words))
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
    drawing = None
    if not too_big:
        drawing = _drawing(plugin.name, boxes, titles, lines, listed, prefix)
    them = "it" if count == 1 else "them"
    return HookGraph(
        name=f"{plugin.name} hooks",
        plugin=plugin_link,
        count=count,
        note=f"{hook_count(count)}. No skill or agent calls {them}.",
        drawing=drawing,
        rows=listed,
        too_big=too_big,
    )


def _words(plugin: str, row: HookRow) -> list[str]:
    skill = row.skill.name if row.skill else ""
    found = [plugin, row.event, row.matcher or "", *row.conditions, row.run.text, row.phrase, skill]
    return [word for word in found if word]


def _moment(row: HookRow) -> MapItem:
    phrase = moment_phrase(row.event, row.tools, row.matcher)
    details = [("only if", condition) for condition in row.conditions]
    # A matcher that the sentence does not say is shown as written.
    if row.tools and (phrase == row.phrase or not takes_tools(row.event)):
        details.insert(0, ("matcher", row.matcher or ""))
    lines = tuple(textwrap.wrap(phrase, _PLACES["moments"].chars) or [phrase])
    return MapItem("", " ".join(lines), lines=lines, details=tuple(details))


def _hook_item(row: HookRow, page: str) -> MapItem:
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
    # A page of this site, under a base that only the operator sets.
    return MapItem("", row.event, href=TrustedLink(page), icon="hook", details=tuple(details))


def _run_item(row: HookRow) -> MapItem:
    run = row.run
    script = run.kind == "script"
    return MapItem(
        "",
        run.text,
        href=run.href if script else None,
        icon="script" if script else None,
        code=run.kind in ("script", "code"),
        classes=("plain",) if run.kind == "words" else (),
    )


def _drawing(
    plugin: str,
    boxes: dict[str, dict[object, _Box]],
    titles: dict[str, str],
    lines: list[tuple[object, object, object]],
    listed: list[tuple[str, HookRow, str]],
    prefix: str,
) -> Markup:
    """A line from what happens to the hook and from the hook to what it runs."""
    placed: dict[tuple[str, object], MapItem] = {}
    columns = []
    for kind, found in boxes.items():
        items = []
        for number, (key, box) in enumerate(found.items()):
            item = replace(
                box.item,
                key=f"{prefix}{kind[0]}{number}",
                classes=(*_CLASSES[kind], *box.item.classes),
                data={"text": " ".join(dict.fromkeys(box.words)).lower()},
            )
            items.append(item)
            placed[kind, key] = item
        columns.append(MapColumn(kind, titles[kind], tuple(items), place=_PLACES[kind]))
    links = []
    for (moment, number, run), (ident, row, _) in zip(lines, listed, strict=True):
        start = placed["moments", moment]
        middle = placed["hooks-col", number]
        end = placed["scripts-col", run]
        for source, target, label in (
            (start, middle, f"{start.title}: {row.event} runs by itself"),
            (middle, end, f"{row.event} runs {row.run.text}"),
        ):
            links.append(MapLink(source.key, target.key, label=label, ident=ident))
    labels = MapLabels(
        opens="{label}: the whole hook",
        drawing="Lines of the hooks of {name}",
        dialog="Where it is written",
    )
    return draw(Map(tuple(columns), tuple(links), plugin, labels=labels), prefix)
