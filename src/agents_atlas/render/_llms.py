"""The site as text for an AI (https://llmstxt.org).

Each page has a Markdown copy, written from the data its template draws once that data was built
with the links and texts of Markdown. `llms.txt` lists the copies and `llms-full.txt` holds them.
In the data, a `Markup` field of a template is a string of Markdown; any other text is plain.
"""

from collections.abc import Iterable

from ..model import ItemRef, Plugin
from ._automations import AutomationPage, AutomationsPage, Uses, grouped
from ._cardgraph import Detail, Part
from ._context import SiteContext
from ._flow import FlowPage, Graph, Row, Said, ScriptNode, SkillFlow
from ._format import (
    folder_groups,
    folder_noun,
    headline,
    installable,
    plural_kinds,
)
from ._guides import GuidePage, GuidesPage
from ._home import Accordion, HomePage, short_description
from ._home import Row as HomeRow
from ._hook_flow import HookGraph
from ._hooks import HookRow, HookTable
from ._item import InputRow, ItemPage
from ._links import (
    AUTOMATIONS_PATH,
    FLOW_PATH,
    GUIDES_PATH,
    INDEX_PATH,
    LLMS_FULL_PATH,
    TEXT_ROOT,
    PageLinks,
)
from ._plugin_page import AgentLine, PluginPage, SkillLine
from ._rewrite import code, destination, fence, item, paragraph, plain, table
from ._text import summary_of
from ._views import KIND_TITLES, Fact, GuideGroup, Model, Ref, Section, SectionId, Source

_SESSION_MODEL = "Inherits the session's model"


def rooted(text: str, links: PageLinks) -> str:
    """A Markdown text with its links made for where it is written."""
    return text.replace(TEXT_ROOT, destination(links.root))


def index_sections(ctx: SiteContext, links: PageLinks) -> list[tuple[str, list[tuple[str, str]]]]:
    """The pages of `llms.txt` under its titles, each with its path and its line.

    Args:
        ctx: The site.
        links: Markdown link builder of the root of the site.
    """
    flow = "What calls what." if ctx.items else "What runs by itself."
    site = [
        (INDEX_PATH, _listed(links, "Home", INDEX_PATH, _home_line(ctx))),
        (FLOW_PATH, _listed(links, "Flow", FLOW_PATH, flow)),
    ]
    sections = [("Site", site)]
    if ctx.guides:
        found = [(GUIDES_PATH, _listed(links, "Guides", GUIDES_PATH, "The guides by topic."))]
        for guide in ctx.guides.pages:
            path = ctx.pages.guide(guide.name)
            summary = plain(ctx.guide_summaries[guide.name])
            found.append((path, _listed(links, guide.title, path, summary)))
        sections.append(("Guides", found))
    if ctx.model.automations:
        line = "The automations, step by step."
        found = [(AUTOMATIONS_PATH, _listed(links, "Automations", AUTOMATIONS_PATH, line))]
        for title, automations in grouped(ctx.model):
            for automation in automations:
                path = ctx.pages.automation(automation.id)
                said = [title, automation.description or ""]
                summary = plain(": ".join(filter(None, said)))
                found.append((path, _listed(links, automation.name, path, summary)))
        sections.append(("Automations", found))
    for plugin in ctx.model.plugins:
        sections.append((plain(plugin.name), _pages_of(ctx, links, plugin)))
    return sections


def _home_line(ctx: SiteContext) -> str:
    """What Home holds, with only the kinds the site has."""
    plugins = ctx.model.plugins
    holders = ["plugin"] if installable(plugins) or not plugins else []
    if folder_groups(plugins):
        holders.append(folder_noun(plugins))
    items = plural_kinds(ctx.named("skill", "agent", joiner="and"))
    if ctx.hook_counts:
        items = f"{items.replace(' and ', ', ')} and hooks"
    return f"Every {' and '.join(holders)} with its {items}."


