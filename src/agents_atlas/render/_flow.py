"""The drawings of who calls whom: the Flow page, the Map of a plugin and the Flow of a skill.

A drawing has one column per kind of node: scripts of other repositories, skills and agents; slash
commands start the work as skills do, so they share the column of the skills, before them. All
positions are computed here; `static/flow.js` repeats the vertical part when files are opened or
nodes are filtered out, so the two must stay alike. The same relations are also listed, which is
what small screens show.
"""

import re
from collections import Counter
from dataclasses import dataclass
from math import ceil

from markupsafe import Markup

from ..model import Agent, Command, ItemKind, ItemRef, Plugin, Relation, Skill
from . import _markdown
from ._context import Item, SiteContext
from ._format import (
    at_line,
    counted,
    headline,
    installable,
    named_kinds,
    plural,
    relative_to_plugin,
    skill_folders,
    step_label,
)
from ._links import PageLinks, github_url
from ._text import Texts, source_of
from ._views import (
    Crumb,
    Model,
    Ref,
    SectionId,
    Source,
    model_view,
    plugin_ref,
    ref,
)

WIDTH = 1070
"""Width the horizontal positions refer to; the page scales them to the room it has."""
SMALLEST = 900
"""The drawing is laid out as above in no less room than this."""
MAX_COLUMN = 60
MAX_LINES = 250
"""A block with a longer column or more lines is only listed: its drawing could not be followed."""
MAX_PLUGIN_CHIPS = 12
MAX_OPEN_UNLINKED = 5
"""A fold of the items with no link starts open up to this many names: so few are not worth a
click."""
FEW_CALLS = 5
"""A page starts with its mentions shown when its calls are fewer than one in this many of the calls
and mentions between items: a drawing of the calls alone would look empty."""

_SCRIPTS, _SKILLS, _AGENTS = "scripts", "skills", "agents"
# Left edge and width of each column, without and with a column of scripts.
_PLACES = {
    False: {_SKILLS: (72, 260), _AGENTS: (738, 260)},
    True: {_SCRIPTS: (20, 256), _SKILLS: (427, 236), _AGENTS: (814, 236)},
}
# The same where the room is narrower than the smallest drawing above: less space between columns.
# The nodes stay wide enough for the heights computed below.
NARROW = 730
_NARROW_PLACES = {
    False: {_SKILLS: (24, 260), _AGENTS: (446, 260)},
    True: {_SCRIPTS: (12, 200), _SKILLS: (265, 200), _AGENTS: (518, 200)},
}
# A drawing of agents only has its one column at the left, so that the lines between them, which
# leave it to the right, have the rest of the width to stay apart.
_LONE = {_AGENTS: (72, 260)}
_NARROW_LONE = {_AGENTS: (24, 260)}
_LONE_BULGE = 600
# Characters of a name that surely fit in one line of a node, at the narrowest drawing.
_CHARS = {False: 21, True: 20}
_TOP = 45
_GAP = 8
_BOTTOM = 24
_HEAD = 14
_LINE = 20.3
_FILES = 27
_FOREIGN = 24
# A browser may break a line after a space, or after a hyphen that a digit does not follow.
_BREAKS = re.compile(r"(?<= )|(?<=-)(?!\d)")
_VERBS = {"calls": "calls", "mentions": "only mentions", "script": "runs"}


@dataclass(frozen=True, slots=True)
class ScriptNode:
    """A command of another repository."""

    command: str
    repository: str
    url: str


@dataclass(frozen=True, slots=True)
class Node:
    """A box of a drawing."""

    index: int
    kind: str
    ref: Ref | None
    script: ScriptNode | None
    owner: str | None
    """The plugin of an item drawn outside its own block."""
    files: list[tuple[str, str | None]]
    text: str
    """What the filter of the page matches."""
    y: float
    height: float
    aside: bool
    """Only mentioned, from another plugin: drawn only while mentions are shown."""
    hidden: bool
    """Aside, on a page that starts with mentions hidden."""


