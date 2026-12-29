"""Typed model of a read repository.

Everything the reader derives is a dataclass or an enum. Front matter values that are passed through
untouched (grader settings) stay in plain mappings, aliased as `YamlMapping`. `Model.to_dict` gives
the JSON-ready form: plain strings, numbers, lists and mappings that are copies, so the result can
be dumped by any serialiser and changed freely. Every `source` and `path` is relative to the root of
the repository the plugin was read from.
"""

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any, TypeAlias

YamlMapping: TypeAlias = dict[str, Any]
"""A mapping read from YAML and kept as written, with string keys."""


class PluginKind(StrEnum):
    """What an entry of `Model.plugins` is."""

    PLUGIN = "plugin"
    FOLDER = "folder"
    """A group of folders of items outside any plugin: it cannot be installed."""


class ItemKind(StrEnum):
    """What a named item of a plugin is."""

    SKILL = "skill"
    AGENT = "agent"
    COMMAND = "command"
    """A slash command of a plugin, not a `Command` of another repository."""


class RelationKind(StrEnum):
    """How one item refers to another."""

    CALLS = "calls"
    MENTIONS = "mentions"


@dataclass(frozen=True, slots=True)
class ItemRef:
    """Points at a skill, an agent or a slash command of a plugin."""

    plugin: str
    kind: ItemKind
    name: str


@dataclass(frozen=True, slots=True)
class Step:
    """A numbered `##` heading of a skill."""

    number: str
    """As written, such as `2` or `2b`."""
    title: str
    line: int


@dataclass(frozen=True, slots=True)
class Relation:
    """One item naming or calling another, with the evidence."""

    source: ItemRef
    target: ItemRef
    kind: RelationKind
    file: str
    line: int
    excerpt: str
    step: Step | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON-ready form."""
        return {
            "from": asdict(self.source),
            "to": asdict(self.target),
            "kind": str(self.kind),
            "file": self.file,
            "line": self.line,
            "excerpt": self.excerpt,
            "step": {"number": self.step.number, "title": self.step.title} if self.step else None,
        }


@dataclass(frozen=True, slots=True)
class Command:
    """A command line tool of another repository that a skill runs, as a config rule says.

    It has nothing to do with a slash command of a plugin, which is a `SlashCommand`.
    """

    command: str
    repository: str
    folder: str | None
    url: str
    line: int
    excerpt: str


@dataclass(frozen=True, slots=True)
class ToolGroup:
    """The tools of an agent that reach one service."""

    service: str
    tools: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Hook:
    """One handler that Claude Code runs by itself on an event.

    Event and type are kept as written, so one that this version does not know is still shown. The
    values of HTTP headers and environment variables may be secrets and are never kept: only their
    names are.
    """

    event: str
    matcher: str | None
    """What filters the event, as written; `None` for everything."""
    type: str
    """`command`, `http`, `mcp_tool`, `prompt`, `agent` or what the file says."""
    condition: str | None = None
    """The `if` of the handler."""
    command: str | None = None
    args: tuple[str, ...] = ()
    url: str | None = None
    """Without its user, password and query."""
    server: str | None = None
    tool: str | None = None
    prompt: str | None = None
    model: str | None = None
    timeout: float | None = None
    """Seconds, as written."""
    background: bool = False
    """Whether it says `async`."""
    rewakes: bool = False
    """Whether it says `asyncRewake`."""
    settings: tuple[tuple[str, str], ...] = ()
    """Every other key with its value as text."""
    script: str | None = None
    """Name of the file that its command runs, when one can be told."""
    script_path: str | None = None
    """Path of that file in the repository, when it is there."""
    source: str = ""
    """The file that declares it."""

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON-ready form."""
        data = _jsonable(asdict(self))
        data["settings"] = dict(self.settings)
        return data


@dataclass(frozen=True, slots=True)
class Grader:
    """One check of an eval."""

    name: str
    type: str | None
    settings: YamlMapping
    """Every front matter key but `type`."""
    text: str