def _pages_of(ctx: SiteContext, links: PageLinks, plugin: Plugin) -> list[tuple[str, str]]:
    path = ctx.pages.plugin(plugin.name)
    title = plain(short_description(plugin.description))
    found = [(path, _listed(links, plugin.name, path, title))]
    for kind, entries in plugin.by_kind():
        for data in entries:
            path = ctx.pages.item(ItemRef(plugin.name, kind, data.name))
            summary = summary_of(links, headline(data.summary))
            line = f"{KIND_TITLES[kind]}. {summary}".rstrip()
            found.append((path, _listed(links, data.name, path, line)))
    return found


def _listed(links: PageLinks, name: str, path: str, description: str) -> str:
    line = f"- {_link(name, links.to(path))}"
    return f"{line}: {description}" if description else line


def index_file(ctx: SiteContext, sections: list[tuple[str, list[tuple[str, str]]]]) -> str:
    """The content of `llms.txt`."""
    model = ctx.model
    market, plugins = model.marketplace, model.plugins
    description = market.description if market else None
    if not market and len(plugins) == 1:
        description = plugins[0].description
    about = [_link("All pages in one file", f"{TEXT_ROOT}{LLMS_FULL_PATH}")]
    if model.repository:
        about.append(_link("GitHub repository", f"https://github.com/{model.repository}"))
    parts = [f"# {plain(ctx.site_name)}"]
    if description and description.strip():
        parts.append(f"> {paragraph(description)}")
    parts.append(f"{', '.join(about)}.")
    parts += [f"## {title}\n\n" + "\n".join(line for _, line in found) for title, found in sections]
    return _page(parts)


def full_file(pages: dict[str, str], sections: list[tuple[str, list[tuple[str, str]]]]) -> str:
    """The content of `llms-full.txt`: the pages in the order of `llms.txt`."""
    return "\n".join(pages[path] for _, found in sections for path, _ in found)


def home_page(page: HomePage) -> str:
    """The copy of Home."""
    parts = [f"# {plain(page.title)}", paragraph(page.lead)]
    if page.totals:
        parts.append(", ".join(f"{total.number} {plain(total.label)}" for total in page.totals))
    if page.install:
        parts += [f"Add the {plain(page.marketplace)} marketplace:", fence(page.install.text)]
    if page.guides:
        parts += ["## Guides", _cards(page.guides.cards)]
        if page.guides.all:
            parts.append(_link(f"View all {page.guides.total} guides", page.guides.all))
    if page.automations:
        parts += ["## Automations", *_groups(page.automations, "###")]
    for plugin in page.plugins:
        parts += _accordion(plugin)
    if not page.plugins:
        parts.append("This marketplace lists no plugins.")
    elif any(row.access for plugin in page.plugins for row in _rows_of(plugin)):
        parts.append(paragraph(page.access_note))
    return _page(parts)


def _rows_of(plugin: Accordion) -> Iterable[HomeRow]:
    return (row for group in plugin.groups for row in group.rows)


def _accordion(plugin: Accordion) -> list[str]:
    about = [f"{_link(f'Open the {plugin.ref.kind} page', plugin.ref.href)}."]
    about += [f"{plain(count)}." for count in plugin.counts]
    if plugin.version:
        about.append(f"Version {plain(plugin.version)}.")
    if plugin.source:
        about.append(f"Source: {_source(plugin.source)}.")
    parts = [f"## {plain(plugin.ref.name)}", paragraph(plugin.summary), " ".join(about)]
    if plugin.note:
        parts.append(paragraph(plugin.note))
    if plugin.hooks_href:
        parts.append(f"{_link(plugin.hooks_link, plugin.hooks_href.partition('#')[0])}.")
    for group in plugin.groups:
        parts += [f"### {group.title}", "\n".join(_home_row(row) for row in group.rows)]
    return parts


def _home_row(row: HomeRow) -> str:
    facts = [plain(count) for count in row.counts]
    if row.model:
        facts = [f"Model: {_model(row.model)}", plain(row.callers)]
    if row.access:
        facts.append(f"Access: {', '.join(plain(service) for service in row.access)}")
    if row.day:
        facts.append(f"Last change: {row.day.label}")
    return _entry(row.ref, row.summary, facts)