@dataclass(frozen=True, slots=True)
class Column:
    """The nodes of one kind."""

    kind: str
    title: str
    href: str | None
    left: float
    width: float
    """`left` and `width` are percentages of the drawing."""
    narrow_left: float
    narrow_width: float
    widest: float
    """Pixels of the column in the smallest drawing laid out as usual; narrower, it gets no more."""
    nodes: list[Node]
    hidden: bool
    """The page starts with every node of the column hidden."""


@dataclass(frozen=True, slots=True)
class Wire:
    """A line of a drawing: every place where one node calls, runs or only mentions another."""

    ident: str
    kind: str
    source: int
    target: int
    path: str
    tip: str | None
    x: str
    """The horizontal positions of the path, for the script to redraw it."""
    offsets: str
    label: str
    href: str | None
    hidden: bool
    """The page starts with one of its ends hidden."""


@dataclass(frozen=True, slots=True)
class Place:
    """One place where a relation is written."""

    excerpt: Markup
    where: str
    href: str | None
    step: str | None


@dataclass(frozen=True, slots=True)
class Said:
    """The entry of the list for one line."""

    ident: str
    kind: str
    verb: str
    source: Ref
    target: Ref | None
    script: ScriptNode | None
    owner: str | None
    step: str | None
    places: list[Place]
    label: str


@dataclass(frozen=True, slots=True)
class Reached:
    """Who reaches an item that has nothing of its own to list."""

    text: str
    href: str
    """The section of the item's page that names them."""


@dataclass(frozen=True, slots=True)
class Row:
    """An item of the list with what it calls and mentions."""

    ref: Ref
    files: list[tuple[str, str | None]]
    calls: list[Said]
    mentions: list[Said]
    called_by: list[Ref]
    """Who calls an agent that calls nothing itself."""
    reached: Reached | None
    """For any other item that calls and mentions nothing."""
    text: str
    """What the filter of the page matches, the mentions aside."""


@dataclass(frozen=True, slots=True)
class Graph:
    """The drawing and the list of one plugin."""

    name: str
    height: float
    columns: list[Column]
    wires: list[Wire]
    rows: list[Row]
    unlinked: list[Row]
    """Items with no call, mention or script, from them or to them: only their names are listed."""
    mention_count: int
    mentions_shown: bool
    """Whether the page starts with the mentions shown."""
    too_big: str | None
    """Why there is no drawing of lines that exist."""

    @property
    def lineless(self) -> bool:
        """Whether there is no line to draw, so that the plugin is only listed."""
        return not self.columns and self.too_big is None

    @property
    def unlinked_open(self) -> bool:
        """Whether the fold of the items with no link starts open."""
        return len(self.unlinked) <= MAX_OPEN_UNLINKED


@dataclass(frozen=True, slots=True)
class Block:
    """A plugin or skill folder of the Flow page."""

    ref: Ref
    counts: str
    source: Source | None
    graph: Graph


@dataclass(frozen=True, slots=True)
class FlowPage:
    """Everything the Flow template draws."""

    lead: str
    crumbs: list[Crumb]
    blocks: list[Block]
    plugins: list[Ref]
    many_plugins: bool
    filter_name: str
    """What the plugin filter chooses among."""
    filter_all: str
    filter_icon: str
    mention_count: int
    mentions_shown: bool
    has_files: bool
    has_scripts: bool
    note: str | None


@dataclass(frozen=True, slots=True)
class Called:
    """Something a skill calls, on the skill's own page."""

    ref: Ref | None
    script: ScriptNode | None
    model: Model | None
    owner: str | None
    steps: list[str]
    summary: Markup | None


@dataclass(frozen=True, slots=True)
class SkillFlow:
    """The drawing of one skill."""

    skill: Ref
    called: list[Called]


