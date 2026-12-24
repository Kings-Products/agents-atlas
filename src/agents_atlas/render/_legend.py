"""The Icons page: what each icon, colour and border means on this site."""

from collections import Counter
from dataclasses import dataclass

from ..model import ItemKind
from ._context import SiteContext
from ._format import installable, skill_folders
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
    folders = skill_folders(ctx.model.plugins)
    skills, agents = ctx.of_kind(ItemKind.SKILL), ctx.of_kind(ItemKind.AGENT)
    rows = [
        TypeRow(
            "plugin",
            "Plugin",
            "A package of skills and agents that is installed at once.",
            plugin_ref(links, plugins[0]) if plugins else None,
        ),
        TypeRow(
            "skill",
            "Skill",
            "Instructions the session follows when the user asks for something.",
            ref(ctx, links, skills[0].ref) if skills else None,
        ),
        TypeRow(
            "agent",
            "Agent",
            "A separate worker that a skill calls for one job.",
            ref(ctx, links, agents[0].ref) if agents else None,
        ),
    ]
    if folders:
        folder = TypeRow(
            "folder",
            "Skill folder",
            "Skills kept in a folder of the repository, outside any plugin: nothing to install.",
            plugin_ref(links, folders[0]),
        )
        # A repository with no plugin has nothing to say about plugins.
        if plugins:
            rows.insert(1, folder)
        else:
            rows[0] = folder
    if script:
        what = f"A command of {script.repository} that a skill runs."
        rows.append(TypeRow("script", "Script", what, script=script))
    return rows