def flow_page(page: FlowPage) -> str:
    """The copy of Flow: the relations of the drawing as lists."""
    parts = ["# Flow", paragraph(page.lead)]
    if page.note:
        parts.append(paragraph(page.note))
    for block in page.blocks:
        about = [f"{_link(block.ref.name, block.ref.href)} ({block.ref.kind})", plain(block.counts)]
        if block.source:
            about.append(f"Source: {_source(block.source)}")
        parts += [f"## {plain(block.ref.name)}", f"{'. '.join(about)}."]
        if block.graph:
            parts += _graph(block.graph)
        if block.hooks:
            parts += _hook_list(block.hooks, under_items=block.graph is not None)
    return _page(parts)


def _graph(graph: Graph) -> list[str]:
    parts = [paragraph(graph.too_big)] if graph.too_big else []
    if graph.rows:
        parts.append("\n".join(_graph_row(row) for row in graph.rows))
    if graph.unlinked:
        names = _refs(row.ref for row in graph.unlinked)
        parts.append(f"With no call, mention or script: {names}.")
    return parts


def _graph_row(row: Row) -> str:
    found = [_said(said) for said in (*row.calls, *row.mentions)]
    if row.called_by:
        found.append(f"- Called by {_refs(row.called_by)}")
    if row.reached:
        href = row.reached.href.partition("#")[0]
        found.append(f"- {_link(row.reached.text, href)}")
    if not (row.calls or row.called_by or row.reached):
        none = "Calls nothing" if row.ref.kind == "agent" else "Calls no agent or script"
        found.insert(0, f"- {none}")
    if row.files:
        found.append(f"- Files: {', '.join(_path(name, href) for name, href in row.files)}")
    return item("- ", "\n".join([_ref(row.ref), *found]))


def _hook_list(graph: HookGraph, under_items: bool) -> list[str]:
    """The hooks of a plugin, under a title of their own beside its skills and agents."""
    title = [f"### Hooks of {plain(graph.plugin.name)}", graph.note] if under_items else []
    return [*title, "\n".join(_hook(row) for _, row, _ in graph.rows)]


def _hooks(table_: HookTable) -> list[str]:
    rows = [row for event in table_.events for row in event.rows]
    return [paragraph(table_.note), "\n".join(_hook(row) for row in rows)]


def _hook(row: HookRow) -> str:
    head = plain(row.phrase)
    if row.phrase != row.event:
        head += f" ({code(row.event)})"
    found = []
    if row.tools:
        found.append(f"- Matcher: {', '.join(code(tool) for tool in row.tools)}")
    if row.conditions:
        found.append(f"- Only if {' or '.join(code(found_) for found_ in row.conditions)}")
    found.append(f"- Runs {_run(row)}")
    found += [f"- {plain(line)}" for line in row.how]
    if row.skill:
        found.append(f"- Only while {_ref(row.skill)} is active")
    if row.code is not None:
        found.append(item("- ", f"Full {row.code_label}:\n\n{fence(row.code)}"))
    found += [f"- {code(key)}: {code(value)}" for key, value in row.settings]
    return item("- ", "\n".join([head, *found]))


def _run(row: HookRow) -> str:
    run = row.run
    if run.kind == "words":
        return plain(run.text)
    return _path(run.text, run.href)


def _said(said: Said) -> str:
    target = _ref(said.target) if said.target else _script(said.script)
    if said.owner:
        target += f" from {plain(said.owner)}"
    step = f" in {plain(said.step)}" if said.step else ""
    places = [
        item("- ", f"{place.excerpt} ({_path(place.where, place.href)})") for place in said.places
    ]
    return item("- ", "\n".join([f"{said.verb} {target}{step}", *places]))


def plugin_page(page: PluginPage) -> str:
    """The copy of the page of a plugin or skill folder."""
    parts = [f"# {plain(page.name)}", f"{page.kind_title}."]
    if page.lead:
        parts.append(paragraph(page.lead))
    parts.append(_facts(page.facts, page.href, page.source))
    if page.note:
        parts.append(paragraph(page.note))
    for section in page.sections:
        parts += [_heading(section), *_plugin_section(section)]
    return _page(parts)


