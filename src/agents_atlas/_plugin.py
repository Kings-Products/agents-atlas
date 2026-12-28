"""Reads the skills, agents, slash commands and evals of one plugin, or a group of folders.

A group has no plugin: as Claude Code reads a project, an agent of it is called what its front
matter says, whatever subfolder holds it, a file it would not load is not an agent, and a skill
wins over a command of its name.

A slash command is named after its path, as Claude Code does: `db/migrate.md` of a commands folder
is `db:migrate`, and the `name` of its front matter is not used. A folder with a `SKILL.md` inside a
commands folder is one command, named after the folder.
"""

import posixpath
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from . import _markdown
from ._commands import find_commands
from ._config import CommandRule
from ._discovery import Found, MappedCommand
from ._files import FileError, Tree
from ._hooks import front_matter_hooks, plugin_hooks
from ._tools import group_tools, split_tools
from ._unicode import clean
from ._yaml import FrontMatter, split_front_matter
from .model import (
    Agent,
    Eval,
    Grader,
    Hook,
    ItemKind,
    ItemRef,
    PluginKind,
    Skill,
    SlashCommand,
)

_COMPONENT_FOLDERS = ("agents", "commands", "evals", "hooks", "skills")
MAX_AGENT_NAME = 256

FolderId = tuple[int, int]
"""The device and inode of a folder, the same however its path is written."""


@dataclass
class Document:
    """The text of a skill, agent or slash command, kept to find the relations."""

    ref: ItemRef
    namespace: str | None
    """The prefix that names the item from outside, such as `plugin:name`; `None` without one."""
    path: str
    description: str
    description_line: int
    lines: list[_markdown.Line]


@dataclass(slots=True)
class Items:
    """What one plugin holds."""

    skills: list[Skill] = field(default_factory=list)
    agents: list[Agent] = field(default_factory=list)
    slash_commands: list[SlashCommand] = field(default_factory=list)
    evals: list[Eval] = field(default_factory=list)
    hooks: list[Hook] = field(default_factory=list)
    documents: list[Document] = field(default_factory=list)


def read_items(
    tree: Tree,
    found: Found,
    dates: dict[str, str],
    rules: Sequence[CommandRule],
    listed: set[FolderId],
) -> Items:
    """Read a plugin or group of folders; a file that cannot be used is reported and left out.

    Args:
        tree: The repository that holds the plugin.
        found: The plugin.
        dates: Path to date of last change, from the history of the tree.
        rules: The command rules of the config.
        listed: The skill folders and agent and command files read so far, updated with those
            read now. A group leaves them out, so the plugins are to be read first.
    """
    return _Reader(tree, found, dates, rules, listed).read()


