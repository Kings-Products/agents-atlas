"""Reads the automations of a repository: one YAML file each, in the folder the config names.

Every file is untrusted. What cannot be used is reported with its file and left out, and the rest
is read. Scalars are kept as the file writes them. Only the keys of the format are followed, each
up to a limit, and the text kept of one file has a limit of its own, which an alias counts against
each time it is used.
"""

import posixpath
import unicodedata
from collections.abc import Sequence
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Any

from ._config import ConfigError, configured_path
from ._files import FileError, Tree
from ._unicode import clean
from ._yaml import ParseError, load_yaml, repeated_keys
from .model import (
    Automation,
    AutomationCard,
    AutomationOption,
    AutomationStep,
    Handover,
    ItemRef,
    Plugin,
    Skill,
)

_SUFFIXES = (".yml", ".yaml")
_SCRIPT_SUFFIXES = (".py", ".sh", ".js", ".mjs", ".ts", ".rb", ".swift", ".ps1")
MAX_FILE_BYTES = 200_000
MAX_AUTOMATIONS = 50
MAX_CARDS = 40
MAX_STEPS = 40
MAX_ENTRIES = 20
"""Triggers, needs or passed values of one place."""
MAX_TEXT = 1000
MAX_NAME = 120
"""Characters of a name, id or group, which other places repeat."""
MAX_KEPT = MAX_FILE_BYTES
"""Characters of the texts kept of one file, names apart."""
MAX_REPORTS = 50
"""Problems listed for one file."""

# Scalars are read as text, so these are how a file says nothing, yes or no.
_NOTHING = ("", "~", "null", "Null", "NULL")
_TRUE = ("true", "True", "TRUE")
_FALSE = ("false", "False", "FALSE")

_TOP_KEYS = ("name", "description", "trigger", "group", "cards")
_CARD_KEYS = (
    "name",
    "description",
    "note",
    "needs",
    "passes",
    "optional",
    "when",
    "automation",
    "waits",
    "steps",
)
_STEP_KEYS = ("name", "uses", "note", "waits", "automation")
_OPTION_KEYS = ("reason", "setting", "default", "guide")


def read_automations(
    tree: Tree, config: Path | None, path: str, plugins: Sequence[Plugin]
) -> list[Automation]:
    """Read the automations folder, in the order of the file names.

    Args:
        tree: The repository; the problems of the files go to its list.
        config: Config file chosen by the user; None for the one of the repository.
        path: `automations.path` of the config.
        plugins: Those of the repository, whose items and scripts `uses` names.

    Raises:
        ConfigError: The folder is missing, a link or outside the repository of its config.
    """
    folder, inside = _folder(tree, config, path)
    found: dict[str, Automation] = {}
    index = _Index.of(tree, plugins)
    names = [
        name
        for name, is_folder in folder.children(inside)
        if not is_folder and name.lower().endswith(_SUFFIXES)
    ]
    for name in names:
        source = str(PurePosixPath(inside) / name) if inside else name
        ident = _nfc(clean(name.rpartition(".")[0]))
        if ident in found:
            folder.report(source, f"duplicate id {ident!r}: the file is not read")
        elif len(found) == MAX_AUTOMATIONS:
            folder.report(source, f"more than {MAX_AUTOMATIONS} automations: the file is not read")
        else:
            automation = _File(folder, source, index).read(ident)
            if automation:
                found[ident] = automation
    for automation in found.values():
        _check_references(folder, automation, found)
    if folder is not tree:
        tree.problems.extend(folder.problems)
    return list(found.values())


def listed_groups(
    tree: Tree, config: str, groups: Sequence[str], automations: Sequence[Automation]
) -> tuple[str, ...]:
    """`automations.groups` spelt as the files spell groups, reporting those no file uses."""
    used = {automation.group for automation in automations}
    found = tuple(_nfc(group) for group in groups)
    for group in found:
        if group not in used:
            tree.report(config, f"automations.groups: no automation is in the group {group!r}")
    return found


def _nfc(text: str) -> str:
    """One spelling of a name, however the disk or the editor composed its accents."""
    return unicodedata.normalize("NFC", text)