def _plugin_section(section: Section) -> list[str]:
    data = section.data
    match section.id:
        case SectionId.INSTALL:
            return [part for row in data for part in (f"{row.label}:", fence(row.copy.text))]
        case SectionId.MAP:
            return _graph(data)
        case SectionId.COMMANDS | SectionId.SKILLS:
            return ["\n".join(_skill_line(line) for line in data)]
        case SectionId.AGENTS:
            return ["\n".join(_agent_line(line) for line in data)]
        case SectionId.PERMISSIONS:
            rows = [[plain(row.service), plain(row.use), _refs(row.agents)] for row in data]
            said = "What its agents can reach, from the tools each one declares."
            return [said, table(["Service", "What for", "Agents"], rows)]
        case SectionId.HOOKS:
            return _hooks(data)
        case SectionId.EVALS:
            return _evals(data)
    raise ValueError(f"no Markdown for the section {section.id}")


def _skill_line(line: SkillLine) -> str:
    uses = [_ref(agent) for agent in line.agents]
    uses += [_script(script) for script in line.scripts]
    facts = [f"Uses {', '.join(uses)}"] if uses else []
    if line.day:
        facts.append(f"Last change: {line.day.label}")
    return _entry(line.ref, line.summary, facts)


def _agent_line(line: AgentLine) -> str:
    called = f"Called by {_refs(line.callers)}" if line.callers else plain(line.uncalled)
    facts = [f"Model: {_model(line.model)}", called]
    if line.day:
        facts.append(f"Last change: {line.day.label}")
    return _entry(line.ref, line.summary, facts)


def item_page(page: ItemPage) -> str:
    """The copy of the page of a skill, agent or command."""
    parts = [f"# {plain(page.name)}", f"{page.kind_title}."]
    parts += [text for text in (page.lead, page.description) if text]
    parts.append(_facts(page.facts, page.href, page.source))
    for section in page.sections:
        parts += [_heading(section), *_item_section(section)]
    return _page(parts)


def _item_section(section: Section) -> list[str]:
    data = section.data
    match section.id:
        case SectionId.CALL:
            hint = [f"After the name: {code(data.hint)}"] if data.hint else []
            return [fence(data.copy.text), *hint]
        case SectionId.ALLOWED:
            return ["\n".join(f"- {code(tool)}" for tool in data)]
        case SectionId.ASK:
            return ["\n".join(f"- {paragraph(copy.text)}" for copy in data)]
        case SectionId.FLOW:
            return [_skill_flow(data)]
        case SectionId.STEPS:
            return ["\n".join(_step(step.number, step.title, step.refs) for step in data)]
        case SectionId.TOUCHES:
            rows = [[plain(row.service), plain(row.use), _refs(row.refs)] for row in data]
            return [table(["Service", "What for", "Through"], rows)]
        case SectionId.SCRIPTS:
            return ["\n".join(_script_row(row) for row in data)]
        case SectionId.NEVER:
            return ["\n".join(item("- ", _boxed(row.box, row.text)) for row in data)]
        case SectionId.FILES:
            return ["\n".join(_file_group(group.folder, group.files) for group in data)]
        case SectionId.EVALS:
            return _evals(data)
        case SectionId.USED_BY | SectionId.CALLED_BY:
            return _used_by(data.calls, data.mentions)
        case SectionId.MENTIONS:
            return [_evidence(data)]
        case SectionId.AUTOMATIONS:
            return [_uses(data)]
        case SectionId.IMPACT:
            return _impact(data)
        case SectionId.RECEIVES:
            return ["\n".join(_input(row) for row in data)]
        case SectionId.RETURNS:
            return [data]
        case SectionId.TOOLS:
            return _tools(data)
        case SectionId.INSTRUCTIONS:
            file = _path(data.path, data.href)
            return [f"File: {file}", data.html]
        case SectionId.DOCUMENT:
            return [data]
        case SectionId.HOOKS:
            return _hooks(data)
    raise ValueError(f"no Markdown for the section {section.id}")


def _skill_flow(flow: SkillFlow) -> str:
    found = [f"{_ref(flow.skill)} calls:", ""]
    for called in flow.called:
        if called.script:
            found.append(f"- {_script(called.script)}, a script outside this repository")
            continue
        line = _ref(called.ref)
        if called.model:
            line += f", model: {_model(called.model)}"
        if called.owner:
            line += f", from {plain(called.owner)}"
        if called.steps:
            line += f", in {plain('; '.join(called.steps))}"
        found.append(f"- {line}: {called.summary}" if called.summary else f"- {line}")
    return "\n".join(found)