class _Reader:
    def __init__(
        self,
        tree: Tree,
        found: Found,
        dates: dict[str, str],
        rules: Sequence[CommandRule],
        listed: set[FolderId],
    ) -> None:
        self.tree = tree
        self.kind = found.kind
        self.listed = listed
        self.plugin = found.name
        self.namespace = found.namespace
        self.folder = found.folder
        self.layout = found.layout
        self.sources = found.sources
        self.dates = dates
        self.rules = rules
        self.items = Items()
        self.skill_names: set[str] = set()
        self.agent_names: set[str] = set()
        self.slash_names: set[str] = set()

    def read(self) -> Items:
        if self.kind is PluginKind.FOLDER:
            self._group()
        else:
            self._skills()
            self._agents()
            self._slash_commands()
            self._evals()
            self.items.hooks = plugin_hooks(self.tree, self.plugin, self.folder, self.layout)
        self.items.skills.sort(key=lambda skill: skill.name)
        self.items.agents.sort(key=lambda agent: agent.name)
        self.items.slash_commands.sort(key=lambda command: command.name)
        self._report_shared_names()
        self._attach_evals()
        return self.items

    def _path(self, *parts: str) -> str:
        return "/".join(part for part in (self.folder, *parts) if part)

    def _skills(self) -> None:
        folders: list[str] = []
        if self.layout.default_skills:
            folders += self._skill_folders(self._path("skills"))
        for listed in self.layout.skill_paths:
            path = self._path(listed)
            if self.tree.exists(f"{path}/SKILL.md" if path else "SKILL.md"):
                folders.append(path)
            elif not path or self.tree.folder(path):
                folders += self._skill_folders(path)
            else:
                self.tree.report(path, "listed skills folder not found")
        single = not (self.layout.lists_skills or self.tree.exists(self._path("skills")))
        if single and self.tree.exists(self._path("SKILL.md")):
            folders.append(self.folder)
        for folder in dict.fromkeys(folders):
            self._skill(folder)

    def _group(self) -> None:
        """Read the items of a group that no plugin or earlier group has."""
        skills, agents = self.sources.skills, self.sources.agents
        if skills is not None:
            for folder in self._unlisted(skills, "skills", self._skill_folders(skills)):
                self._skill(folder)
        if agents is not None:
            for file in self._unlisted(agents, "agents", self._markdown_below(agents)):
                self._agent(file, "")
        if self.sources.slash_commands is not None:
            self._slash_folder(self.sources.slash_commands)
        if not (self.items.skills or self.items.agents or self.items.slash_commands):
            found = (
                ("skill", self.sources.skills),
                ("agent", self.sources.agents),
                ("command", self.sources.slash_commands),
            )
            *others, last = [kind for kind, path in found if path is not None]
            kinds = f"{', '.join(others)} or {last}" if others else last
            self.tree.report(self.folder or ".", f"no {kinds} to list, so the folder is left out")

    def _markdown_below(self, path: str) -> list[str]:
        """List the Markdown files at any depth below a folder that can be agents.

        README files are documentation and a `SKILL.md` is a skill.
        """
        return [
            posixpath.join(path, file)
            for file in self.tree.files_below(path)
            if file.endswith(".md") and file.rsplit("/", 1)[-1] not in ("README.md", "SKILL.md")
        ]

    def _unlisted(self, where: str, items: str, paths: list[str]) -> list[str]:
        """Leave out, and report, what was listed already."""
        new = [path for path in paths if self._identity(path) not in self.listed]
        if repeated := len(paths) - len(new):
            self.tree.report(where or ".", f"{items} already listed: {repeated} not repeated")
        return new

    def _list(self, path: str) -> None:
        if identity := self._identity(path):
            self.listed.add(identity)

    def _identity(self, folder: str) -> FolderId | None:
        found = self.tree.info(folder)
        return (found.st_dev, found.st_ino) if found else None

    def _skill_folders(self, parent: str) -> list[str]:
        """List the folders below `parent` that hold a `SKILL.md`."""
        children = (
            f"{parent}/{name}" if parent else name
            for name, is_folder in self.tree.children(parent)
            if is_folder
        )
        return [folder for folder in children if self.tree.exists(f"{folder}/SKILL.md")]

    def _skill(self, base: str) -> None:
        path = f"{base}/SKILL.md" if base else "SKILL.md"
        if self.tree.excluded(path):
            return
        # A skill that is the whole plugin has no folder of its own to be named after.
        at_root = base == self.folder
        fallback = (self.namespace if at_root else None) or base.rsplit("/", 1)[-1]
        read = self._item(path, "", fallback, self.skill_names)
        if not read:
            return
        text, front, name, description = read
        body = _markdown.lines(front.body, front.body_line)
        self._document(ItemKind.SKILL, name, path, description, text, body)
        files = self._root_files() if at_root else self.tree.files_below(base)
        self.items.skills.append(
            Skill(
                name=name,
                description=description,
                summary=_markdown.summary(description),
                phrases=tuple(_markdown.phrases(description)),
                steps=tuple(_markdown.steps(body)),
                limits=_limits(body),
                files=tuple(clean(file) for file in files if file != "SKILL.md"),
                source=clean(path),
                updated=self.dates.get(base),
                body=front.body,
                commands=find_commands(text, self.rules),
                hooks=self._front_hooks(path, front),
            )
        )
        self._list(base)

    def _root_files(self) -> list[str]:
        """List the files of a skill that is the whole plugin: all but the other components."""
        return [
            file
            for file in self.tree.files_below(self.folder)
            if not file.startswith(".") and file.split("/")[0] not in _COMPONENT_FOLDERS
        ]

    def _agents(self) -> None:
        if self.layout.agent_files is None:
            base = self._path("agents")
            for file in self.tree.files_below(base):
                *folders, last = file.split("/")
                if last.endswith(".md") and last != "README.md":
                    self._agent(f"{base}/{file}", "".join(f"{name}:" for name in folders))
            return
        for listed in self.layout.agent_files:
            path = self._path(listed)
            if not path.endswith(".md"):
                self.tree.report(path or ".", "an agents entry must be a .md file")
            elif not self.tree.excluded(path):
                self._agent(path, "")

    def _agent(self, path: str, scope: str) -> None:
        """Read one agent; `scope` is the prefix its subfolders give its name."""
        fallback = path.rsplit("/", 1)[-1].removesuffix(".md")
        in_group = self.kind is PluginKind.FOLDER
        read = self._item(path, scope, fallback, self.agent_names, claude_skips=in_group)
        if not read:
            return
        text, front, name, description = read
        data = front.data or {}
        body = _markdown.lines(front.body, front.body_line)
        self._document(ItemKind.AGENT, name, path, description, text, body)
        self._list(path)
        model = data.get("model")
        self.items.agents.append(
            Agent(
                name=name,
                description=description,
                summary=_markdown.summary(description),
                model=str(model) if model else None,
                tools=group_tools(data.get("tools")),
                inputs=tuple(_markdown.items(_markdown.input_section(body))),
                outputs=_markdown.section_text(_markdown.output_section(body)),
                limits=_limits(body),
                source=clean(path),
                updated=self.dates.get(path),
                body=front.body,
            )
        )

    def _slash_commands(self) -> None:
        declared = self.layout.command_paths
        for listed in ("commands",) if declared is None else declared:
            path = self._path(listed)
            if path.endswith(".md") and self.tree.exists(path):
                if not self.tree.excluded(path):
                    self._slash_command(path, path.rsplit("/", 1)[-1].removesuffix(".md"))
            elif not path or self.tree.folder(path):
                self._slash_folder(path)
            elif declared is not None:
                self.tree.report(path, "listed commands path not found")
        for mapped in self.layout.mapped_commands:
            self._mapped(mapped)

    def _slash_folder(self, base: str) -> None:
        files = self.tree.files_below(base)
        if self.kind is PluginKind.FOLDER:
            paths = [posixpath.join(base, file) for file in files if file.endswith(".md")]
            new = set(self._unlisted(base, "commands", paths))
            files = [f for f in files if not f.endswith(".md") or posixpath.join(base, f) in new]
        skills = {
            file.rpartition("/")[0] for file in files if file.rsplit("/", 1)[-1] == "SKILL.md"
        }
        for file in files:
            folder, _, last = file.rpartition("/")
            if not last.endswith(".md"):
                continue
            parts = file.split("/")[:-1]
            above = ("/".join(parts[:end]) for end in range(len(parts) + 1))
            owner = next((found for found in above if found in skills), None)
            path = f"{base}/{file}" if base else file
            if owner is None:
                self._slash_command(path, ":".join([*parts, last.removesuffix(".md")]))
            elif owner == folder and last == "SKILL.md":
                name = owner.replace("/", ":") or base.rsplit("/", 1)[-1] or self.plugin
                below = self.tree.files_below(path.rpartition("/")[0])
                self._slash_command(path, name, files=tuple(f for f in below if f != "SKILL.md"))

    def _mapped(self, mapped: MappedCommand) -> None:
        if mapped.source is None:
            self._slash_command(mapped.declared_in, mapped.name, mapped=mapped)
            return
        path = self._path(mapped.source)
        if not path.endswith(".md"):
            self.tree.report(path or ".", "a command source must be a .md file")
        elif not self.tree.excluded(path):
            self._slash_command(path, mapped.name, mapped=mapped)

    def _slash_command(
        self,
        path: str,
        name: str,
        mapped: MappedCommand | None = None,
        files: tuple[str, ...] = (),
    ) -> None:
        """Read one command from the file at `path`, or from the text its map entry holds."""
        inline = mapped is not None and mapped.source is None
        if inline:
            text = mapped.content.replace("\r\n", "\n")
            front = split_front_matter(text)
        else:
            read = self._markdown_file(path)
            if not read:
                return
            text, front = read
        if self.sources.commands_need_front_matter and front.data is None:
            self.tree.report(path, "no front matter, so it is not listed as a command")
            return
        name = clean(name)
        if self.kind is PluginKind.FOLDER and name in self.skill_names:
            reason = f"not listed: a skill is also named {name}, and Claude Code runs the skill"
            self.tree.report(path, reason)
            return
        if name in self.slash_names:
            self.tree.report(path, f"command name {name} is already used")
            return
        self.slash_names.add(name)
        data = {**(front.data or {}), **(mapped.settings if mapped else {})}
        declared = _text(data.get("description"))
        body = _markdown.lines(front.body, front.body_line)
        if inline:
            # The text is one value of the manifest, so every line of it is at that value's line.
            line = 0 if mapped.elsewhere else self._line_of(path, mapped.name)
            body = [replace(row, number=line) for row in body]
            self._document(ItemKind.COMMAND, name, path, declared, "", body, line)
        else:
            self._document(ItemKind.COMMAND, name, path, declared, text, body)
            self._list(path)
        description = declared or _first_line(body)
        model = data.get("model")
        allowed = data.get("allowed-tools")
        if isinstance(allowed, dict):
            self.tree.report(path, "allowed-tools is not a text or a list")
            allowed = None
        self.items.slash_commands.append(
            SlashCommand(
                name=name,
                description=description,
                summary=_markdown.summary(description),
                phrases=tuple(_markdown.phrases(description)),
                steps=() if inline else tuple(_markdown.steps(body)),
                limits=_limits(body),
                files=tuple(clean(file) for file in files),
                source=clean(path),
                updated=None if inline and mapped.elsewhere else self.dates.get(path),
                body=front.body,
                commands=() if inline else find_commands(text, self.rules),
                argument_hint=self._argument_hint(path, data.get("argument-hint")),
                allowed_tools=split_tools(allowed),
                model=str(model) if model else None,
                hooks=() if inline else self._front_hooks(path, front),
            )
        )

    def _front_hooks(self, path: str, front: FrontMatter) -> tuple[Hook, ...]:
        """The hooks of the front matter of a skill or command."""
        return front_matter_hooks(self.tree, path, self.folder, (front.data or {}).get("hooks"))

    def _line_of(self, path: str, name: str) -> int:
        """The line of the manifest where the entry of a command starts, 0 when it cannot be told.

        Several entries of one file may have the same name, as those of two plugins of a
        marketplace.
        """
        try:
            text = self.tree.text(path)
        except FileError:
            return 0
        found = list(re.finditer(rf'"{re.escape(name)}"\s*:\s*\{{', text))
        return text.count("\n", 0, found[0].start()) + 1 if len(found) == 1 else 0

    def _argument_hint(self, path: str, value: Any) -> str | None:
        """The hint as text: YAML reads the usual `[name]` as a list."""
        if isinstance(value, list) and not any(isinstance(item, dict | list) for item in value):
            return f"[{', '.join(str(item) for item in value)}]"
        if isinstance(value, dict | list):
            self.tree.report(path, "argument-hint is not a text")
            return None
        return str(value).strip() or None if value is not None else None

    def _report_shared_names(self) -> None:
        skills = {skill.name for skill in self.items.skills}
        for command in self.items.slash_commands:
            if command.name in skills:
                self.tree.report(command.source, f"a skill is also named {command.name}")

    def _item(
        self, path: str, scope: str, fallback: str, taken: set[str], claude_skips: bool = False
    ) -> tuple[str, FrontMatter, str, str] | None:
        """Read the file of a skill or agent and its name and description.

        With `claude_skips`, a file Claude Code would not load as a project agent is not an item.
        """
        read = self._markdown_file(path)
        if not read:
            return None
        text, front = read
        data = front.data or {}
        name = _text(data.get("name"))
        if claude_skips and (reason := _skip_reason(name, _text(data.get("description")))):
            self.tree.report(path, f"{reason}, so it is not listed as an agent")
            return None
        if front.data is None:
            self.tree.report(path, "no front matter")
        if self.namespace:
            name = name.removeprefix(f"{self.namespace}:")
        name = name or fallback
        name = clean(scope + name)
        description = _text(data.get("description"))
        if not description and front.data is not None:
            self.tree.report(path, "missing description")
        if name in taken:
            self.tree.report(path, f"name {name} is already used")
            return None
        taken.add(name)
        return text, front, name, description

    def _markdown_file(self, path: str) -> tuple[str, FrontMatter] | None:
        try:
            text = self.tree.text(path)
        except FileError as error:
            self.tree.report(path, str(error))
            return None
        front = split_front_matter(text)
        if front.error:
            self.tree.report(path, f"front matter read line by line: {front.error}")
        return text, front

    def _document(
        self,
        kind: ItemKind,
        name: str,
        path: str,
        description: str,
        text: str,
        body: list[_markdown.Line],
        line: int | None = None,
    ) -> None:
        line = (
            line
            if line is not None
            else next(
                (n for n, row in enumerate(text.split("\n"), 1) if row.startswith("description:")),
                1,
            )
        )
        ref = ItemRef(self.plugin, kind, name)
        document = Document(ref, self.namespace, clean(path), description, line, body)
        self.items.documents.append(document)

    def _evals(self) -> None:
        if self.layout.evals_folder:
            folder = self._path(self.layout.evals_folder)
            count = len(_case_folders(self.tree.files_below(folder)))
            self.tree.report(
                folder, f"another evals folder is not supported yet: {count} cases not read"
            )
            return
        yaml_only, grouped = 0, 0
        for name, is_folder in self.tree.children(self._path("evals")):
            base = self._path("evals", name)
            path = f"{base}/prompt.md"
            if not is_folder or self.tree.excluded(path):
                continue
            if self.tree.exists(path):
                self._eval(name, base, path)
            elif self.tree.exists(f"{base}/case.yaml"):
                yaml_only += 1
            elif name != "results":
                grouped += len(_case_folders(self.tree.files_below(base)))
        evals = self._path("evals")
        if yaml_only:
            reason = f"evals with only case.yaml are not supported yet: {yaml_only} not read"
            self.tree.report(evals, reason)
        if grouped:
            reason = f"evals grouped in subfolders are not supported yet: {grouped} not read"
            self.tree.report(evals, reason)

    def _eval(self, name: str, base: str, path: str) -> None:
        read = self._markdown_file(path)
        if not read:
            return
        front = read[1]
        data = front.data or {}
        if front.data is None:
            self.tree.report(path, "no front matter")
        tags = data.get("tags")
        tags = tuple(str(tag) for tag in tags) if isinstance(tags, list) else ()
        self.items.evals.append(
            Eval(
                name=clean(name),
                description=_text(data.get("description")) or None,
                tags=tags,
                prompt=front.body,
                graders=self._graders(f"{base}/graders"),
                path=clean(path),
                owner=None,
                updated=self.dates.get(base),
            )
        )

    def _graders(self, folder: str) -> tuple[Grader, ...]:
        graders = []
        for file, is_folder in self.tree.children(folder):
            read = None if is_folder else self._markdown_file(f"{folder}/{file}")
            if not read:
                continue
            front = read[1]
            data = dict(front.data or {})
            if front.data is None:
                self.tree.report(f"{folder}/{file}", "no front matter")
            kind = data.pop("type", None)
            stem = file.rsplit(".", 1)[0]
            graders.append(Grader(clean(stem), str(kind) if kind else None, data, front.body))
        return tuple(graders)

    def _attach_evals(self) -> None:
        """Give each eval its owner and each item the names of its evals."""
        found = (
            (ItemKind.SKILL, self.items.skills),
            (ItemKind.AGENT, self.items.agents),
            (ItemKind.COMMAND, self.items.slash_commands),
        )
        names = {kind: {item.name for item in items} for kind, items in found}
        self.items.evals = [
            replace(case, owner=self._owner(case, names)) for case in self.items.evals
        ]
        for kind, items in found:
            for item in items:
                ref = ItemRef(self.plugin, kind, item.name)
                item.evals = tuple(case.name for case in self.items.evals if case.owner == ref)

    def _owner(self, case: Eval, names: dict[ItemKind, set[str]]) -> ItemRef | None:
        """Resolve from the tags first, then the longest name that prefixes the eval's name.

        A skill wins over an agent of the same name, and both over a command.
        """
        named = [(tag, kind) for kind, known in names.items() for tag in case.tags if tag in known]
        if not named:
            prefixes = [
                (name, kind)
                for kind, known in names.items()
                for name in known
                if case.name == name or case.name.startswith(f"{name}-")
            ]
            order = list(names)
            named = sorted(prefixes, key=lambda item: (-len(item[0]), order.index(item[1])))
        if not named:
            return None
        name, kind = named[0]
        return ItemRef(self.plugin, kind, name)


def _case_folders(files: list[str]) -> set[str]:
    """Return the folders that hold an eval case, from the files below a folder."""
    cases = (file.rpartition("/") for file in files)
    return {folder for folder, _, name in cases if name in ("prompt.md", "case.yaml")}


def _limits(body: list[_markdown.Line]) -> tuple[str, ...]:
    """Read the entries of the section of what an item never does."""
    return tuple(_markdown.items(_markdown.limits_section(body)))


def _first_line(body: list[_markdown.Line]) -> str:
    """What stands for the description of a command that declares none."""
    found = (row.text.strip().lstrip("#").strip() for row in body if not row.fenced)
    return next((text for text in found if text), "")


def _skip_reason(name: str, description: str) -> str | None:
    """Why Claude Code skips a project agent with this front matter, or None."""
    if not name:
        return "no name in its front matter"
    if name.startswith("-"):
        return "its name starts with -"
    if ":" in name:
        return "its name has a :"
    if len(name) > MAX_AGENT_NAME:
        return f"its name is longer than {MAX_AGENT_NAME} characters"
    if not description:
        return "no description in its front matter"
    return None


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
