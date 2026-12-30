"""Typed data handed to the templates."""

from dataclasses import dataclass, field
from enum import StrEnum

from markupsafe import Markup

from ..model import ItemKind, ItemRef, Plugin
from ._context import SiteContext
from ._format import Day, model_logo, model_name
from ._links import PageLinks

KIND_TITLES = {ItemKind.SKILL: "Skill", ItemKind.AGENT: "Agent", ItemKind.COMMAND: "Command"}


class SectionId(StrEnum):
    """The sections of a page; each has the template `templates/sections/<id>.html`."""

    AGENTS = "agents"
    ALLOWED = "allowed"
    ASK = "ask"
    AUTOMATIONS = "automations"
    """The automations with a step that uses the item."""
    CALL = "call"
    CALLED_BY = "called-by"
    COMMANDS = "commands"
    """The slash commands of a plugin; `SCRIPTS` are the commands of other repositories."""
    DOCUMENT = "document"
    """A page of the guides folder attached to the item; an item may have several."""
    EVALS = "evals"
    FILES = "files"
    FLOW = "flow"
    HOOKS = "hooks"
    IMPACT = "impact"
    INSTALL = "install"
    INSTRUCTIONS = "instructions"
    MAP = "map"
    MENTIONS = "mentions"
    NEVER = "never"
    PERMISSIONS = "permissions"
    RECEIVES = "receives"
    RETURNS = "returns"
    SCRIPTS = "scripts"
    SKILLS = "skills"
    STEPS = "steps"
    TOOLS = "tools"
    TOUCHES = "touches"
    USED_BY = "used-by"


@dataclass(frozen=True, slots=True)
class Ref:
    """The name of a plugin, skill folder, skill, agent or command, linked to its page."""

    kind: str
    name: str
    href: str


@dataclass(frozen=True, slots=True)
class Model:
    """The model of an agent; `name` is None when it takes the session's."""

    name: str | None
    logo: str | None


@dataclass(frozen=True, slots=True)
class Crumb:
    """One step of the trail above a title."""

    label: str
    href: str | None = None
    ref: Ref | None = None


@dataclass(frozen=True, slots=True)
class Fact:
    """A labelled value of a page: a text, a date, a model or a name."""

    label: str
    text: str | None = None
    day: Day | None = None
    model: Model | None = None
    ref: Ref | None = None


@dataclass(frozen=True, slots=True)
class Copy:
    """A text with its copy button."""

    text: str
    label: str
    code: bool = True


@dataclass(frozen=True, slots=True)
class Source:
    """The other repository something lives in; `href` is None when it has no address."""

    href: str | None
    repository: str


@dataclass(frozen=True, slots=True)
class Section:
    """A block of a page, drawn by `templates/sections/<id>.html`."""

    id: SectionId
    title: str
    data: object
    count: int | None = None
    folded: bool = False
    anchor: str = ""
    """Its id on the page, when `id` alone would not be unique."""


@dataclass(frozen=True, slots=True)
class TreeGroup:
    """The items of one kind of a plugin in the sidebar."""

    title: str
    entries: list[Ref]


@dataclass(frozen=True, slots=True)
class TreePlugin:
    """A plugin of the sidebar; only the open one is filled, the script fills the others."""

    ref: Ref
    path: str
    open: bool
    has_items: bool
    groups: list[TreeGroup] = field(default_factory=list)
    hooks: int = 0
    """How many hooks it has."""


@dataclass(frozen=True, slots=True)
class GuideCard:
    """A guide as a card."""

    title: str
    href: str
    description: str


@dataclass(frozen=True, slots=True)
class GuideGroup:
    """The guides below one title; `title` is empty above the first one."""

    title: str
    cards: list[GuideCard]


@dataclass(frozen=True, slots=True)
class GuideEntry:
    """A guide in the sidebar."""

    title: str
    href: str
    current: bool


@dataclass(frozen=True, slots=True)
class GuideTree:
    """The guides of one section of the sidebar."""

    title: str
    entries: list[GuideEntry]


@dataclass(frozen=True, slots=True)
class TextLinks:
    """Links to the site as Markdown; `page` is None on a page without a copy."""

    index: str
    full: str
    page: str | None


@dataclass(frozen=True, slots=True)
class Shell:
    """What surrounds the content of every page."""

    title: str
    description: str
    site_name: str
    favicon: str
    favicon_type: str
    root: str
    stylesheets: list[str]
    data_script: str
    script: str
    flow_script: str
    map_script: str
    """The script of the drawings, for the pages that have one."""
    home: str
    flow: str
    icons: str
    current: str
    """Path of the page."""
    tree_label: str
    tree: Markup
    """The list of plugins of the sidebar, already drawn; empty without plugins."""
    footer: str
    repository: Source | None
    guides: str | None = None
    """Link to the Guides page; None on a site without guides."""
    folders: bool = False
    """Whether the site has skill folders."""
    tree_name: str = "Plugins"
    """What the list of the sidebar holds, for who does not see it."""
    guide_tree: list[GuideTree] | None = None
    """Takes the place of the plugins in the sidebar; only on the pages of Guides."""
    icon: str | None = None
    """Image beside the site name; None for the drawing of the product."""
    kinds: list[ItemKind] = field(default_factory=list)
    """The kinds of item the site has at least one of."""
    llms: TextLinks | None = None
    """None when the site is not published as text."""
    hooks: bool = False
    """Whether the site has any hook."""
    automations: str | None = None
    """Link to the Automations page; None on a site without automations."""
    automation_tree: list[GuideTree] | None = None
    """Takes the place of the plugins in the sidebar; only on the pages of Automations."""
    layout: str = "base.html"
    """The template every page extends: the whole page, or its content alone for a host page."""
    theme: str = "auto"
    """The theme setting of a page inside a host page."""

    @property
    def hosted(self) -> bool:
        """Whether the page goes inside a page of another site."""
        return self.layout != "base.html"


def ref(ctx: SiteContext, links: PageLinks, target: ItemRef) -> Ref:
    """The linked name of a skill, agent or command."""
    return Ref(str(target.kind), target.name, links.item(target))


def plugin_ref(links: PageLinks, plugin: Plugin) -> Ref:
    """The linked name of a plugin or skill folder."""
    return Ref(str(plugin.kind), plugin.name, links.plugin(plugin.name))


def model_view(model: str | None) -> Model:
    """The model of an agent with the icon of its maker."""
    name = model_name(model)
    return Model(name, model_logo(name) if name else None)
