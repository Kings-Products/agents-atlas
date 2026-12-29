"""The page of one skill, agent or slash command."""

import posixpath
import re
from collections.abc import Sequence
from dataclasses import dataclass

from markupsafe import Markup

from ..model import Agent, ItemRef, Plugin, Relation, SlashCommand
from . import _sources
from ._automations import item_uses
from ._context import Item, SiteContext
from ._evals import eval_rows
from ._flow import skill_flow
from ._format import (
    at_line,
    day,
    entry_title,
    headline,
    relative_to_plugin,
    service_use,
    step_label,
    typed_name,
)
from ._guides import document_sections
from ._hooks import SKILL_NOTE, hook_rows, hook_table
from ._links import PageLinks, github_url
from ._markdown import Heading
from ._text import Texts, source_of, texts_for
from ._views import (
    KIND_TITLES,
    Copy,
    Crumb,
    Fact,
    Ref,
    Section,
    SectionId,
    Source,
    model_view,
    plugin_ref,
    ref,
)

_INPUT_NAME = r"(?:`[^`]+`|[A-Z][A-Za-z_0-9]*)"
_INPUT = re.compile(
    rf"^(?:\*\*)?({_INPUT_NAME}(?:(?:, | / | and | or | and/or ){_INPUT_NAME}){{0,3}}"
    r"(?: ?\([^)]*\))?)(?:\*\*)?\s*(?:—|:)\s*(?:\*\*\s*)?(.*)$",
    re.DOTALL,
)


@dataclass(frozen=True, slots=True)
class Evidence:
    """A line that relates two items."""

    ref: Ref
    verb: str
    step: str | None
    excerpt: Markup
    where: str
    href: str | None


@dataclass(frozen=True, slots=True)
class UsedBy:
    """Who calls an item and who only names it."""

    calls: list[Evidence]
    mentions: list[Evidence]


@dataclass(frozen=True, slots=True)
class StepRow:
    """A numbered step with the items it calls."""

    number: str
    title: Markup
    refs: list[Ref]


@dataclass(frozen=True, slots=True)
class Access:
    """A service, what it is for and through which agents."""

    service: str
    use: str
    refs: list[Ref]


@dataclass(frozen=True, slots=True)
class Script:
    """A command of another repository that the skill runs."""

    command: str
    repository: str
    url: str
    excerpt: Markup
    where: str
    where_href: str | None
    folder: str | None


@dataclass(frozen=True, slots=True)
class FileGroup:
    """The files of one folder of a skill."""

    folder: str
    files: list[tuple[str, str | None]]


@dataclass(frozen=True, slots=True)
class Impact:
    """What to check after changing an agent."""

    callers: list[Ref]
    callers_word: str
    then: list[Ref]
    then_of: str


@dataclass(frozen=True, slots=True)
class InputRow:
    """One thing an agent receives."""

    name: Markup | None
    text: Markup
    box: Markup | None
    """The box of a task list entry."""


@dataclass(frozen=True, slots=True)
class Limit:
    """One thing an item never does."""

    text: Markup
    box: Markup | None


@dataclass(frozen=True, slots=True)
class Tools:
    """The tools of an agent for one service; no groups means every tool."""

    groups: list[tuple[str, str, tuple[str, ...]]]
    every: bool


@dataclass(frozen=True, slots=True)
class Instructions:
    """The file itself, inside its frame."""

    html: Markup
    toc: tuple[Heading, ...]
    path: str
    href: str | None


@dataclass(frozen=True, slots=True)
class Call:
    """How a slash command is run."""

    copy: Copy
    hint: str | None
    """What to write after the name."""


@dataclass(frozen=True, slots=True)
class ItemPage:
    """Everything the item template draws."""

    kind: str
    kind_title: str
    name: str
    lead: Markup
    description: Markup | None
    crumbs: list[Crumb]
    href: str | None
    source: Source | None
    facts: list[Fact]
    sections: list[Section]
    toc: tuple[Heading, ...]


