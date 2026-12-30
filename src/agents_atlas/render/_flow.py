"""The drawings of who calls whom: the Flow page, the Map of a plugin and the Flow of a skill.

A drawing has one column per kind of node: scripts of other repositories, skills and agents; slash
commands start the work as skills do, so they share the column of the skills, before them. This says
which boxes and lines there are and in what order; `_drawing` draws them. The same relations are
also listed, which is what small screens show.
"""

from collections import Counter
from dataclasses import dataclass

from markupsafe import Markup
from yaml2flow import Map, MapColumn, MapItem, MapLabels, MapLink, Part, Strength, TrustedLink

from ..model import Agent, Command, ItemKind, ItemRef, Plugin, Relation, Skill
from ._context import Item, SiteContext
from ._drawing import draw
from ._format import (
    at_line,
    counted,
    folder_groups,
    folder_noun,
    headline,
    installable,
    plural,
    relative_to_plugin,
    step_label,
)
from ._hook_flow import HookGraph, hook_graph
from ._links import PageLinks, github_url
from ._text import source_of, summary_of, texts_for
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
_VERBS = {"calls": "calls", "mentions": "only mentions", "script": "runs"}


@dataclass(frozen=True, slots=True)
class ScriptNode:
    """A command of another repository."""

    command: str
    repository: str
    url: str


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
    drawing: Markup | None
    kinds: list[str]
    """The kinds of the columns of the drawing."""
    has_files: bool
    """Whether a list of files is on the page, in a row or in a box."""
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
        return self.drawing is None and self.too_big is None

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
    graph: Graph | None
    """None for a plugin with no skill, agent nor command."""
    hooks: HookGraph | None
    """The drawing of its hooks, which is apart from that of its items."""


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
    has_calls: bool
    has_hooks: bool
    has_own_scripts: bool
    """Whether a drawing of hooks runs a file of the plugin."""
    has_views: bool
    """Whether there is a drawing to switch from."""
    note: str | None

    @property
    def drawn(self) -> bool:
        """Whether the page has a drawing."""
        return any(
            found and found.drawing for block in self.blocks for found in (block.graph, block.hooks)
        )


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
    plugins = [
        p
        for p in ctx.model.plugins
        if any(found for _, found in p.by_kind()) or p.name in ctx.hook_counts
    ]
    shown = _starts_with_mentions(ctx, list(ctx.items))
    blocks = [_block(ctx, links, plugin, number, shown) for number, plugin in enumerate(plugins)]
    graphs = [block.graph for block in blocks if block.graph]
    hooks = [block.hooks for block in blocks if block.hooks]
    callers = [kind for kind in (ItemKind.COMMAND, ItemKind.SKILL) if kind in ctx.kinds]
    lead = "What calls what" if ctx.items else "What runs by itself"
    if callers and ItemKind.AGENT in ctx.kinds:
        lead = f"Which {' or '.join(callers)} calls which agent"
    if ctx.scripts:
        lead += ", and which scripts come from another repository"
    note = None
    if not blocks:
        note = f"There is no {ctx.named('skill', 'agent')} to draw."
    elif ctx.items and not any(wire.kind != "mentions" for g in graphs for wire in _lines(g)):
        kinds = ctx.named("skill", "agent")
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
        mention_count=sum(graph.mention_count for graph in graphs),
        mentions_shown=shown,
        has_files=any(graph.has_files for graph in graphs),
        has_scripts=bool(ctx.scripts),
        has_calls=bool(ctx.items),
        has_hooks=bool(hooks),
        has_own_scripts=any(row.run.kind == "script" for g in hooks for _, row, _ in g.rows),
        has_views=any(not graph.lineless for graph in graphs) or any(g.drawing for g in hooks),
        note=note,
    )


