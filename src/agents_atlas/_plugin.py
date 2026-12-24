"""Reads the skills, agents and evals of one plugin, or the skills of a skill folder."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from . import _markdown
from ._commands import find_commands
from ._config import CommandRule
from ._discovery import Found
from ._files import FileError, Tree
from ._tools import group_tools
from ._unicode import clean
from ._yaml import FrontMatter, split_front_matter
from .model import Agent, Eval, Grader, ItemKind, ItemRef, PluginKind, Skill

_COMPONENT_FOLDERS = ("agents", "commands", "evals", "hooks", "skills")

FolderId = tuple[int, int]
"""The device and inode of a folder, the same however its path is written."""


@dataclass
class Document:
    """The text of a skill or agent, kept to find the relations."""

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
    evals: list[Eval] = field(default_factory=list)
    documents: list[Document] = field(default_factory=list)


def read_items(
    tree: Tree,
    found: Found,
    dates: dict[str, str],
    rules: Sequence[CommandRule],
    listed: set[FolderId],
) -> Items:
    """Read a plugin or skill folder; a file that cannot be used is reported and left out.

    Args:
        tree: The repository that holds the plugin.
        found: The plugin.
        dates: Path to date of last change, from the history of the tree.
        rules: The command rules of the config.
        listed: The folders of the skills read so far, updated with those read now. A skill
            folder leaves them out, so the plugins are to be read first.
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
        self.dates = dates
        self.rules = rules
        self.items = Items()
        self.skill_names: set[str] = set()
        self.agent_names: set[str] = set()

    def read(self) -> Items:
        if self.kind is PluginKind.FOLDER:
            self._loose_skills()
        else:
            self._skills()
            self._agents()
            self._evals()
            self._report_commands()
        self.items.skills.sort(key=lambda skill: skill.name)
        self.items.agents.sort(key=lambda agent: agent.name)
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

    def _loose_skills(self) -> None:
        """Read the skills of a skill folder that no plugin or earlier folder has."""
        folders = self._skill_folders(self.folder)
        new = [folder for folder in folders if self._identity(folder) not in self.listed]
        where = self.folder or "."
        if repeated := len(folders) - len(new):
            reason = f"skills already listed by a plugin or another folder: {repeated} not repeated"
            self.tree.report(where, reason)
        for folder in new:
            self._skill(folder)
        if not self.items.skills:
            self.tree.report(where, "no skill to list, so the folder is left out")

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
        fallback = self.namespace if at_root and self.namespace else base.rsplit("/", 1)[-1]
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
            )
        )
        if identity := self._identity(base):
            self.listed.add(identity)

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
        read = self._item(path, scope, fallback, self.agent_names)
        if not read:
            return
        text, front, name, description = read
        data = front.data or {}
        body = _markdown.lines(front.body, front.body_line)
        self._document(ItemKind.AGENT, name, path, description, text, body)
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

    def _report_commands(self) -> None:
        declared = self.layout.command_paths
        files: set[str] = set()
        for listed in ("commands",) if declared is None else declared:
            path = self._path(listed)
            if path and self.tree.exists(path) and path.endswith(".md"):
                files.add(path)
            elif not path or self.tree.folder(path):
                below = self.tree.files_below(path)
                files.update(f"{path}/{file}" for file in below if file.endswith(".md"))
            elif declared is not None:
                self.tree.report(path, "listed commands path not found")
        count = len(files) + self.layout.inline_commands
        if count:
            self.tree.report(
                self._path("commands"), f"commands are not supported yet: {count} not read"
            )

    def _item(
        self, path: str, scope: str, fallback: str, taken: set[str]
    ) -> tuple[str, FrontMatter, str, str] | None:
        """Read the file of a skill or agent and its name and description."""
        read = self._markdown_file(path)
        if not read:
            return None
        text, front = read
        data = front.data or {}
        if front.data is None:
            self.tree.report(path, "no front matter")
        name = _text(data.get("name"))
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
    ) -> None:
        line = next(
            (n for n, row in enumerate(text.split("\n"), 1) if row.startswith("description:")), 1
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
        skills = {skill.name for skill in self.items.skills}
        agents = {agent.name for agent in self.items.agents}
        self.items.evals = [
            replace(case, owner=self._owner(case, skills, agents)) for case in self.items.evals
        ]
        for kind, items in (
            (ItemKind.SKILL, self.items.skills),
            (ItemKind.AGENT, self.items.agents),
        ):
            for item in items:
                ref = ItemRef(self.plugin, kind, item.name)
                item.evals = tuple(case.name for case in self.items.evals if case.owner == ref)

    def _owner(self, case: Eval, skills: set[str], agents: set[str]) -> ItemRef | None:
        """Resolve from the tags first, then the longest name that prefixes the eval's name.

        A skill wins over an agent of the same name.
        """
        named = [(tag, ItemKind.SKILL) for tag in case.tags if tag in skills]
        named += [(tag, ItemKind.AGENT) for tag in case.tags if tag in agents]
        if not named:
            prefixes = [
                (name, kind)
                for kind, names in ((ItemKind.AGENT, agents), (ItemKind.SKILL, skills))
                for name in names
                if case.name == name or case.name.startswith(f"{name}-")
            ]
            named = sorted(prefixes, key=lambda item: (-len(item[0]), item[1] != ItemKind.SKILL))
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


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
