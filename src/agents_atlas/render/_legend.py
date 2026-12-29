"""The Icons page: what each icon, colour and border means on this site."""

from collections import Counter
from dataclasses import dataclass

from ..model import ItemKind, PluginKind
from ._context import SiteContext
from ._format import folder_groups, folder_noun, installable, plural_kinds, typed_name
from ._links import PageLinks
from ._plugin_page import ScriptRef
from ._text import source_of
from ._views import Crumb, Ref, Source, model_view, plugin_ref, ref

_MAKERS = (
    ("claude", "Claude", "haiku, sonnet, opus and fable."),
    ("openai", "OpenAI", "GPT models."),
    ("gemini", "Gemini", "Gemini models."),
)


@dataclass(frozen=True, slots=True)
class TypeRow:
    """A kind of thing with an example of this repository."""

    icon: str
    name: str
    what: str
    example: Ref | None = None
    script: ScriptRef | None = None


@dataclass(frozen=True, slots=True)
class MakerRow:
    """A model maker with the models the agents declare."""

    logo: str
    name: str
    what: str
    models: list[tuple[str, int]]


@dataclass(frozen=True, slots=True)
class IconsPage:
    """Everything the Icons template draws."""

    crumbs: list[Crumb]
    types: list[TypeRow]
    makers: list[MakerRow]
    inherit: list[Ref]
    source: Source | None
    script: ScriptRef | None


def build_icons_page(ctx: SiteContext, links: PageLinks) -> IconsPage:
    """Build the data of the Icons page."""
    models: dict[str, Counter[str]] = {}
    inherit = []
    for item in ctx.of_kind(ItemKind.AGENT):
        model = model_view(item.data.model)
        if not model.name:
            inherit.append(ref(ctx, links, item.ref))
        elif model.logo:
            models.setdefault(model.logo, Counter())[model.name] += 1
    script = None
    if ctx.scripts:
        command = ctx.scripts[min(ctx.scripts)][0][1]
        script = ScriptRef(command.command, command.repository, command.url)
    external = (source_of(plugin) for plugin in ctx.model.plugins)
    return IconsPage(
        crumbs=[Crumb("Icons")],
        types=_types(ctx, links, script),
        makers=[
            MakerRow(logo, name, what, sorted(models[logo].items(), key=lambda m: (-m[1], m[0])))
            for logo, name, what in _MAKERS
            if logo in models
        ],
        inherit=inherit,
        source=next((source for source in external if source), None),
        script=script,
    )


def _types(ctx: SiteContext, links: PageLinks, script: ScriptRef | None) -> list[TypeRow]:
    plugins = installable(ctx.model.plugins)
    folders = folder_groups(ctx.model.plugins)
    skills, agents = ctx.of_kind(ItemKind.SKILL), ctx.of_kind(ItemKind.AGENT)
    commands = ctx.of_kind(ItemKind.COMMAND)
    rows = []
    if plugins:
        held = plural_kinds(ctx.named("skill", "agent", joiner="and"))
        what = f"A package of {held} that is installed at once."
        rows.append(TypeRow("plugin", "Plugin", what, plugin_ref(links, plugins[0])))
    if folders:
        held = [
            word
            for word, found in (
                ("commands", any(folder.slash_commands for folder in folders)),
                ("skills", any(folder.skills for folder in folders)),
                ("agents", any(folder.agents for folder in folders)),
            )
            if found
        ]
        listed = " and ".join(filter(None, [", ".join(held[:-1]), held[-1]]))
        where = "a folder" if len(held) == 1 else "folders"
        what = f"{listed.capitalize()} kept in {where} of the repository, outside any plugin: "
        title = folder_noun(ctx.model.plugins).capitalize()
        ref_ = plugin_ref(links, folders[0])
        rows.append(TypeRow("folder", title, f"{what}nothing to install.", ref_))
    if commands:
        forms = dict.fromkeys(
            typed_name(entry, "name") if entry.kind is PluginKind.FOLDER else "/plugin:name"
            for entry in ctx.model.plugins
            if entry.slash_commands
        )
        what = f"A prompt kept in one file, run by name as {' or '.join(forms)}."
        rows.append(TypeRow("command", "Command", what, ref(ctx, links, commands[0].ref)))
    if skills:
        what = "Instructions the session follows when the user asks for something."
        rows.append(TypeRow("skill", "Skill", what, ref(ctx, links, skills[0].ref)))
    if agents:
        caller = ctx.named("skill")
        what = f"A separate worker that a {caller} calls for one job."
        if not caller:
            what = "A separate worker that does one job."
        rows.append(TypeRow("agent", "Agent", what, ref(ctx, links, agents[0].ref)))
    for entry in ctx.model.plugins:
        hooks = ctx.hooks_of(entry)
        if hooks:
            what = "A command that Claude Code runs by itself when something happens."
            event = hooks[0][0].event
            page = f"{links.plugin(entry.name)}#hooks"
            rows.append(TypeRow("hook", "Hook", what, Ref("hook", event, page)))
            break
    if script:
        what = f"A command of {script.repository} that a skill runs."
        rows.append(TypeRow("script", "Script", what, script=script))
    if ctx.model.automations:
        first = ctx.model.automations[0]
        what = "A process of the repository, drawn as cards of numbered steps."
        example = Ref("automation", first.name, links.automation(first.id))
        rows.append(TypeRow("automation", "Automation", what, example))
    return rows
