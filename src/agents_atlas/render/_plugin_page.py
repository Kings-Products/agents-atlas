"""The page of one plugin or skill folder."""

from dataclasses import dataclass

from markupsafe import Markup

from ..model import Agent, ItemKind, ItemRef, Plugin, PluginKind
from . import _markdown
from ._context import SiteContext
from ._evals import eval_rows
from ._flow import plugin_map
from ._format import (
    LOCAL_SERVICES,
    Day,
    day,
    entry_title,
    headline,
    nonzero,
    plural_kinds,
    service_use,
    uncalled,
)
from ._hooks import NOTE, hook_rows, hook_table
from ._links import PageLinks, github_url
from ._text import source_of, summary_of, texts_for
from ._views import Copy, Crumb, Fact, Model, Ref, Section, SectionId, Source, model_view, ref

_LOCAL_ORDER = ("Terminal", "Web", "Files", "Other")


@dataclass(frozen=True, slots=True)
class ScriptRef:
    """A command of another repository."""

    command: str
    repository: str
    url: str


@dataclass(frozen=True, slots=True)
class SkillLine:
    """A row of the table of skills or of commands."""

    ref: Ref
    summary: Markup
    agents: list[Ref]
    scripts: list[ScriptRef]
    day: Day | None


@dataclass(frozen=True, slots=True)
class AgentLine:
    """A row of the table of agents."""

    ref: Ref
    summary: Markup
    model: Model
    callers: list[Ref]
    uncalled: str
    """What the row says when nothing calls the agent."""
    day: Day | None


@dataclass(frozen=True, slots=True)
class Permission:
    """A service and the agents of the plugin that reach it."""

    service: str
    use: str
    agents: list[Ref]


@dataclass(frozen=True, slots=True)
class Install:
    """A labelled command."""

    label: str
    copy: Copy


@dataclass(frozen=True, slots=True)
class PluginPage:
    """Everything the plugin template draws."""

    kind: str
    kinds: list[str]
    """The kinds of item it holds."""
    kind_title: str
    name: str
    lead: str
    crumbs: list[Crumb]
    href: str | None
    source: Source | None
    facts: list[Fact]
    note: str | None
    sections: list[Section]

    @property
    def drawn(self) -> bool:
        """Whether the page has a drawing."""
        return any(s.id == SectionId.MAP and s.data.drawing for s in self.sections)


def build_plugin_page(ctx: SiteContext, links: PageLinks, plugin: Plugin) -> PluginPage:
    """Build the data of the page of a plugin or skill folder."""
    description = _markdown.render_inline(plugin.description or "", links=False).striptags()
    if description and not description.endswith((".", "!", "?")):
        description += "."
    note = None
    if not plugin.read:
        note = "Its files were not read, so its items are not listed."
    elif not any(found for _, found in plugin.by_kind()):
        note = f"This plugin has no {plural_kinds(ctx.named('skill', 'agent'))}."
    return PluginPage(
        kind=str(plugin.kind),
        kinds=[str(kind) for kind, found in plugin.by_kind() if found],
        kind_title=entry_title(ctx.model.plugins, plugin.kind),
        name=plugin.name,
        lead=description,
        crumbs=[Crumb(plugin.name)],
        href=github_url(plugin, plugin.folder or "", folder=True),
        source=source_of(plugin),
        facts=_facts(ctx, plugin),
        note=note,
        sections=[section for section in _sections(ctx, links, plugin) if section],
    )


def _facts(ctx: SiteContext, plugin: Plugin) -> list[Fact]:
    found = [
        (len(plugin.slash_commands), "Commands"),
        (len(plugin.skills), "Skills"),
        (len(plugin.agents), "Agents"),
        (ctx.hook_counts.get(plugin.name, 0), "Hooks"),
    ]
    items = [Fact(label, str(number)) for number, label in nonzero(found)]
    if plugin.kind is PluginKind.FOLDER:
        return items
    facts = [Fact("Version", plugin.version)] if plugin.version else []
    facts += items
    if ctx.model.marketplace:
        facts.append(Fact("Marketplace", ctx.model.marketplace.name))
    return facts


