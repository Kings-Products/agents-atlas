"""The Home page: totals, the install command and every plugin with its items."""

from dataclasses import dataclass

from markupsafe import Markup

from ..model import Agent, ItemKind, ItemRef, Plugin, Skill
from . import _markdown
from ._context import Item, SiteContext
from ._format import (
    Day,
    counted,
    day,
    headline,
    installable,
    named_kinds,
    nonzero,
    plural,
    plural_kinds,
    skill_folders,
    subject,
)
from ._guides import HomeGuides, home_guides
from ._links import PageLinks
from ._text import source_of
from ._views import Copy, Model, Ref, Source, model_view, plugin_ref, ref


@dataclass(frozen=True, slots=True)
class Row:
    """A skill, agent or command, shown as a line of the list or as a card."""

    ref: Ref
    path: str
    summary: Markup
    access: list[str]
    counts: list[str]
    model: Model | None
    callers: str | None
    day: Day | None


@dataclass(frozen=True, slots=True)
class Group:
    """The items of one kind of one plugin."""

    title: str
    rows: list[Row]


@dataclass(frozen=True, slots=True)
class Accordion:
    """One plugin or skill folder of Home."""

    ref: Ref
    key: str
    summary: str
    counts: list[str]
    version: str | None
    source: Source | None
    note: str | None
    groups: list[Group]


@dataclass(frozen=True, slots=True)
class Total:
    """How many plugins, skill folders, commands, skills, agents or scripts there are."""

    kind: str
    number: int
    label: str


@dataclass(frozen=True, slots=True)
class Chip:
    """One choice of a filter; an empty value is every item."""

    value: str
    label: str
    number: int
    kind: str | None = None


@dataclass(frozen=True, slots=True)
class HomePage:
    """Everything the Home template draws."""

    title: str
    lead: str
    find: str
    """Label of the field that filters the items."""
    access_note: str
    totals: list[Total]
    marketplace: str | None
    install: Copy | None
    kinds: list[Chip]
    access: list[Chip]
    plugins: list[Accordion]
    guides: HomeGuides | None


def build_home(ctx: SiteContext, links: PageLinks) -> HomePage:
    """Build the data of Home."""
    model = ctx.model
    market = model.marketplace
    skills, agents = ctx.of_kind(ItemKind.SKILL), ctx.of_kind(ItemKind.AGENT)
    plugins, folders = installable(model.plugins), skill_folders(model.plugins)
    commands = ctx.of_kind(ItemKind.COMMAND)
    found = [
        (len(plugins), ("plugin", "plugin")),
        (len(folders), ("folder", "skill folder")),
        (len(commands), ("command", "command")),
        (len(skills), ("skill", "skill")),
        (len(agents), ("agent", "agent")),
        (len(ctx.scripts), ("script", "script")),
    ]
    totals = [Total(kind, number, _word(number, word)) for number, (kind, word) in nonzero(found)]
    install = None
    if market and market.install:
        install = Copy(market.install, "Copy marketplace command")
    where = subject(model)
    kinds = [
        Chip(kind, f"{kind.capitalize()}s", number, kind)
        for number, kind in nonzero(
            [(len(commands), "command"), (len(skills), "skill"), (len(agents), "agent")]
        )
    ]
    # A choice between every item and the only kind there is changes nothing.
    kinds = [Chip("", "All", len(ctx.items)), *kinds] if len(kinds) > 1 else []
    access = [Chip(service, service, number) for service, number in ctx.services]
    return HomePage(
        title=ctx.site_name,
        lead=f"What each {named_kinds(ctx.kinds, 'skill', 'agent', joiner='and')} of {where} "
        "does, what to say to use it, and what depends on it.",
        find=f"Find a {named_kinds(ctx.kinds, 'skill', 'agent')}",
        access_note=f"On a {named_kinds(ctx.kinds, 'skill')}, access is what the agents it "
        "calls can reach.",
        totals=totals,
        marketplace=market.name if market else None,
        install=install,
        kinds=kinds,
        access=[Chip("", "Any", len(ctx.items)), *access] if access else [],
        plugins=[_accordion(ctx, links, plugin) for plugin in model.plugins],
        guides=home_guides(ctx, links),
    )


def _word(number: int, word: str) -> str:
    return plural(number, word).split(" ", 1)[1]


def short_description(description: str | None) -> str:
    """The opening of a plugin's description: up to its first colon, dash or full stop."""
    text = _markdown.render_inline(description or "", links=False).striptags()
    for mark in (": ", " — ", ". "):
        text = text.split(mark, 1)[0]
    return text if not text or text.endswith((".", "!", "?")) else f"{text}."


def _accordion(ctx: SiteContext, links: PageLinks, plugin: Plugin) -> Accordion:
    groups = []
    for kind, found in plugin.by_kind():
        if found:
            rows = [_row(ctx, links, ItemRef(plugin.name, kind, data.name)) for data in found]
            groups.append(Group(f"{kind.capitalize()}s", rows))
    counts = counted(
        [
            (len(plugin.slash_commands), "command"),
            (len(plugin.skills), "skill"),
            (len(plugin.agents), "agent"),
        ]
    )
    note = None
    if not plugin.read:
        held = named_kinds(ctx.kinds, "skill", "agent", joiner="and")
        note = f"Its files were not read, so its {plural_kinds(held)} are not listed."
    elif not groups:
        missing = plural_kinds(named_kinds(ctx.kinds, "skill", "agent"))
        note = f"This plugin has no {missing}."
        counts = [f"No {missing}"]
    return Accordion(
        ref=plugin_ref(links, plugin),
        key=ctx.pages.plugin(plugin.name),
        summary=short_description(plugin.description),
        counts=counts,
        version=plugin.version,
        source=source_of(plugin),
        note=note,
        groups=groups,
    )


def _row(ctx: SiteContext, links: PageLinks, target: ItemRef) -> Row:
    item = ctx.items[target]
    model, callers, counts = None, None, []
    if isinstance(item.data, Agent):
        model = model_view(item.data.model)
        callers = _called_by(ctx, target)
    else:
        counts = _skill_counts(ctx, item)
    return Row(
        ref=ref(ctx, links, target),
        path=ctx.pages.item(target),
        summary=_markdown.render_inline(headline(item.data.summary), links=False),
        access=list(ctx.access(target)),
        counts=counts,
        model=model,
        callers=callers,
        day=day(item.data.updated),
    )


def _skill_counts(ctx: SiteContext, item: Item) -> list[str]:
    data: Skill = item.data
    agents = {r.target for r in ctx.calls(item.ref) if r.target.kind == ItemKind.AGENT}
    found = ((len(agents), "agent"), (len(data.files), "file"), (len(data.commands), "script"))
    return counted(found) or ["Instructions only"]


def _called_by(ctx: SiteContext, target: ItemRef) -> str:
    sources = {relation.source for relation in ctx.callers(target)}
    for kind in (ItemKind.COMMAND, ItemKind.SKILL, ItemKind.AGENT):
        number = sum(source.kind == kind for source in sources)
        if number:
            return f"Called by {plural(number, kind)}"
    return f"No {named_kinds(ctx.kinds, 'skill')} calls it"