def build_item_page(ctx: SiteContext, links: PageLinks, target: ItemRef) -> ItemPage:
    """Build the data of the page of a skill, agent or command."""
    item = ctx.items[target]
    texts = texts_for(ctx, links, item.plugin, item)
    instructions = _instructions(texts, item)
    if isinstance(item.data, Agent):
        build = _agent_sections
    elif isinstance(item.data, SlashCommand):
        build = _command_sections
    else:
        build = _skill_sections
    sections = [section for section in build(ctx, links, texts, item) if section]
    sections.append(Section(SectionId.INSTRUCTIONS, "Instructions", instructions))
    plugin_page = links.plugin(target.plugin)
    title = KIND_TITLES[target.kind]
    lead = headline(item.data.summary)
    description = item.data.description
    if _sentence(description) == _sentence(lead):
        description = ""
    return ItemPage(
        kind=str(target.kind),
        kind_title=title,
        name=target.name,
        lead=texts.inline(lead),
        description=texts.inline(description, icons=False) if description else None,
        crumbs=[
            Crumb(target.plugin, ref=plugin_ref(links, item.plugin)),
            Crumb(f"{title}s", f"{plugin_page}#{target.kind}s"),
            Crumb(target.name),
        ],
        href=github_url(item.plugin, item.data.source),
        source=source_of(item.plugin),
        facts=_facts(ctx.model.plugins, links, item),
        sections=sections,
        toc=instructions.toc,
    )


def _sentence(text: str) -> str:
    """A text as compared to tell whether two say the same."""
    return " ".join(text.split()).rstrip(".!?")


def _facts(entries: Sequence[Plugin], links: PageLinks, item: Item) -> list[Fact]:
    facts = []
    # An agent always has one, the session's when it declares none; a command only says its own.
    if isinstance(item.data, Agent) or (isinstance(item.data, SlashCommand) and item.data.model):
        facts.append(Fact("Model", model=model_view(item.data.model)))
    title = entry_title(entries, item.plugin.kind)
    facts.append(Fact(title, ref=plugin_ref(links, item.plugin)))
    if item.plugin.version:
        facts.append(Fact("Version", item.plugin.version))
    changed = day(item.data.updated)
    if changed:
        facts.append(Fact("Last change", day=changed))
    return facts


def _instructions(texts: Texts, item: Item) -> Instructions:
    rendered = texts.instructions(item.data.body)
    return Instructions(
        rendered.html,
        rendered.toc,
        relative_to_plugin(item.plugin, item.data.source),
        github_url(item.plugin, item.data.source),
    )


def _skill_sections(
    ctx: SiteContext, links: PageLinks, texts: Texts, item: Item
) -> list[Section | None]:
    data = item.data
    phrases = [
        Copy(text, f"Copy: {text}", code=False)
        for text in data.phrases
        # A phrase with a part left out is an example of wording, not something to paste.
        if "\u2026" not in text and "..." not in text
    ]
    return [
        _section(SectionId.ASK, "Ask for it like this", phrases),
        *document_sections(ctx, links, item.ref),
        _section(SectionId.FLOW, "Flow", skill_flow(ctx, links, item)),
        _section(SectionId.STEPS, "Steps", _steps(ctx, links, texts, item)),
        _section(SectionId.TOUCHES, "What it touches", _access(ctx, links, item.ref)),
        _section(SectionId.SCRIPTS, "Scripts used", _scripts(texts, item)),
        _hooks(ctx, links, item),
        _never(texts, item),
        _files(item),
        _evals(texts, item),
        _used_by(ctx, links, item.ref, "Used by"),
        _automations(ctx, links, item.ref),
        _also_mentions(ctx, links, item.ref),
    ]