def _check_references(tree: Tree, automation: Automation, found: dict[str, Automation]) -> None:
    """Report the `automation` of a card or step that no file answers, once for each name."""
    missing: dict[str, str] = {}
    for card in automation.cards:
        places = [(f"card {card.id!r}", card.automation)]
        places += [
            (f"card {card.id!r}, step {step.name!r}", step.automation) for step in card.steps
        ]
        for where, ident in places:
            if ident is not None and ident not in found:
                missing.setdefault(ident, where)
    for ident, where in list(missing.items())[:MAX_REPORTS]:
        tree.report(automation.source, f"{where}: no automation is called {ident!r}")


def _folder(tree: Tree, config: Path | None, path: str) -> tuple[Tree, str]:
    """The tree to read the folder from, and the folder inside it."""
    key = "automations.path"
    remedy = "pass a --config of your own to read it from elsewhere"
    folder = configured_path(tree.root, config, path, key, remedy)
    if config:
        if not folder.is_dir():
            raise ConfigError(f"{config}: {key}: {folder} is not a folder")
        folder = folder.resolve()
        if not folder.is_relative_to(tree.root):
            return Tree(folder, []), ""
        relative = folder.relative_to(tree.root).as_posix()
        return tree, "" if relative == "." else relative
    inside = PurePosixPath(path).as_posix()
    probe = Tree(tree.root, [])
    if not probe.folder(inside):
        reason = probe.problems[0].reason if probe.problems else "not a folder"
        raise ConfigError(f"{key}: {path!r}: {reason}")
    return tree, "" if inside == "." else inside


class _Index:
    """What `uses` can name."""

    def __init__(
        self,
        tree: Tree,
        plugins: Sequence[Plugin],
        items: dict[str, dict[ItemRef, None]],
        scripts: dict[str, str],
    ) -> None:
        self.tree = tree
        self.plugins = plugins
        self.items = items
        self.scripts = scripts

    @classmethod
    def of(cls, tree: Tree, plugins: Sequence[Plugin]) -> "_Index":
        items: dict[str, dict[ItemRef, None]] = {}
        scripts: dict[str, str] = {}
        for plugin in plugins:
            for kind, entries in plugin.by_kind():
                for data in entries:
                    ref = ItemRef(plugin.name, kind, data.name)
                    keys = [
                        data.name,
                        f"{plugin.name}/{data.name}",
                        f"{plugin.name}/{kind}s/{data.name}",
                    ]
                    if plugin.namespace:
                        keys.append(f"{plugin.namespace}:{data.name}")
                    for key in keys:
                        items.setdefault(key, {})[ref] = None
                    if isinstance(data, Skill):
                        for command in data.commands:
                            scripts.setdefault(command.command, command.url)
        return cls(tree, plugins, items, scripts)

    def files(self, uses: str) -> list[tuple[str, str]]:
        """The script files of the plugins that `uses` ends the path of, with their plugin."""
        if not uses.endswith(_SCRIPT_SUFFIXES):
            return []
        wanted = f"/{uses.removeprefix('./')}"
        named = self._script_files.get(wanted.rpartition("/")[2], ())
        return [found for found in named if f"/{found[1]}".endswith(wanted)]

    @cached_property
    def _script_files(self) -> dict[str, list[tuple[str, str]]]:
        """Every script of the plugins, by file name.

        Each comes with its plugin and its path from the root of that plugin's repository.

        A plugin of this repository is walked, so that the scripts its skills share count too; of
        another one only the files of its skills are known. A file that two plugins hold is one.
        """
        # What the walk meets in folders that no plugin file is read from is not a problem.
        walk = Tree(self.tree.root, [], exclude=self.tree.exclude)
        found: dict[tuple[str, str], str] = {}
        for plugin in self.plugins:
            if plugin.read and not plugin.external and plugin.folder is not None:
                folder = plugin.folder
                paths = [posixpath.join(folder, f) for f in walk.files_below(folder)]
            else:
                paths = [
                    posixpath.join(posixpath.dirname(skill.source), file)
                    for skill in plugin.skills
                    for file in skill.files
                ]
            where = plugin.repository or (plugin.name if plugin.external else "")
            for path in paths:
                if path.endswith(_SCRIPT_SUFFIXES):
                    found.setdefault((where, path), plugin.name)
        named: dict[str, list[tuple[str, str]]] = {}
        for (_, path), plugin_name in found.items():
            named.setdefault(posixpath.basename(path), []).append((plugin_name, path))
        return named