def _block(ctx: SiteContext, links: PageLinks, plugin: Plugin, number: int, shown: bool) -> Block:
    link = plugin_ref(links, plugin)
    hooks = hook_graph(ctx, links, plugin, link, f"h{number}")
    if not any(found for _, found in plugin.by_kind()):
        return Block(link, hooks.note, source_of(plugin), None, hooks)
    graph = _graph(ctx, links, plugin, f"g{number}", shown)
    return Block(link, _counts(plugin), source_of(plugin), graph, hooks)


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
    if not folder_groups(entries):
        return "Plugin", "All plugins", "plugin"
    noun = folder_noun(entries)
    if not installable(entries):
        return noun.capitalize(), f"All {noun}s", "folder"
    return f"Plugin or {noun}", f"All plugins and {noun}s", "plugin"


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
                summary=summary_of(links, headline(data.summary)),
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
        texts = texts_for(ctx, links, item.plugin, item)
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
        texts_for(ctx, links, item.plugin, item).excerpt(relation.excerpt),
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
    listing = any(row.files for row in rows)
    if not edges:
        return Graph(plugin.name, None, [], listing, rows, unlinked, mentions, shown, None)
    longest = max(len(keys) for keys in columns.values())
    if longest > MAX_COLUMN or len(edges) > MAX_LINES:
        reason = (
            f"Too big to draw so that it can be read ({plural(longest, 'node')} in one column, "
            f"{plural(len(edges), 'line')}), so it is only listed."
        )
        return Graph(plugin.name, None, [], listing, rows, unlinked, mentions, shown, reason)
    aside = {target for target in outside if target not in users}
    left_out = set() if shown else aside
    # Only skills and commands run scripts, so no skill means no script either.
    order = [_SCRIPTS] if columns[_SCRIPTS] else []
    order = [*order, _SKILLS, _AGENTS] if columns[_SKILLS] else [_AGENTS]
    drawn, keys = _columns(ctx, links, plugin, order, columns, scripts, aside, left_out)
    drawing = draw(
        Map(
            drawn,
            _links(edges, keys, prefix),
            plugin.name,
            labels=MapLabels(opens="{label}: where it is written", dialog="Where it is written"),
        ),
        prefix,
        shown,
    )
    kinds = [kind for kind in order if columns[kind]]
    listing = listing or any(item.files for column in drawn for item in column.items)
    return Graph(plugin.name, drawing, kinds, listing, rows, unlinked, mentions, shown, None)


def _columns(
    ctx: SiteContext,
    links: PageLinks,
    plugin: Plugin,
    order: list[str],
    columns: dict[str, list[ItemRef | str]],
    scripts: dict[str, ScriptNode],
    aside: set[ItemRef],
    left_out: set[ItemRef],
) -> tuple[tuple[MapColumn, ...], dict[ItemRef | str, str]]:
    """The boxes of each column, and the key of the box of each item and command."""
    keys: dict[ItemRef | str, str] = {}
    drawn = []
    for kind in order:
        items = []
        for target in columns[kind]:
            keys[target] = str(len(keys))
            if isinstance(target, str):
                script = scripts[target]
                folder = script.url.partition("/tree/HEAD/")[2]
                items.append(
                    MapItem(
                        keys[target],
                        target,
                        href=script.url,
                        icon="script",
                        after_icon="out",
                        tooltip=script.repository,
                        code=True,
                        classes=("script",),
                        data={"text": f"{target} {folder}".lower().strip()},
                    )
                )
                continue
            link = ref(ctx, links, target)
            foreign = target.plugin != plugin.name
            files = [] if foreign else _files(ctx, target)
            data = {"text": " ".join([target.name, *(name for name, _ in files)]).lower()}
            if target in aside:
                data["aside"] = ""
            items.append(
                MapItem(
                    keys[target],
                    link.name,
                    # A page of this site, under a base that only the operator sets.
                    href=TrustedLink(link.href),
                    icon=str(link.kind),
                    note=f"from {target.plugin}" if foreign else "",
                    files=tuple(Part(name, href, code=True) for name, href in files),
                    classes=(str(target.kind),),
                    hidden=target in left_out,
                    data=data,
                )
            )
        title, href = _column_title(kind, columns[kind], scripts) if items else (kind, None)
        drawn.append(MapColumn(kind, title, tuple(items), href, "out" if href else None))
    return tuple(drawn), keys


def _links(edges: list[_Edge], keys: dict[ItemRef | str, str], prefix: str) -> tuple[MapLink, ...]:
    """The lines, each opening its entry in the list."""
    return tuple(
        MapLink(
            keys[edge.source],
            keys[edge.target],
            Strength.WEAK if edge.kind == "mentions" else Strength.STRONG,
            edge.label,
            edge.places[0].href,
            f"{prefix}-{number}",
        )
        for number, edge in enumerate(edges)
    )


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