def _command_sections(
    ctx: SiteContext, links: PageLinks, texts: Texts, item: Item
) -> list[Section | None]:
    """How to run it and what it may use, around what a skill shows."""
    data = item.data
    text = typed_name(item.plugin, data.name)
    call = Call(Copy(text, f"Copy: {text}"), data.argument_hint)
    return [
        Section(SectionId.CALL, "How to call it", call),
        _section(SectionId.ALLOWED, "Tools it may use without asking", data.allowed_tools),
        *_skill_sections(ctx, links, texts, item),
    ]


def _agent_sections(
    ctx: SiteContext, links: PageLinks, texts: Texts, item: Item
) -> list[Section | None]:
    data = item.data
    title = "Called by" if ctx.callers(item.ref) else "Used by"
    output = _sources.outputs(data.body)
    return [
        *document_sections(ctx, links, item.ref),
        _used_by(ctx, links, item.ref, title, folded=not ctx.callers(item.ref)),
        _automations(ctx, links, item.ref),
        _section(SectionId.IMPACT, "If you change this agent", _impact(ctx, links, item.ref)),
        _section(SectionId.RECEIVES, "What it receives", _inputs(texts, item)),
        _section(SectionId.RETURNS, "What it returns", texts.blocks(output) if output else None),
        Section(SectionId.TOOLS, "Tools", _tools(data)),
        _never(texts, item),
        _evals(texts, item),
        _also_mentions(ctx, links, item.ref),
    ]


def _section(ident: SectionId, title: str, data: object) -> Section | None:
    """A section that is left out when it has nothing to show."""
    return Section(ident, title, data) if data else None


def _steps(ctx: SiteContext, links: PageLinks, texts: Texts, item: Item) -> list[StepRow]:
    calls = ctx.calls(item.ref)
    rows = []
    for step in item.data.steps:
        targets = dict.fromkeys(r.target for r in calls if r.step and r.step.line == step.line)
        refs = [ref(ctx, links, target) for target in targets]
        title = texts.inline(step.title, links=False)
        rows.append(StepRow(step.number, title, refs))
    return rows


def _access(ctx: SiteContext, links: PageLinks, target: ItemRef) -> list[Access]:
    found = ctx.access(target)
    return [
        Access(service, service_use(service), [ref(ctx, links, agent) for agent in found[service]])
        for service, _ in ctx.services
        if service in found
    ]


def _scripts(texts: Texts, item: Item) -> list[Script]:
    path = relative_to_plugin(item.plugin, item.data.source)
    return [
        Script(
            command=command.command,
            repository=command.repository,
            url=command.url,
            excerpt=texts.excerpt(command.excerpt),
            where=f"{path}:{command.line}",
            where_href=github_url(item.plugin, item.data.source, command.line),
            folder=command.folder,
        )
        for command in item.data.commands
    ]


def _hooks(ctx: SiteContext, links: PageLinks, item: Item) -> Section | None:
    hooks = [(hook, None) for hook in item.data.hooks]
    if not hooks:
        return None
    note = SKILL_NOTE.format(kind=item.ref.kind)
    table = hook_table(hook_rows(ctx, links, item.plugin, hooks), note)
    return Section(SectionId.HOOKS, "Hooks", table, table.count)


def _never(texts: Texts, item: Item) -> Section | None:
    entries = []
    for entry in _sources.limits(item.data.body):
        box, rest = texts.task(entry)
        entries.append(Limit(texts.blocks(rest), box))
    entries = entries or [Limit(texts.plain(limit), None) for limit in item.data.limits]
    return _section(SectionId.NEVER, "What it never does", entries)


def _files(item: Item) -> Section | None:
    data = item.data
    base = relative_to_plugin(item.plugin, item.folder)
    groups: dict[str, list[tuple[str, str | None]]] = {}
    for file in data.files:
        folder, name = posixpath.split(file)
        url = github_url(item.plugin, posixpath.join(item.folder, file))
        groups.setdefault(folder, []).append((name, url))
    if not groups:
        return None
    found = [
        FileGroup(f"{folder}/" if folder else f"{base}/" if base else "./", files)
        for folder, files in sorted(groups.items())
    ]
    return Section(SectionId.FILES, "Files", found, len(data.files), folded=True)


