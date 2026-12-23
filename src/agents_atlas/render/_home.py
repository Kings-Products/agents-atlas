"""The Home page: totals, the install command and every plugin with its skills and agents."""

from dataclasses import dataclass

from markupsafe import Markup

from ..model import Agent, ItemKind, ItemRef, Plugin, Skill
from . import _markdown
from ._context import Item, SiteContext
from ._format import Day, day, headline, plural
from ._links import PageLinks
from ._text import source_of
from ._views import Copy, Model, Ref, Source, model_view, plugin_ref, ref


@dataclass(frozen=True, slots=True)
class Row:
    """A skill or agent, shown as a line of the list or as a card."""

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
    """The skills or the agents of one plugin."""

    title: str
    rows: list[Row]


@dataclass(frozen=True, slots=True)
class Accordion:
    """One plugin of Home."""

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
    """How many plugins, skills, agents or scripts there are."""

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
    totals: list[Total]
    marketplace: str | None
    install: Copy | None
    kinds: list[Chip]
    access: list[Chip]
    plugins: list[Accordion]


def build_home(ctx: SiteContext, links: PageLinks) -> HomePage:
    """Build the data of Home."""
    model = ctx.model
    market = model.marketplace
    skills, agents = ctx.of_kind(ItemKind.SKILL), ctx.of_kind(ItemKind.AGENT)
    totals = [
        Total("plugin", len(model.plugins), _word(len(model.plugins), "plugin")),
        Total("skill", len(skills), _word(len(skills), "skill")),
        Total("agent", len(agents), _word(len(agents), "agent")),
    ]
    if ctx.scripts:
        totals.append(Total("script", len(ctx.scripts), _word(len(ctx.scripts), "script")))
    install = None
    if market and market.install:
        install = Copy(market.install, "Copy marketplace command")
    where = f"the {market.name} marketplace" if market else _lone(model.plugins)
    kinds = [
        Chip("", "All", len(ctx.items)),
        Chip("skill", "Skills", len(skills), "skill"),
        Chip("agent", "Agents", len(agents), "agent"),
    ]
    access = [Chip(service, service, number) for service, number in ctx.services()]
    return HomePage(
        title=ctx.site_name,
        lead=f"What each skill and agent of {where} does, what to say to use it, "
        "and what depends on it.",
        totals=totals,
        marketplace=market.name if market else None,
        install=install,
        kinds=kinds,
        access=[Chip("", "Any", len(ctx.items)), *access] if access else [],
        plugins=[_accordion(ctx, links, plugin) for plugin in model.plugins],
    )


def _word(number: int, word: str) -> str:
    return plural(number, word).split(" ", 1)[1]


def _lone(plugins: list[Plugin]) -> str:
    return f"the {plugins[0].name} plugin" if len(plugins) == 1 else "this repository"


def short_description(description: str | None) -> str:
    """The opening of a plugin's description: up to its first colon, dash or full stop."""
    text = _markdown.render_inline(description or "", links=False).striptags()
    for mark in (": ", " — ", ". "):
        text = text.split(mark, 1)[0]
    return text if not text or text.endswith((".", "!", "?")) else f"{text}."


def _accordion(ctx: SiteContext, links: PageLinks, plugin: Plugin) -> Accordion:
    groups = []
    for kind, found in ((ItemKind.SKILL, plugin.skills), (ItemKind.AGENT, plugin.agents)):
        if found:
            rows = [_row(ctx, links, ItemRef(plugin.name, kind, data.name)) for data in found]
            groups.append(Group(f"{kind.capitalize()}s", rows))
    counts = [plural(len(plugin.skills), "skill"), plural(len(plugin.agents), "agent")]
    note = None
    if not plugin.read:
        note = "Its files were not read, so its skills and agents are not listed."
    elif not groups:
        note = "This plugin has no skills or agents."
    return Accordion(
        ref=plugin_ref(links, plugin.name),
        key=ctx.pages.plugin(plugin.name),
        summary=short_description(plugin.description),
        counts=counts if plugin.read else [],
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
    return [plural(number, word) for number, word in found if number] or ["Instructions only"]


def _called_by(ctx: SiteContext, target: ItemRef) -> str:
    sources = {relation.source for relation in ctx.callers(target)}
    for kind in (ItemKind.SKILL, ItemKind.AGENT):
        number = sum(source.kind == kind for source in sources)
        if number:
            return f"Called by {plural(number, kind)}"
    return "No skill calls it"