def _step(number: str, title: str, refs: list[Ref]) -> str:
    calls = f" (calls {_refs(refs)})" if refs else ""
    return f"- Step {plain(number)}: {title}{calls}"


def _script_row(row) -> str:
    where = _path(row.where, row.where_href)
    folder = f", folder {_path(row.folder, row.url)}" if row.folder else ""
    return item("- ", f"{_script(row)}{folder}\n{row.excerpt} ({where})")


def _file_group(folder: str, files: list[tuple[str, str | None]]) -> str:
    rows = [f"- {_path(name, href)}" for name, href in files]
    return item("- ", "\n".join([code(folder), *rows]))


def _evals(rows: list) -> list[str]:
    parts = []
    for row in rows:
        kind = f". Type: {plain(row.kind)}" if row.kind else ""
        parts.append(f"### {plain(row.tests)}")
        said = " Passes when:" if row.rules else ""
        parts.append(f"Eval {_path(row.name, row.href)}{kind}.{said}")
        parts += [rule.strip() for rule in row.rules]
        if row.request:
            parts += ["Request:", fence(row.request)]
    return parts


def _used_by(calls: list, mentions: list) -> list[str]:
    parts = [_evidence(calls)] if calls else []
    if mentions:
        parts.append("Only mentioned by:" if calls else "Mentioned by:")
        parts.append(_evidence(mentions))
    return parts


def _evidence(rows: list) -> str:
    found = []
    for row in rows:
        verb = f" {row.verb}" if row.verb else ""
        if row.verb and row.step:
            verb += f" in {plain(row.step)}"
        where = _path(row.where, row.href)
        found.append(item("- ", f"{_ref(row.ref)}{verb}\n{row.excerpt} ({where})"))
    return "\n".join(found)


def _impact(data) -> list[str]:
    calls = "calls" if len(data.callers) == 1 else "call"
    parts = [f"Check the {data.callers_word} that {calls} it first: {_refs(data.callers)}."]
    if data.then:
        parts.append(f"Then what mentions {plain(data.then_of)}: {_refs(data.then)}.")
    return parts


def _input(row: InputRow) -> str:
    text = f"{row.name}: {row.text}" if row.name else row.text
    return item("- ", _boxed(row.box, text))


def _boxed(box: str | None, text: str) -> str:
    return f"{box} {text}" if box else text


def _tools(data) -> list[str]:
    if data.every:
        return ["It lists no tools, so it has every tool of the session."]
    if not data.groups:
        return ["It has no tools."]
    return [
        "\n".join(
            f"- {paragraph(service)} ({plain(use)}): {', '.join(code(tool) for tool in tools)}"
            for service, use, tools in data.groups
        )
    ]


def guides_page(page: GuidesPage) -> str:
    """The copy of the home of Guides."""
    parts = ["# Guides", paragraph(page.lead)]
    for group in page.groups:
        if group.title:
            parts.append(f"## {plain(group.title)}")
        parts.append(_cards(group.cards))
    return _page(parts)


def guide_page(page: GuidePage) -> str:
    """The copy of one guide."""
    parts = [f"# {plain(page.name)}", page.html]
    around = [("Previous", page.previous), ("Next", page.next)]
    found = [f"{word}: {_link(other.title, other.href)}" for word, other in around if other]
    if found:
        parts.append(". ".join(found) + ".")
    return _page(parts)


def automations_page(page: AutomationsPage) -> str:
    """The copy of the index of the automations."""
    return _page(["# Automations", paragraph(page.lead), *_groups(page.groups, "##")])