@dataclass(frozen=True, slots=True)
class Eval:
    """A test case read from `evals/<name>/`."""

    name: str
    description: str | None
    """What the case tests."""
    tags: tuple[str, ...]
    prompt: str
    graders: tuple[Grader, ...]
    path: str
    """Path of the prompt file."""
    owner: ItemRef | None
    """The skill or agent the case tests; `None` keeps it at plugin level."""
    updated: str | None


@dataclass(slots=True)
class Skill:
    """A skill read from `skills/<folder>/SKILL.md`."""

    name: str
    description: str
    summary: str
    """The first sentence of the description."""
    phrases: tuple[str, ...]
    """The quoted phrases of the description: what a person can say to ask for it."""
    steps: tuple[Step, ...]
    limits: tuple[str, ...]
    files: tuple[str, ...]
    """Other files of the skill folder, relative to it."""
    source: str
    updated: str | None
    body: str
    evals: tuple[str, ...] = ()
    """Names of the plugin's evals that this skill owns."""
    commands: tuple[Command, ...] = ()
    hooks: tuple[Hook, ...] = ()
    """Hooks of its front matter; left out of the JSON form when there is none."""


@dataclass(slots=True)
class SlashCommand(Skill):
    """A slash command of a plugin: a prompt run by name, as `/plugin:name`.

    Claude Code treats it as a skill kept in one file, so it has all a skill has; `commands` are
    the tools of other repositories it runs, as for a skill.
    """

    argument_hint: str | None = None
    """What to write after the name."""
    allowed_tools: tuple[str, ...] = ()
    """Tools it may use without asking."""
    model: str | None = None
    """`None` runs on the model of the session."""


@dataclass(slots=True)
class Agent:
    """An agent read from `agents/<file>.md`."""

    name: str
    description: str
    summary: str
    model: str | None
    """`None` inherits the model of the session."""
    tools: tuple[ToolGroup, ...] | None
    """`None` when the file lists none, so the agent has every tool of the session."""
    inputs: tuple[str, ...]
    outputs: str
    """The output section as written."""
    limits: tuple[str, ...]
    source: str
    updated: str | None
    body: str
    evals: tuple[str, ...] = ()


@dataclass(slots=True)
class Plugin:
    """A plugin, read from a folder or only listed by the marketplace, or a group of folders."""

    name: str
    """The name of the marketplace entry, which installs it, or the name of the folder."""
    namespace: str | None
    """The name of its manifest, which prefixes its skills and agents; `None` for a folder."""
    version: str | None
    description: str | None
    folder: str | None
    """Folder inside the repository it was read from, empty for its root; `None` when not read."""
    repository: str | None
    external: bool
    """Whether it lives in another repository."""
    read: bool
    """Whether its files were read."""
    install: str | None
    updated: str | None
    ref: str | None
    """Commit of the repository it was read from."""
    skills: list[Skill] = field(default_factory=list)
    agents: list[Agent] = field(default_factory=list)
    evals: list[Eval] = field(default_factory=list)
    kind: PluginKind = PluginKind.PLUGIN
    """Left out of the JSON form of a plugin."""
    slash_commands: list[SlashCommand] = field(default_factory=list)
    """Left out of the JSON form when there is none."""
    hooks: list[Hook] = field(default_factory=list)
    """Hooks of its files and manifest, not those of its skills; left out of the JSON form when
    there is none."""

    def by_kind(
        self,
    ) -> tuple[tuple[ItemKind, list[SlashCommand] | list[Skill] | list[Agent]], ...]:
        """Its items by kind, in the order the site lists them."""
        return (
            (ItemKind.COMMAND, self.slash_commands),
            (ItemKind.SKILL, self.skills),
            (ItemKind.AGENT, self.agents),
        )


@dataclass(frozen=True, slots=True)
class Marketplace:
    """The catalogue that lists the plugins of a repository."""

    name: str
    owner: str | None
    description: str | None
    repository: str | None
    install: str | None
    """The command that adds the marketplace."""