def build_flow_page(ctx: SiteContext, links: PageLinks) -> FlowPage:
    """Build the data of the Flow page."""
    plugins = [p for p in ctx.model.plugins if any(found for _, found in p.by_kind())]
    shown = _starts_with_mentions(ctx, list(ctx.items))
    blocks = [
        Block(
            plugin_ref(links, plugin),
            _counts(plugin),
            source_of(plugin),
            _graph(ctx, links, plugin, f"g{number}", shown),
        )
        for number, plugin in enumerate(plugins)
    ]
    callers = [kind for kind in (ItemKind.COMMAND, ItemKind.SKILL) if kind in ctx.kinds]
    lead = "What calls what"
    if callers and ItemKind.AGENT in ctx.kinds:
        lead = f"Which {' or '.join(callers)} calls which agent"
    if ctx.scripts:
        lead += ", and which scripts come from another repository"
    note = None
    if not blocks:
        note = f"There is no {named_kinds(ctx.kinds, 'skill', 'agent')} to draw."
    elif not any(wire.kind != "mentions" for block in blocks for wire in _lines(block.graph)):
        kinds = named_kinds(ctx.kinds, "skill", "agent")
        note = f"No {kinds} calls another one or a script."
    name, every, icon = _filter_words(plugins)
    return FlowPage(
        filter_name=name,
        filter_all=every,
        filter_icon=icon,
        lead=f"{lead}.",
        crumbs=[Crumb("Flow")],
        blocks=blocks,
        plugins=[block.ref for block in blocks],
        many_plugins=len(blocks) > MAX_PLUGIN_CHIPS,
        mention_count=sum(block.graph.mention_count for block in blocks),
        mentions_shown=shown,
        has_files=any(_shows_files(block.graph) for block in blocks),
        has_scripts=bool(ctx.scripts),
        note=note,
    )


def _counts(plugin: Plugin) -> str:
    return ", ".join(
        counted(
            [
                (len(plugin.slash_commands), "command"),
                (len(plugin.skills), "skill"),
                (len(plugin.agents), "agent"),
            ]
        )
    )


def _filter_words(entries: list[Plugin]) -> tuple[str, str, str]:
    """The name of the plugin filter, its choice of everything and its icon."""
    if not skill_folders(entries):
        return "Plugin", "All plugins", "plugin"
    if not installable(entries):
        return "Skill folder", "All skill folders", "folder"
    return "Plugin or skill folder", "All plugins and skill folders", "plugin"


def plugin_map(ctx: SiteContext, links: PageLinks, plugin: Plugin) -> Graph:
    """Build the drawing of one plugin."""
    own = [ref_ for ref_ in ctx.items if ref_.plugin == plugin.name]
    return _graph(ctx, links, plugin, "g0", _starts_with_mentions(ctx, own))


def skill_flow(ctx: SiteContext, links: PageLinks, item: Item) -> SkillFlow | None:
    """Build the drawing of one skill, or None when it calls nothing."""
    found: dict[ItemRef, list[Relation]] = {}
    for relation in ctx.calls(item.ref):
        found.setdefault(relation.target, []).append(relation)
    called = []
    for target, relations in found.items():
        data = ctx.items[target].data
        steps = [step_label(r.step) for r in relations if r.step]
        called.append(
            Called(
                ref=ref(ctx, links, target),
                script=None,
                model=model_view(data.model) if isinstance(data, Agent) else None,
                owner=target.plugin if target.plugin != item.ref.plugin else None,
                steps=[f"S{label[1:]}" for label in dict.fromkeys(steps)],
                summary=_markdown.render_inline(headline(data.summary), links=False),
            )
        )
    called += [Called(None, _script(command), None, None, [], None) for command in _run_by(item)]
    return SkillFlow(ref(ctx, links, item.ref), called) if called else None


def _starts_with_mentions(ctx: SiteContext, sources: list[ItemRef]) -> bool:
    """Whether the calls of those items are too few to be shown without their mentions."""
    calls = mentions = 0
    for source in sources:
        calls += len(ctx.calls(source))
        mentions += len(ctx.mentions(source))
    return calls * FEW_CALLS < calls + mentions


def _shows_files(graph: Graph) -> bool:
    """Whether any list of files is on the page, in a row or in a box."""
    nodes = (node for column in graph.columns for node in column.nodes)
    return any(row.files for row in graph.rows) or any(node.files for node in nodes)


def _linked(ctx: SiteContext, source: ItemRef) -> bool:
    """Whether any call, mention or script joins an item to something else."""
    if _run_by(ctx.items[source]):
        return True
    found = (ctx.calls, ctx.mentions, ctx.callers, ctx.mentioned_by)
    return any(relations(source) for relations in found)


def _lines(graph: Graph) -> list[Said]:
    return [said for row in graph.rows for said in (*row.calls, *row.mentions)]