class _File:
    """Reads one file; every report names it."""

    def __init__(self, tree: Tree, source: str, index: _Index) -> None:
        self.tree = tree
        self.source = source
        self.index = index
        self.kept = 0
        self.reports = 0

    def report(self, reason: str) -> None:
        self.reports += 1
        if self.reports <= MAX_REPORTS:
            self.tree.report(self.source, reason)
        elif self.reports == MAX_REPORTS + 1:
            self.tree.report(self.source, "further problems of this file are not listed")

    def read(self, ident: str) -> Automation | None:
        data = self._load()
        if data is None:
            return None
        self._known(data, _TOP_KEYS, "the file")
        name = self._name(data.get("name"), "name")
        description = self._text(data.get("description"), "description")
        trigger = () if _absent(data.get("trigger")) else self._texts(data["trigger"], "trigger")
        group = self._name(data.get("group"), "group")
        group = _nfc(group) if group else None
        entries = data.get("cards")
        if not isinstance(entries, dict) or not entries:
            self.report("no cards: `cards` must be a mapping of id to card; not listed")
            return None
        cards = self._cards(entries)
        if not cards:
            self.report("no cards that can be used; not listed")
            return None
        if not name:
            self.report("no `name`; the file name is used")
        return Automation(
            id=ident,
            name=name or ident,
            description=description,
            trigger=trigger,
            cards=cards,
            source=self.source,
            group=group,
        )

    def _load(self) -> dict[Any, Any] | None:
        try:
            text = self.tree.data(self.source, MAX_FILE_BYTES).decode("utf-8-sig")
            data = load_yaml(text, scalars_as_text=True)
            repeated = repeated_keys(text)
        except FileError as error:
            self.report(str(error))
            return None
        except UnicodeDecodeError:
            self.report("not UTF-8 text")
            return None
        except ParseError as error:
            self.report(str(error))
            return None
        if not isinstance(data, dict):
            self.report("not a YAML mapping; not listed")
            return None
        for key in repeated[:MAX_ENTRIES]:
            self.report(f"duplicate key or id {key!r}: only the last one is read")
        return data

    def _cards(self, entries: dict[Any, Any]) -> tuple[AutomationCard, ...]:
        if len(entries) > MAX_CARDS:
            self.report(f"only the first {MAX_CARDS} cards are read, of {len(entries)}")
        raw: dict[str, dict[Any, Any]] = {}
        for key, value in list(entries.items())[:MAX_CARDS]:
            ident = self._name(key, "a card id")
            if not ident:
                self.report("a card has no id; left out")
            elif ident in raw:
                self.report(f"duplicate id {ident!r}: only the first card is read")
            elif not _absent(value) and not isinstance(value, dict):
                self.report(f"card {ident!r} is not a mapping; left out")
            else:
                raw[ident] = value if isinstance(value, dict) else {}
        needs = self._needs(raw)
        dependents: dict[str, list[str]] = {ident: [] for ident in raw}
        for ident, found in needs.items():
            for other in found:
                dependents[other].append(ident)
        return tuple(
            self._card(ident, data, needs[ident], dependents[ident], raw)
            for ident, data in raw.items()
        )

    def _needs(self, raw: dict[str, dict[Any, Any]]) -> dict[str, tuple[str, ...]]:
        """The `needs` of every card, without unknown cards nor the entries that close a cycle."""
        needs: dict[str, list[str]] = {}
        for ident, data in raw.items():
            needs[ident] = []
            value = None if _absent(data.get("needs")) else data["needs"]
            for other in self._texts(value, f"card {ident!r}: needs", name=True):
                if other not in raw:
                    self.report(f"card {ident!r}: needs {other!r}, which is not a card")
                elif other not in needs[ident]:
                    needs[ident].append(other)
        done: set[str] = set()
        for root in needs:
            if root in done:
                continue
            path = [root]
            stack = [iter(list(needs[root]))]
            while stack:
                other = next(stack[-1], None)
                if other is None:
                    stack.pop()
                    done.add(path.pop())
                elif other in path:
                    cycle = " -> ".join([*path[path.index(other) :], other])
                    self.report(f"`needs` makes a cycle ({cycle}); {path[-1]!r} -> {other!r} cut")
                    needs[path[-1]].remove(other)
                elif other not in done:
                    path.append(other)
                    stack.append(iter(list(needs[other])))
        return {ident: tuple(found) for ident, found in needs.items()}

    def _card(
        self,
        ident: str,
        data: dict[Any, Any],
        needs: tuple[str, ...],
        dependents: list[str],
        cards: dict[str, dict[Any, Any]],
    ) -> AutomationCard:
        where = f"card {ident!r}"
        self._known(data, _CARD_KEYS, where)
        return AutomationCard(
            id=ident,
            name=self._name(data.get("name"), f"{where}: name") or ident,
            description=self._text(data.get("description"), f"{where}: description"),
            note=self._text(data.get("note"), f"{where}: note"),
            needs=needs,
            passes=self._passes(data.get("passes"), where, dependents, cards),
            optional=self._option(data.get("optional"), where),
            when=self._text(data.get("when"), f"{where}: when"),
            automation=self._reference(data.get("automation"), where),
            waits=self._waits(data.get("waits"), where),
            steps=self._steps(data.get("steps"), where),
        )

    def _passes(
        self, value: Any, where: str, dependents: list[str], cards: dict[str, dict[Any, Any]]
    ) -> tuple[Handover, ...]:
        if _absent(value):
            return ()
        if not isinstance(value, dict):
            values = self._texts(value, f"{where}: passes")
            if values and not dependents:
                self.report(f"{where}: passes something, but no card needs it")
            # Each card that needs this one shows them again.
            if not self._keep(sum(map(len, values)) * max(0, len(dependents) - 1), where):
                return ()
            return tuple(Handover(other, values) for other in dependents if values)
        found = []
        for key, passed in list(value.items())[:MAX_CARDS]:
            other = self._name(key, f"{where}: passes")
            if other not in cards:
                self.report(f"{where}: passes to {other!r}, which is not a card")
            elif other not in dependents:
                self.report(f"{where}: passes to {other!r}, which does not need it")
            else:
                values = self._texts(passed, f"{where}: passes")
                if values:
                    found.append(Handover(other, values))
        return tuple(found)

    def _option(self, value: Any, where: str) -> AutomationOption | None:
        if _absent(value) or _says(value, _FALSE):
            return None
        if _says(value, _TRUE):
            return AutomationOption()
        if not isinstance(value, dict):
            return AutomationOption(self._text(value, f"{where}: optional"))
        self._known(value, _OPTION_KEYS, f"{where}: optional")
        return AutomationOption(
            *(
                # A default is a value, so `null` there is shown as any other.
                self._text(value.get(key), f"{where}: optional.{key}", written=key == "default")
                for key in _OPTION_KEYS
            )
        )

    def _steps(self, value: Any, where: str) -> tuple[AutomationStep, ...]:
        if _absent(value):
            return ()
        if not isinstance(value, list):
            self.report(f"{where}: steps must be a list")
            return ()
        if len(value) > MAX_STEPS:
            self.report(f"{where}: only the first {MAX_STEPS} steps are read, of {len(value)}")
        found = []
        for number, entry in enumerate(value[:MAX_STEPS], 1):
            if self.kept > MAX_KEPT:
                break
            step = self._step(entry, f"{where}, step {number}")
            if step:
                found.append(step)
        return tuple(found)

    def _step(self, entry: Any, where: str) -> AutomationStep | None:
        if not isinstance(entry, dict):
            name = self._text(entry, where)
            if not name:
                self.report(f"{where}: empty; left out")
            return AutomationStep(name) if name else None
        self._known(entry, _STEP_KEYS, where)
        name = self._text(entry.get("name"), f"{where}: name")
        if not name:
            self.report(f"{where}: no name; left out")
            return None
        uses = self._text(entry.get("uses"), f"{where}: uses")
        item, url, script = self._used(uses, where) if uses else (None, None, None)
        return AutomationStep(
            name=name,
            uses=uses,
            note=self._text(entry.get("note"), f"{where}: note"),
            waits=self._waits(entry.get("waits"), where),
            item=item,
            url=url,
            file=script[1] if script else None,
            file_plugin=script[0] if script else None,
            automation=self._reference(entry.get("automation"), where),
        )

    def _used(
        self, uses: str, where: str
    ) -> tuple[ItemRef | None, str | None, tuple[str, str] | None]:
        """The item, script address or script file that `uses` names, when it names exactly one."""
        items = list(self.index.items.get(uses.removeprefix("/"), ()))
        url = self.index.scripts.get(uses)
        files = [] if items or url else self.index.files(uses)
        number = len(items) + (url is not None) + len(files)
        if number == 1:
            return (items[0] if items else None, url, files[0] if files else None)
        if not number:
            self.report(f"{where}: uses {uses!r}, which is no skill, agent, command or script")
        else:
            reason = f"{where}: uses {uses!r}, which names {number} items"
            hint = "more of its path" if files else "plugin/skills|agents|commands/name"
            self.report(f"{reason}; write it as {hint}")
        return None, None, None

    def _waits(self, value: Any, where: str) -> str | None:
        if _absent(value) or _says(value, _FALSE):
            return None
        return "" if _says(value, _TRUE) else self._text(value, f"{where}: waits")

    def _reference(self, value: Any, where: str) -> str | None:
        """The id of another automation."""
        if _absent(value):
            return None
        found = self._name(value, f"{where}: automation")
        return _nfc(found) if found else None

    def _known(self, data: dict[Any, Any], keys: tuple[str, ...], where: str) -> None:
        unknown = [str(key)[:80] for key in data if key not in keys]
        if unknown:
            listed = ", ".join(sorted(unknown)[:MAX_ENTRIES])
            self.report(f"{where}: unknown keys: {listed}")

    def _texts(self, value: Any, where: str, name: bool = False) -> tuple[str, ...]:
        """A text or a list of texts."""
        if value is None:
            return ()
        entries = value if isinstance(value, list) else [value]
        if len(entries) > MAX_ENTRIES:
            self.report(f"{where}: only the first {MAX_ENTRIES} are read, of {len(entries)}")
        read = self._name if name else self._text
        return tuple(filter(None, (read(entry, where) for entry in entries[:MAX_ENTRIES])))

    def _name(self, value: Any, where: str) -> str | None:
        return self._scalar(value, where, MAX_NAME)

    def _text(self, value: Any, where: str, written: bool = False) -> str | None:
        """A text that counts against what one file may keep."""
        text = self._scalar(value, where, MAX_TEXT, written)
        return text if text and self._keep(len(text), where) else None

    def _keep(self, characters: int, where: str) -> bool:
        over = self.kept > MAX_KEPT
        self.kept += characters
        if self.kept <= MAX_KEPT:
            return True
        if not over:
            self.report(
                f"{where}: the file holds more than {MAX_KEPT} characters of text, "
                "counting each use of an alias; the rest is left out"
            )
        return False

    def _scalar(self, value: Any, where: str, limit: int, written: bool = False) -> str | None:
        """A scalar as the file writes it; None when there is none.

        With `written`, `null` and `~` are words like the others.
        """
        if value is None or (not written and _absent(value)):
            return None
        # A tag such as `!!binary` still builds something else than text.
        if not isinstance(value, str):
            self.report(f"{where} is not a text; left out")
            return None
        text = value.strip()
        if len(text) > limit:
            self.report(f"{where} is cut at {limit} characters")
            text = f"{text[:limit]}…"
        return clean(text) or None


def _absent(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() in _NOTHING)


def _says(value: Any, words: tuple[str, ...]) -> bool:
    return isinstance(value, str) and value.strip() in words