@dataclass(frozen=True, slots=True)
class Problem:
    """Something wrong with a file; it may still have been read."""

    path: str
    reason: str
    plugin: str | None = None
    """Set when the file belongs to a plugin of another repository."""


@dataclass(frozen=True, slots=True)
class AutomationOption:
    """Why a card of an automation is optional, and what turns it on."""

    reason: str | None = None
    setting: str | None = None
    default: str | None = None
    """Value of the setting when nothing is set, as written."""
    guide: str | None = None
    """A page of the guides, with an optional `#section`."""


@dataclass(frozen=True, slots=True)
class AutomationStep:
    """One thing a card does."""

    name: str
    uses: str | None = None
    """Skill, agent, command or script as written."""
    note: str | None = None
    waits: str | None = None
    """What the user has to do; empty when the file only says that it waits."""
    item: ItemRef | None = None
    """The skill, agent or command that `uses` names."""
    url: str | None = None
    """Address of the script that `uses` names."""
    file: str | None = None
    """Script file that `uses` names, from the root of the repository of `file_plugin`."""
    file_plugin: str | None = None
    automation: str | None = None
    """Id of the automation this step starts."""


@dataclass(frozen=True, slots=True)
class Handover:
    """What a card passes to one that needs it."""

    card: str
    values: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AutomationCard:
    """A part of an automation; `needs` names cards of the same one and has no cycle."""

    id: str
    name: str
    description: str | None = None
    note: str | None = None
    needs: tuple[str, ...] = ()
    passes: tuple[Handover, ...] = ()
    optional: AutomationOption | None = None
    when: str | None = None
    automation: str | None = None
    """Id of the automation this card starts."""
    waits: str | None = None
    steps: tuple[AutomationStep, ...] = ()


@dataclass(frozen=True, slots=True)
class Automation:
    """A process of the repository, described in one YAML file."""

    id: str
    """File name without its extension."""
    name: str
    description: str | None
    trigger: tuple[str, ...]
    cards: tuple[AutomationCard, ...]
    source: str
    group: str | None = None
    """Title the lists of automations put it under."""


@dataclass(slots=True)
class Model:
    """Everything read from one repository."""

    repository: str | None
    """`owner/name`, when known."""
    ref: str | None
    marketplace: Marketplace | None = None
    plugins: list[Plugin] = field(default_factory=list)
    relations: list[Relation] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    automations: list[Automation] = field(default_factory=list)
    """Left out of the JSON form when there is none."""
    automation_groups: tuple[str, ...] = ()
    """The order the groups are listed in, from the config; not in the JSON form."""

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON-ready form."""
        data = {
            "repository": self.repository,
            "ref": self.ref,
            "marketplace": asdict(self.marketplace) if self.marketplace else None,
            "plugins": [_plugin_dict(plugin) for plugin in self.plugins],
            "relations": [relation.to_dict() for relation in self.relations],
            "problems": [asdict(problem) for problem in self.problems],
        }
        if self.automations:
            data["automations"] = [_jsonable(asdict(found)) for found in self.automations]
        return data


def _plugin_dict(plugin: Plugin) -> dict[str, Any]:
    data = _jsonable(asdict(plugin))
    if plugin.kind is PluginKind.PLUGIN:
        del data["kind"]
    if not plugin.slash_commands:
        del data["slash_commands"]
    _hooks_to_dict(data, plugin.hooks)
    for kind, items in (("skills", plugin.skills), ("slash_commands", plugin.slash_commands)):
        for entry, item in zip(data.get(kind, []), items, strict=True):
            _hooks_to_dict(entry, item.hooks)
    return data


def _hooks_to_dict(data: dict[str, Any], hooks: Sequence[Hook]) -> None:
    """Write the hooks of a plugin or skill in their JSON form, or no key without any."""
    if hooks:
        data["hooks"] = [hook.to_dict() for hook in hooks]
    else:
        del data["hooks"]


def _jsonable(value: Any) -> Any:
    """Copy a tree of dataclass fields into lists, mappings and plain strings."""
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, StrEnum):
        return str(value)
    return deepcopy(value)