def _sections(ctx: SiteContext, links: PageLinks, plugin: Plugin) -> list[Section | None]:
    texts = texts_for(ctx, links, plugin)
    commands = [
        _skill(ctx, links, ItemRef(plugin.name, ItemKind.COMMAND, data.name))
        for data in plugin.slash_commands
    ]
    skills = [
        _skill(ctx, links, ItemRef(plugin.name, ItemKind.SKILL, data.name))
        for data in plugin.skills
    ]
    agents = [_agent(ctx, links, plugin, data.name) for data in plugin.agents]
    permissions = _permissions(ctx, links, plugin)
    hooks = hook_table(hook_rows(ctx, links, plugin, ctx.hooks_of(plugin)), NOTE)
    cases = [case for case in plugin.evals if case.owner is None]
    installs = _installs(ctx, plugin)
    return [
        Section(SectionId.INSTALL, "Install", installs) if installs else None,
        Section(SectionId.MAP, "Map", plugin_map(ctx, links, plugin))
        if commands or skills or agents
        else None,
        Section(SectionId.COMMANDS, "Commands", commands, len(commands)) if commands else None,
        Section(SectionId.SKILLS, "Skills", skills, len(skills)) if skills else None,
        Section(SectionId.AGENTS, "Agents", agents, len(agents)) if agents else None,
        Section(SectionId.HOOKS, "Hooks", hooks, hooks.count) if hooks.count else None,
        Section(SectionId.PERMISSIONS, "Permissions", permissions) if permissions else None,
        Section(SectionId.EVALS, "Evals", eval_rows(texts, cases), len(cases), folded=True)
        if cases
        else None,
    ]


def _installs(ctx: SiteContext, plugin: Plugin) -> list[Install]:
    market = ctx.model.marketplace
    if not (market and market.install and plugin.install):
        return []
    return [
        Install("Add the marketplace once", Copy(market.install, "Copy marketplace command")),
        Install("Install the plugin", Copy(plugin.install, "Copy install command")),
    ]


def _skill(ctx: SiteContext, links: PageLinks, target: ItemRef) -> SkillLine:
    data = ctx.items[target].data
    called = dict.fromkeys(relation.target for relation in ctx.calls(target))
    return SkillLine(
        ref=ref(ctx, links, target),
        summary=summary_of(links, headline(data.summary)),
        agents=[ref(ctx, links, other) for other in called],
        scripts=[ScriptRef(c.command, c.repository, c.url) for c in data.commands],
        day=day(data.updated),
    )


def _agent(ctx: SiteContext, links: PageLinks, plugin: Plugin, name: str) -> AgentLine:
    target = ItemRef(plugin.name, ItemKind.AGENT, name)
    data = ctx.items[target].data
    callers = dict.fromkeys(relation.source for relation in ctx.callers(target))
    return AgentLine(
        ref=ref(ctx, links, target),
        summary=summary_of(links, headline(data.summary)),
        model=model_view(data.model),
        callers=[ref(ctx, links, other) for other in callers],
        uncalled=uncalled(ctx.kinds),
        day=day(data.updated),
    )


def _permissions(ctx: SiteContext, links: PageLinks, plugin: Plugin) -> list[Permission]:
    reach: dict[str, list[Ref]] = {}
    every: list[Ref] = []
    for data in plugin.agents:
        agent = ref(ctx, links, ItemRef(plugin.name, ItemKind.AGENT, data.name))
        for service in _services(data):
            reach.setdefault(service, []).append(agent)
        if data.tools is None:
            every.append(agent)
    outside = sorted(set(reach) - LOCAL_SERVICES, key=lambda s: (-len(reach[s]), s))
    local = [service for service in _LOCAL_ORDER if service in reach]
    found = [Permission(s, service_use(s), reach[s]) for s in (*outside, *local)]
    if every:
        found.append(Permission("Every tool", "No list of tools, so all of the session", every))
    return found


def _services(data: Agent) -> list[str]:
    return [group.service for group in data.tools or ()]