def _run_by(item: Item) -> tuple[Command, ...]:
    """The commands of other repositories that an item runs."""
    return item.data.commands if isinstance(item.data, Skill) else ()


def _script(command: Command) -> ScriptNode:
    return ScriptNode(command.command, command.repository, command.url)


@dataclass
class _Edge:
    """A line before it has a place."""

    kind: str
    source: ItemRef
    target: ItemRef | str
    """An item, or the name of a command."""
    places: list[Place]
    step: str | None
    label: str = ""


def _edges(ctx: SiteContext, links: PageLinks, own: list[ItemRef]) -> list[_Edge]:
    """Every line that starts in those items, one per pair and kind."""
    edges: list[_Edge] = []
    for source in own:
        item = ctx.items[source]
        texts = Texts(ctx, links, item.plugin, item)
        for kind, relations in (("calls", ctx.calls(source)), ("mentions", ctx.mentions(source))):
            grouped: dict[ItemRef, list[Relation]] = {}
            for relation in relations:
                if relation.target != source:
                    grouped.setdefault(relation.target, []).append(relation)
            for target, same in grouped.items():
                places = [_place(ctx, links, r) for r in same]
                step = next((place.step for place in places if place.step), None)
                edges.append(_Edge(kind, source, target, places, step))
        for command in _run_by(item):
            path = item.data.source
            place = Place(
                texts.excerpt(command.excerpt),
                f"{relative_to_plugin(item.plugin, path)}:{command.line}",
                github_url(item.plugin, path, command.line),
                None,
            )
            edges.append(_Edge("script", source, command.command, [place], None))
    return edges


def _place(ctx: SiteContext, links: PageLinks, relation: Relation) -> Place:
    item = ctx.written_in(relation)
    return Place(
        Texts(ctx, links, item.plugin, item).excerpt(relation.excerpt),
        at_line(relative_to_plugin(item.plugin, relation.file), relation.line),
        github_url(item.plugin, relation.file, relation.line),
        step_label(relation.step),
    )


def _label(edge: _Edge, shared: set[str]) -> str:
    """What a line says, with the kind of a name that both a skill and an agent have."""

    def named(end: ItemRef | str) -> str:
        if isinstance(end, str):
            return end
        return f"{end.name} ({end.kind})" if end.name in shared else end.name

    return f"{named(edge.source)} {_VERBS[edge.kind]} {named(edge.target)}"


def _files(ctx: SiteContext, target: ItemRef) -> list[tuple[str, str | None]]:
    item = ctx.items[target]
    if not isinstance(item.data, Skill):
        return []
    return [
        (file, github_url(item.plugin, f"{item.folder}/{file}" if item.folder else file))
        for file in item.data.files
    ]


def _ordered(keys: list, users: dict, place: dict[ItemRef, int]) -> list:
    """Sort a column so that each node is near the ones that reach it."""

    def middle(key: object) -> float:
        found = [place[user] for user in users.get(key, ()) if user in place]
        return sum(found) / len(found) if found else len(place)

    return sorted(keys, key=lambda key: (middle(key), str(key)))