def _evals(texts: Texts, item: Item) -> Section | None:
    names = set(item.data.evals)
    cases = [case for case in item.plugin.evals if case.owner == item.ref and case.name in names]
    if not cases:
        return None
    return Section(SectionId.EVALS, "Evals", eval_rows(texts, cases), len(cases), folded=True)


def _evidence(
    ctx: SiteContext, links: PageLinks, relation: Relation, who: ItemRef, verb: str
) -> Evidence:
    source = ctx.written_in(relation)
    texts = texts_for(ctx, links, source.plugin, source)
    return Evidence(
        ref=ref(ctx, links, who),
        verb=verb,
        step=step_label(relation.step) if verb else None,
        excerpt=texts.excerpt(relation.excerpt),
        where=at_line(relative_to_plugin(source.plugin, relation.file), relation.line),
        href=github_url(source.plugin, relation.file, relation.line),
    )


def _used_by(
    ctx: SiteContext,
    links: PageLinks,
    target: ItemRef,
    title: str,
    folded: bool = True,
) -> Section | None:
    calls = [_evidence(ctx, links, r, r.source, "calls it") for r in ctx.callers(target)]
    mentions = [_evidence(ctx, links, r, r.source, "") for r in ctx.mentioned_by(target)]
    if not (calls or mentions):
        return None
    ident = SectionId.CALLED_BY if title == "Called by" else SectionId.USED_BY
    data = UsedBy(calls, mentions)
    return Section(ident, title, data, len(calls) + len(mentions), folded)


def _automations(ctx: SiteContext, links: PageLinks, target: ItemRef) -> Section | None:
    found = item_uses(ctx, links, target)
    if not found.rows:
        return None
    return Section(SectionId.AUTOMATIONS, "Used in automations", found, found.total)


def _also_mentions(ctx: SiteContext, links: PageLinks, target: ItemRef) -> Section | None:
    found = [_evidence(ctx, links, r, r.target, "") for r in ctx.mentions(target)]
    if not found:
        return None
    return Section(SectionId.MENTIONS, "Also mentions", found, len(found), folded=True)


def _impact(ctx: SiteContext, links: PageLinks, target: ItemRef) -> Impact | None:
    callers = list(dict.fromkeys(relation.source for relation in ctx.callers(target)))
    if not callers:
        return None
    then = {
        relation.source
        for caller in callers
        for relation in [*ctx.callers(caller), *ctx.mentioned_by(caller)]
    }
    then -= {target, *callers}
    kinds = {caller.kind for caller in callers}
    word = str(kinds.pop()) if len(kinds) == 1 else "item"
    one = len(callers) == 1
    return Impact(
        callers=[ref(ctx, links, caller) for caller in callers],
        callers_word=word if one else f"{word}s",
        then=[
            ref(ctx, links, other)
            for other in sorted(then, key=lambda r: (r.name, r.plugin, r.kind))
        ],
        then_of=callers[0].name if one else f"those {word}s",
    )


def _inputs(texts: Texts, item: Item) -> list[InputRow]:
    rows = []
    for entry in _sources.inputs(item.data.body):
        box, entry = texts.task(entry)
        found = _INPUT.match(entry)
        if not found:
            rows.append(InputRow(None, texts.blocks(entry), box))
            continue
        name = found[1].strip()
        if "`" not in name:
            name = re.sub(r"^[^(]+?(?= ?\(|$)", lambda m: f"`{m[0]}`", name)
        rows.append(InputRow(texts.inline(name), texts.blocks(found[2]), box))
    return rows or [InputRow(None, texts.plain(text), None) for text in item.data.inputs]


def _tools(data: Agent) -> Tools:
    groups = [
        (group.service, service_use(group.service), group.tools) for group in data.tools or ()
    ]
    return Tools(groups, every=data.tools is None)