def automation_page(page: AutomationPage) -> str:
    """The copy of one automation: what its graph says, card by card."""
    parts = [f"# {plain(page.name)}", "Automation."]
    if page.description:
        parts.append(paragraph(page.description))
    if len(page.trigger) == 1:
        parts.append(f"- Trigger: {plain(page.trigger[0])}")
    elif page.trigger:
        triggers = "\n".join(item("- ", plain(trigger)) for trigger in page.trigger)
        parts.append(item("- ", f"Triggers:\n{triggers}"))
    if page.used_by.rows:
        parts += ["## Used by", _uses(page.used_by)]
    parts.append("## Cards")
    for node in page.graph.nodes:
        card = node.card
        parts.append(f"### {plain(card.title)}")
        if card.description:
            parts.append(paragraph(card.description))
        if card.tags:
            parts.append(f"Marks: {', '.join(tag.text for tag in card.tags)}.")
        facts = [item("- ", _detail(detail)) for detail in (*node.links, *card.details)]
        parts.append("\n".join(facts))
        steps = []
        for number, step in enumerate(card.steps, 1):
            text = plain(step.text)
            if step.uses:
                text += f" (uses {_part(step.uses)})"
            below = [item("- ", _detail(detail)) for detail in step.details]
            steps.append(item(f"{number}. ", "\n".join([text, *below])))
        parts.append("\n".join(steps))
    return _page(parts)


def _detail(detail: Detail) -> str:
    said = " ".join(_part(part) for part in detail.parts)
    if not detail.label:
        return said
    return f"{plain(detail.label)}: {said}" if said else plain(detail.label)


def _groups(groups: list[GuideGroup], level: str) -> list[str]:
    parts = []
    for group in groups:
        if group.title:
            parts.append(f"{level} {plain(group.title)}")
        parts.append(_cards(group.cards))
    return parts


def _uses(uses: Uses) -> str:
    """A line for each card or step that points here."""
    lines = [
        f"- {_link(use.name, use.href)}: card {plain(use.card)}"
        + (f", step {plain(use.step)}" if use.step else "")
        for use in uses.rows
    ]
    if uses.more:
        lines.append(f"- and {uses.more} more")
    return "\n".join(lines)


def _part(part: Part) -> str:
    text = code(part.text) if part.code else plain(part.text)
    return f"[{text}]({destination(part.href)})" if part.href else text


def _cards(cards: list) -> str:
    return "\n".join(
        f"- {_link(card.title, card.href)}"
        + (f": {plain(card.description)}" if card.description else "")
        for card in cards
    )


def _page(parts: Iterable[str]) -> str:
    return "\n\n".join(part.strip("\n") for part in parts if part) + "\n"


def _heading(section: Section) -> str:
    count = f" ({section.count})" if section.count is not None else ""
    return f"## {plain(section.title)}{count}"


def _facts(facts: list[Fact], href: str | None, source: Source | None) -> str:
    found = [f"- {fact.label}: {_fact(fact)}" for fact in facts]
    if href:
        found.append(f"- {_link('Open on GitHub', href)}")
    if source:
        found.append(f"- Source: {_source(source)}")
    return "\n".join(found)


def _fact(fact: Fact) -> str:
    if fact.ref:
        return _ref(fact.ref)
    if fact.day:
        return fact.day.label
    if fact.model:
        return _model(fact.model)
    return plain(fact.text)


def _model(model: Model) -> str:
    return plain(model.name) if model.name else _SESSION_MODEL


def _entry(ref: Ref, summary: str, facts: list[str]) -> str:
    """A list entry: a name, what it says of itself and its facts below."""
    text = f"{_link(ref.name, ref.href)}: {summary}" if summary else _link(ref.name, ref.href)
    return item("- ", "\n".join([text, f"- {'. '.join(facts)}"] if facts else [text]))


def _ref(ref: Ref) -> str:
    return f"{_link(ref.name, ref.href)} ({ref.kind})"


def _refs(refs: Iterable[Ref]) -> str:
    return ", ".join(_ref(ref) for ref in refs)


def _script(script: ScriptNode) -> str:
    return f"script {code(script.command)} of {_link(script.repository, script.url)}"


def _source(source: Source) -> str:
    return _path(source.repository, source.href) if source.href else plain(source.repository)


def _path(name: str, href: str | None) -> str:
    """A file, linked when it has an address."""
    return f"[{code(name)}]({destination(href)})" if href else code(name)


def _link(name: str, href: str) -> str:
    return f"[{plain(name)}]({destination(href)})"
