"""Reads the skills, agents and evals of one plugin."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from . import _markdown
from ._commands import find_commands
from ._config import CommandRule
from ._files import FileError, Tree
from ._tools import group_tools
from ._yaml import FrontMatter, split_front_matter
from .model import Agent, Eval, Grader, ItemKind, ItemRef, Skill

_INPUT = re.compile(r"\binputs?\b", re.IGNORECASE)
_OUTPUT = re.compile(r"\b(outputs?|report|returns?)\b", re.IGNORECASE)
_LIMITS = re.compile(r"\b(never|fixed rules|avoid|limits)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Document:
    """The text of a skill or agent, kept to find the relations."""

    ref: ItemRef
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
    plugin: str,
    folder: str,
    dates: dict[str, str],
    rules: Sequence[CommandRule],
) -> Items:
    """Read a plugin folder; a file that cannot be used is reported and left out.

    Args:
        tree: The repository that holds the plugin.
        plugin: The plugin's name.
        folder: The plugin's folder in the tree, empty for the root.
        dates: Path to date of last change, from the history of the tree.
        rules: The command rules of the config.
    """
    return _Reader(tree, plugin, folder, dates, rules).read()


class _Reader:
    def __init__(
        self,
        tree: Tree,
        plugin: str,
        folder: str,
        dates: dict[str, str],
        rules: Sequence[CommandRule],
    ) -> None:
        self.tree = tree
        self.plugin = plugin
        self.folder = folder
        self.dates = dates
        self.rules = rules
        self.items = Items()

    def read(self) -> Items:
        self._skills()
        self._agents()
        self._evals()
        self.items.skills.sort(key=lambda skill: skill.name)
        self.items.agents.sort(key=lambda agent: agent.name)
        self._attach_evals()
        return self.items

    def _path(self, *parts: str) -> str:
        return "/".join(part for part in (self.folder, *parts) if part)

    def _skills(self) -> None:
        taken: set[str] = set()
        for folder, is_folder in self.tree.children(self._path("skills")):
            base = self._path("skills", folder)
            path = f"{base}/SKILL.md"
            if not is_folder or self.tree.excluded(path) or not self.tree.exists(path):
                continue
            read = self._item(path, folder, taken)
            if read:
                text, front, name, description = read
                self.items.skills.append(self._skill(base, path, text, front, name, description))

    def _skill(
        self,
        base: str,
        path: str,
        text: str,
        front: FrontMatter,
        name: str,
        description: str,
    ) -> Skill:
        body = _markdown.lines(front.body, front.body_line)
        self._document(ItemKind.SKILL, name, path, description, text, body)
        return Skill(
            name=name,
            description=description,
            summary=_markdown.summary(description),
            phrases=tuple(_markdown.phrases(description)),
            steps=tuple(_markdown.steps(body)),
            limits=_limits(body),
            files=tuple(name for name in self.tree.files_below(base) if name != "SKILL.md"),
            source=path,
            updated=self.dates.get(base),
            body=front.body,
            commands=find_commands(text, self.rules),
        )

    def _agents(self) -> None:
        taken: set[str] = set()
        for file, is_folder in self.tree.children(self._path("agents")):
            if is_folder or not file.endswith(".md") or file == "README.md":
                continue
            path = self._path("agents", file)
            read = self._item(path, file.removesuffix(".md"), taken)
            if not read:
                continue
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
                    inputs=tuple(_markdown.items(_markdown.section(body, _INPUT))),
                    outputs=_markdown.section_text(_markdown.section(body, _OUTPUT)),
                    limits=_limits(body),
                    source=path,
                    updated=self.dates.get(path),
                    body=front.body,
                )
            )

    def _item(
        self, path: str, fallback: str, taken: set[str]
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
        if not name:
            if front.data is not None:
                self.tree.report(path, "missing name")
            name = fallback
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
        self.items.documents.append(Document(ref, path, description, line, body))

    def _evals(self) -> None:
        for name, is_folder in self.tree.children(self._path("evals")):
            base = self._path("evals", name)
            path = f"{base}/prompt.md"
            if not is_folder or self.tree.excluded(path) or not self.tree.exists(path):
                continue
            read = self._markdown_file(path)
            if not read:
                continue
            front = read[1]
            data = front.data or {}
            if front.data is None:
                self.tree.report(path, "no front matter")
            tags = data.get("tags")
            tags = tuple(str(tag) for tag in tags) if isinstance(tags, list) else ()
            self.items.evals.append(
                Eval(
                    name=name,
                    description=_text(data.get("description")) or None,
                    tags=tags,
                    prompt=front.body,
                    graders=self._graders(f"{base}/graders"),
                    path=path,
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
            graders.append(Grader(stem, str(kind) if kind else None, data, front.body))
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


def _limits(body: list[_markdown.Line]) -> tuple[str, ...]:
    """Read the section of what an item never does; a numbered step is not one."""
    return tuple(_markdown.items(_markdown.section(body, _LIMITS, steps_too=False)))


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