def _graph(ctx: SiteContext, links: PageLinks, plugin: Plugin, prefix: str, shown: bool) -> Graph:
    own = [ref_ for ref_ in ctx.items if ref_.plugin == plugin.name]
    edges = _edges(ctx, links, own)
    named = Counter(name for name, _ in {(r.name, r.kind) for r in ctx.items})
    shared = {name for name, kinds in named.items() if kinds > 1}
    for edge in edges:
        edge.label = _label(edge, shared)
    scripts = {
        command.command: _script(command)
        for target in own
        for command in _run_by(ctx.items[target])
    }
    users: dict[object, list[ItemRef]] = {}
    for edge in edges:
        if edge.kind != "mentions":
            users.setdefault(edge.target, []).append(edge.source)
    # Commands come before skills: `own` lists them first, and so must those of other plugins.
    skills = [target for target in own if target.kind != ItemKind.AGENT]
    agents = [target for target in own if target.kind == ItemKind.AGENT]
    place = {target: number for number, target in enumerate(skills)}
    outside = dict.fromkeys(
        edge.target
        for edge in edges
        if isinstance(edge.target, ItemRef) and edge.target.plugin != plugin.name
    )
    agents = _ordered(agents, users, place)
    starting = sorted(
        (t for t in outside if t.kind != ItemKind.AGENT), key=lambda t: t.kind != ItemKind.COMMAND
    )
    columns: dict[str, list[ItemRef | str]] = {
        _SCRIPTS: _ordered(list(scripts), users, place),
        _SKILLS: [*skills, *starting],
        _AGENTS: [*agents, *(t for t in outside if t.kind == ItemKind.AGENT)],
    }
    listed = _rows(ctx, links, plugin, own, edges, scripts, prefix)
    rows, unlinked = [], []
    for target, row in zip(own, listed, strict=True):
        (rows if _linked(ctx, target) else unlinked).append(row)
    mentions = sum(edge.kind == "mentions" for edge in edges)
    if not edges:
        return Graph(plugin.name, 0, [], [], rows, unlinked, mentions, shown, None)
    longest = max(len(keys) for keys in columns.values())
    if longest > MAX_COLUMN or len(edges) > MAX_LINES:
        reason = (
            f"Too big to draw so that it can be read ({plural(longest, 'node')} in one column, "
            f"{plural(len(edges), 'line')}), so it is only listed."
        )
        return Graph(plugin.name, 0, [], [], rows, unlinked, mentions, shown, reason)
    aside = {target for target in outside if target not in users}
    left_out = set() if shown else aside
    drawn, height = _columns(ctx, links, plugin, columns, scripts, aside, left_out)
    wires = _wires(drawn, columns, edges, prefix)
    return Graph(plugin.name, height, drawn, wires, rows, unlinked, mentions, shown, None)


def _lone(columns: dict[str, list[ItemRef | str]]) -> bool:
    """Whether agents are all there is to draw."""
    # Only skills and commands run scripts, so this column empty means no script either.
    return not columns[_SKILLS]


def _columns(
    ctx: SiteContext,
    links: PageLinks,
    plugin: Plugin,
    columns: dict[str, list[ItemRef | str]],
    scripts: dict[str, ScriptNode],
    aside: set[ItemRef],
    left_out: set[ItemRef],
) -> tuple[list[Column], float]:
    """Give every node its height and place."""
    wide = bool(columns[_SCRIPTS])
    chars = _CHARS[wide]
    files = {
        key: _files(ctx, key)
        for key in columns[_SKILLS]
        if isinstance(key, ItemRef) and key.plugin == plugin.name
    }
    heights: dict[str, list[float]] = {}
    for kind, keys in columns.items():
        heights[kind] = []
        for key in keys:
            name = key if isinstance(key, str) else key.name
            lines = _wrapped(name, chars)
            foreign = isinstance(key, ItemRef) and key.plugin != plugin.name
            extra = (_FILES if files.get(key) else 0) + (_FOREIGN if foreign else 0)
            heights[kind].append(round(_HEAD + _LINE * lines + extra, 1))
    every, _ = _stack(heights)
    shown = {
        kind: [tall for key, tall in zip(keys, heights[kind], strict=True) if key not in left_out]
        for kind, keys in columns.items()
    }
    tops, visible = _stack(shown)
    drawn, index = [], 0
    for kind, keys in columns.items():
        if kind not in _PLACES[wide] or not keys:
            continue
        x, width = (_LONE if _lone(columns) else _PLACES[wide])[kind]
        narrow_x, narrow_width = (_NARROW_LONE if _lone(columns) else _NARROW_PLACES[wide])[kind]
        places = iter(tops[kind])
        nodes = []
        for key, tall, full in zip(keys, heights[kind], every[kind], strict=True):
            hidden = key in left_out
            y = full if hidden else next(places)
            foreign = None
            if isinstance(key, str):
                kind_name, link, script = "script", None, scripts[key]
                words = [key, scripts[key].url.partition("/tree/HEAD/")[2]]
            else:
                kind_name, link, script = str(key.kind), ref(ctx, links, key), None
                foreign = key.plugin if key.plugin != plugin.name else None
                words = [key.name, *(name for name, _ in files.get(key, []))]
            nodes.append(
                Node(
                    index,
                    kind_name,
                    link,
                    script,
                    foreign,
                    files.get(key, []) if isinstance(key, ItemRef) else [],
                    " ".join(words).lower().strip(),
                    round(y, 1),
                    tall,
                    key in aside,
                    hidden,
                )
            )
            index += 1
        drawn.append(
            Column(
                kind,
                *_column_title(kind, keys, scripts),
                left=round(100 * x / WIDTH, 3),
                width=round(100 * width / WIDTH, 3),
                narrow_left=round(100 * narrow_x / NARROW, 3),
                narrow_width=round(100 * narrow_width / NARROW, 3),
                widest=round(SMALLEST * width / WIDTH, 1),
                nodes=nodes,
                hidden=all(node.hidden for node in nodes),
            )
        )
    return drawn, round(_TOP + visible + _BOTTOM, 1)


def _wrapped(name: str, chars: int) -> int:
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


def _stack(heights: dict[str, list[float]]) -> tuple[dict[str, list[float]], float]:
    """The top of every node, each column spread over the height of the tallest one."""
    inner = max(sum(h) + _GAP * max(len(h) - 1, 0) for h in heights.values())
    tops: dict[str, list[float]] = {}
    for kind, found in heights.items():
        tops[kind] = []
        if not found:
            continue
        free = inner - sum(found) - _GAP * (len(found) - 1)
        y = _TOP + free / (2 * len(found))
        for tall in found:
            tops[kind].append(y)
            y += tall + _GAP + free / len(found)
    return tops, inner


def _column_title(
    kind: str, keys: list[ItemRef | str], scripts: dict[str, ScriptNode]
) -> tuple[str, str | None]:
    """The title of a column, which says what it holds, and where it links to."""
    if kind == _SKILLS:
        found = {key.kind for key in keys if isinstance(key, ItemRef)}
        if ItemKind.COMMAND in found:
            return "Commands and skills" if ItemKind.SKILL in found else "Commands", None
    if kind != _SCRIPTS:
        return kind.capitalize(), None
    repositories = sorted({script.repository for script in scripts.values()})
    if len(repositories) > 1:
        return "Scripts of other repositories", None
    return repositories[0], f"https://github.com/{repositories[0]}"


def _wires(
    drawn: list[Column],
    columns: dict[str, list[ItemRef | str]],
    edges: list[_Edge],
    prefix: str,
) -> list[Wire]:
    """Route the lines. Each gets its own point on the side of both nodes it joins."""
    keys = [key for column in drawn for key in columns[column.kind]]
    nodes = [node for column in drawn for node in column.nodes]
    at = {key: number for number, key in enumerate(keys)}
    wide = bool(columns[_SCRIPTS])
    lone = _lone(columns)
    spans = {column.kind: (_LONE if lone else _PLACES[wide])[column.kind] for column in drawn}
    kind_of = {node.index: column.kind for column in drawn for node in column.nodes}
    ordered = [
        (number, edge)
        for number, edge in enumerate(edges)
        if edge.source in at and edge.target in at
    ]
    ordered.sort(key=lambda pair: pair[1].kind != "mentions")
    ends: dict[tuple[int, str], list[tuple[float, int, str]]] = {}
    sides = {}
    for number, edge in ordered:
        a, b = at[edge.source], at[edge.target]
        ka, kb = kind_of[a], kind_of[b]
        if ka == kb:
            side_a = side_b = "r" if ka == _AGENTS else "l"
        else:
            forward = spans[ka][0] < spans[kb][0]
            side_a, side_b = ("r", "l") if forward else ("l", "r")
        sides[number] = side_a, side_b
        ends.setdefault((a, side_a), []).append((nodes[b].y, number, "a"))
        ends.setdefault((b, side_b), []).append((nodes[a].y, number, "b"))
    shift = {}
    for found in ends.values():
        gap = min(6, 24 / len(found))
        for position, (_, number, end) in enumerate(sorted(found)):
            shift[number, end] = round((position - (len(found) - 1) / 2) * gap, 2)
    wires = []
    for number, edge in ordered:
        a, b = at[edge.source], at[edge.target]
        side_a, side_b = sides[number]
        ax, aw = spans[kind_of[a]]
        bx, bw = spans[kind_of[b]]
        x1 = ax + aw if side_a == "r" else ax
        x2 = bx + bw + 3 if side_b == "r" else bx - 3
        middle = _HEAD / 2 + _LINE / 2
        y1 = round(nodes[a].y + middle + shift[number, "a"], 1)
        y2 = round(nodes[b].y + middle + shift[number, "b"], 1)
        if lone:
            out = round(min(_LONE_BULGE, 14 + abs(y1 - y2) * 0.8), 1)
            c1, c2 = x1 + out, x2 + out
        elif kind_of[a] == kind_of[b]:
            out = _bulge(kind_of[a], wide, abs(y1 - y2), number)
            c1, c2 = x1 + out, x2 + out
        else:
            half = (x2 - x1) / 2
            c1, c2 = x1 + half, x2 - half
        head = -1 if side_b == "r" else 1
        tip = None
        if edge.kind != "mentions":
            tip = f"M{x2 - 6 * head} {y2 - 4:.1f}L{x2} {y2}L{x2 - 6 * head} {y2 + 4:.1f}"
        wires.append(
            Wire(
                ident=f"{prefix}-{number}",
                kind=edge.kind,
                source=a,
                target=b,
                path=f"M{x1} {y1}C{c1} {y1} {c2} {y2} {x2} {y2}",
                tip=tip,
                x=f"{x1} {c1} {c2} {x2} {head}",
                offsets=f"{shift[number, 'a']} {shift[number, 'b']}",
                label=edge.label,
                href=edge.places[0].href,
                hidden=nodes[a].hidden or nodes[b].hidden,
            )
        )
    return wires


def _bulge(kind: str, wide: bool, distance: float, number: int) -> float:
    """How far a line between two nodes of one column leaves it, to the outside."""
    if kind == _AGENTS:
        room = 16 if wide else 66
        side = 1
    else:
        room = 70 if wide or kind == _SKILLS else 16
        side = -1
    return side * round(min(room + number % 3 * 2, 14 + distance / 9), 1)


def _rows(
    ctx: SiteContext,
    links: PageLinks,
    plugin: Plugin,
    own: list[ItemRef],
    edges: list[_Edge],
    scripts: dict[str, ScriptNode],
    prefix: str,
) -> list[Row]:
    """The same lines as a list, under the item each one starts at."""
    said: dict[ItemRef, list[Said]] = {}
    for number, edge in enumerate(edges):
        script = scripts[edge.target] if isinstance(edge.target, str) else None
        target = None if script else ref(ctx, links, edge.target)
        owner = None
        if not script and edge.target.plugin != plugin.name:
            owner = edge.target.plugin
        said.setdefault(edge.source, []).append(
            Said(
                f"{prefix}-{number}",
                edge.kind,
                _VERBS[edge.kind],
                ref(ctx, links, edge.source),
                target,
                script,
                owner,
                edge.step,
                edge.places,
                edge.label,
            )
        )
    rows = []
    for source in own:
        found = said.get(source, [])
        calls = [s for s in found if s.kind != "mentions"]
        callers = []
        if source.kind == ItemKind.AGENT and not calls:
            callers = [
                ref(ctx, links, caller)
                for caller in dict.fromkeys(r.source for r in ctx.callers(source))
            ]
        mentions = [s for s in found if s.kind == "mentions"]
        reached = None
        if not (calls or mentions or callers):
            reached = _reached(ctx, links, source)
        files = _files(ctx, source)
        words = [plugin.name, source.name, *(name for name, _ in files)]
        words += [s.target.name if s.target else s.script.command for s in calls]
        words += [caller.name for caller in callers]
        rows.append(
            Row(
                ref(ctx, links, source),
                files,
                calls,
                mentions,
                callers,
                reached,
                " ".join(words).lower(),
            )
        )
    return rows


def _reached(ctx: SiteContext, links: PageLinks, target: ItemRef) -> Reached | None:
    """How many call an item, or mention it when none does."""
    verb, relations = "Called by", ctx.callers(target)
    if not relations:
        verb, relations = "Mentioned by", ctx.mentioned_by(target)
    if not relations:
        return None
    count = len({relation.source for relation in relations})
    return Reached(f"{verb} {count}", f"{links.item(target)}#{SectionId.USED_BY}")
