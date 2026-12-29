"""Finds the marketplace and the plugin folders of a repository, and where their items are.

Folders of items outside any plugin are found too and listed after the plugins: those of the
config, where entries with one name are one group, or, for a repository with no marketplace, no
plugin file and no folder in its config, the usual `.claude/` and root folders.

The `skills` and `agents` keys of a marketplace entry and of `plugin.json` follow Claude Code:
`skills` adds folders to `skills/`, except that an entry whose source is the marketplace root and
lists `skills` loads only those; `agents` lists files and replaces `agents/`; `commands` replaces
`commands/` with files and folders, or with a map of command names to a file or an inline text.
"""

import json
import posixpath
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any

from . import _gitinfo
from ._config import (
    CONFIG_NAME,
    FOLDER_LISTS,
    Config,
    ConfigError,
    ItemFolder,
    is_repository_name,
)
from ._files import FileError, Tree
from ._unicode import clean, clean_tree
from .model import PluginKind

MARKETPLACE_FILE = ".claude-plugin/marketplace.json"
PLUGIN_FILE = ".claude-plugin/plugin.json"
_COMMAND_SETTINGS = {
    "description": "description",
    "argumentHint": "argument-hint",
    "model": "model",
    "allowedTools": "allowed-tools",
}
"""Keys of an entry of a `commands` map, with the front matter key each one takes the place of."""
_COMPONENT_KEYS = ("commands", "agents", "skills", "hooks", "outputStyles", "themes")


_USUAL_FOLDERS = {"skills": "skills", "agents": "agents", "slash_commands": "commands"}
"""The folder Claude Code keeps each list in, at the root or below `.claude`."""


class RepositoryError(Exception):
    """A folder that is neither a marketplace nor a plugin, or an option that does not fit it."""


@dataclass(frozen=True, slots=True)
class Listing:
    """The marketplace file, without its plugins."""

    name: str
    owner: str | None
    description: str | None


@dataclass(frozen=True, slots=True)
class MappedCommand:
    """A command that a `commands` map defines by name."""

    name: str
    source: str | None
    """Its Markdown file, relative to the plugin; `None` when the text is in the map."""
    content: str | None
    settings: Mapping[str, Any]
    """What the map says in place of the front matter, under the front matter's keys."""
    declared_in: str
    """The manifest or marketplace file, from the root of its repository or of the plugin."""
    elsewhere: bool = False
    """Whether that file is in another repository than the command's plugin."""


@dataclass(frozen=True, slots=True)
class Layout:
    """Where the items of a plugin are, as paths relative to its folder."""

    skill_paths: tuple[str, ...] = ()
    """Folders listed by a `skills` key."""
    default_skills: bool = True
    """Whether `skills/` is scanned."""
    lists_skills: bool = False
    """Whether there is a `skills` key, which rules out a `SKILL.md` at the root."""
    agent_files: tuple[str, ...] | None = None
    """Files listed by an `agents` key; `None` scans `agents/`."""
    command_paths: tuple[str, ...] | None = None
    """Files and folders of a `commands` key; `None` scans `commands/`."""
    mapped_commands: tuple[MappedCommand, ...] = ()
    """Commands a `commands` map defines by name."""
    evals_folder: str | None = None
    """Another evals folder than `evals/`, which is not read."""
    manifest_hooks: Any = None
    """The `hooks` of `plugin.json`, as written."""
    entry_hooks: Any = None
    """The `hooks` of the marketplace entry, as written."""


@dataclass(frozen=True, slots=True)
class Sources:
    """The folders of a group of items outside plugins, as paths from the repository root.

    A group has at most one folder of each list, `None` for a list it has no folder of.
    """

    skills: str | None = None
    agents: str | None = None
    slash_commands: str | None = None
    commands_need_front_matter: bool = False
    """Whether a file of the commands folder without front matter is taken as something else."""

    @property
    def paths(self) -> tuple[str, ...]:
        """Every folder of the group."""
        folders = (self.skills, self.agents, self.slash_commands)
        return tuple(path for path in folders if path is not None)


@dataclass(frozen=True, slots=True)
class Found:
    """A plugin or group of folders of the repository, before its items are read."""

    name: str
    """The name of the marketplace entry, which installs it, or of the group."""
    namespace: str | None
    """The name of its manifest, which prefixes its skills and agents; `None` for a folder."""
    version: str | None
    description: str | None
    tree: Tree | None
    """Where its files are read from; `None` when there is nothing to read."""
    folder: str
    """Its folder inside the tree, empty for the root; for a group, the one above its folders."""
    repository: str | None
    external: bool
    layout: Layout = field(default_factory=Layout)
    kind: PluginKind = PluginKind.PLUGIN
    sources: Sources = field(default_factory=Sources)


def discover(
    tree: Tree,
    repository: str | None,
    plugin_paths: Mapping[str, Path],
    config: Config | None = None,
) -> tuple[Listing | None, list[Found]]:
    """Find the plugins of the repository at the root of `tree`, in the marketplace's order.

    The groups of folders follow them, in the order of the config.

    Args:
        tree: The repository.
        repository: Its `owner/name`.
        plugin_paths: Local copies of the repositories of the plugins that live elsewhere, by
            plugin name.
        config: The settings, for the folders outside plugins; with one, no plugin is needed.

    Raises:
        ConfigError: A folder of the config is not a folder of the repository, its name is taken
            or its group gets two descriptions.
        RepositoryError: There is no marketplace nor plugin file nor folder of items, or
            `plugin_paths` names a plugin that is not external or a folder that does not exist.
    """
    config = config or Config()
    listed = tree.exists(MARKETPLACE_FILE)
    folders = {key: getattr(config, key) for key in FOLDER_LISTS}
    usual = not (listed or tree.exists(PLUGIN_FILE) or config.lists_folders)
    if usual:
        folders = _usual_folders(tree)
    market = _read_json(tree, MARKETPLACE_FILE) if listed else None
    if market is None:
        listing, plugins = None, _lone_plugin(tree, repository)
    else:
        listing, plugins = _marketplace(tree, market, repository, plugin_paths)
    unused = sorted(set(plugin_paths) - {found.name for found in plugins if found.external})
    if unused:
        raise RepositoryError(f"--plugin-path: no external plugin named {', '.join(unused)}")
    # A `commands/` folder nobody asked for may hold anything, such as the notes of a program.
    strict = _USUAL_FOLDERS["slash_commands"] if usual else None
    return listing, plugins + _groups(tree, folders, repository, plugins, strict)


def _usual_folders(tree: Tree) -> dict[str, list[ItemFolder]]:
    """The folders of items a repository with no plugin nor configured folder keeps.

    Raises:
        RepositoryError: There is none.
    """
    found: dict[str, list[ItemFolder]] = {key: [] for key in FOLDER_LISTS}
    for base in (".claude", ""):
        for key, folder in _USUAL_FOLDERS.items():
            path = posixpath.join(base, folder)
            if not tree.excluded(path) and tree.folder(path):
                found[key].append(ItemFolder(path, base or clean(tree.root.name)))
    _tell_apart(found, clean(tree.root.name))
    if not any(found.values()):
        usual = ", ".join(
            posixpath.join(base, folder)
            for base in (".claude", "")
            for folder in _USUAL_FOLDERS.values()
        )
        reasons = "".join(f"\n{problem.path}: {problem.reason}" for problem in tree.problems)
        raise RepositoryError(
            f"no {MARKETPLACE_FILE} nor {PLUGIN_FILE} in {tree.root}, no folder in "
            f"{CONFIG_NAME}, and none of {usual}{reasons}"
        )
    return found


def _tell_apart(found: dict[str, list[ItemFolder]], root: str) -> None:
    """Name the `.claude` group of a repository folder that is itself called `.claude`.

    Its root folders make a group of that name too, and there is no config to rename either.
    """
    if root != ".claude":
        return
    if all(folder.path.startswith(".claude/") for listed in found.values() for folder in listed):
        return
    for listed in found.values():
        listed[:] = [
            replace(folder, name=".claude/.claude")
            if folder.path.startswith(".claude/")
            else folder
            for folder in listed
        ]


@dataclass(slots=True)
class _Group:
    paths: dict[str, str] = field(default_factory=dict)
    description: str | None = None


def _groups(
    tree: Tree,
    folders: Mapping[str, Sequence[ItemFolder]],
    repository: str | None,
    plugins: list[Found],
    strict: str | None,
) -> list[Found]:
    """Make one group of the folders that have one name.

    `strict` is the commands folder whose files need front matter, if any.
    """
    # Pages, items and relations are keyed by name, so a name can only be used once.
    taken = {plugin.name for plugin in plugins}
    groups: dict[str, _Group] = {}
    for key, listed in folders.items():
        named: set[str] = set()
        for folder in listed:
            if folder.path and tree.excluded(folder.path):
                continue
            _check_folder(tree.root, key, folder.path)
            name = folder.name or clean(PurePosixPath(folder.path).name or tree.root.name)
            if name in taken or name in named:
                raise ConfigError(
                    f"{key}: {folder.path or '.'!r}: the name {name!r} is already used by a plugin "
                    "or another folder; set another name"
                )
            named.add(name)
            group = groups.setdefault(name, _Group())
            group.paths[key] = folder.path
            if folder.description:
                if group.description not in (None, folder.description):
                    raise ConfigError(f"{key}: {name!r} has two descriptions; keep one")
                group.description = folder.description
    return [_group(tree, name, group, repository, strict) for name, group in groups.items()]


def _group(
    tree: Tree, name: str, group: _Group, repository: str | None, strict: str | None
) -> Found:
    commands = group.paths.get("slash_commands")
    sources = Sources(
        **group.paths, commands_need_front_matter=strict is not None and commands == strict
    )
    return Found(
        name,
        None,
        None,
        group.description,
        tree,
        posixpath.commonpath(sources.paths),
        repository,
        external=False,
        kind=PluginKind.FOLDER,
        sources=sources,
    )


def _check_folder(root: Path, key: str, path: str) -> None:
    """Refuse a folder of the config that is not a real folder of the repository."""
    probe = Tree(root, [])
    if not probe.folder(path):
        reason = probe.problems[0].reason if probe.problems else "not a folder"
        raise ConfigError(f"{key}: {path!r}: {reason}")


def _lone_plugin(tree: Tree, repository: str | None) -> list[Found]:
    if not tree.exists(PLUGIN_FILE):
        return []
    manifest = _manifest(tree, "") or {}
    name = _text(manifest.get("name"))
    if not name:
        tree.report(PLUGIN_FILE, "missing name")
        name = clean(tree.root.name)
    return [_found(name, {}, manifest, tree, "", repository, external=False)]


def _marketplace(
    tree: Tree,
    market: dict[str, Any],
    repository: str | None,
    plugin_paths: Mapping[str, Path],
) -> tuple[Listing, list[Found]]:
    name = _text(market.get("name"))
    if not name:
        tree.report(MARKETPLACE_FILE, "missing name")
        name = clean(tree.root.name)
    owner = market.get("owner")
    metadata = market.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    listing = Listing(
        name,
        _text(owner.get("name") if isinstance(owner, dict) else owner),
        _text(metadata.get("description")) or _text(market.get("description")),
    )
    entries = market.get("plugins")
    if not isinstance(entries, list):
        tree.report(MARKETPLACE_FILE, "plugins is not a list")
        entries = []
    plugins: dict[str, Found] = {}
    plugin_root = _text(metadata.get("pluginRoot")) or ""
    for index, entry in enumerate(entries):
        entry_name = _text(entry.get("name")) if isinstance(entry, dict) else None
        if not entry_name:
            tree.report(MARKETPLACE_FILE, f"plugins[{index}] has no name")
        elif entry_name in plugins:
            tree.report(MARKETPLACE_FILE, f"plugin {entry_name} is listed twice")
        else:
            found = _entry(tree, entry_name, entry, plugin_root, repository, plugin_paths)
            if found:
                plugins[entry_name] = found
    return listing, list(plugins.values())


def _entry(
    tree: Tree,
    name: str,
    entry: dict[str, Any],
    plugin_root: str,
    repository: str | None,
    plugin_paths: Mapping[str, Path],
) -> Found | None:
    source = entry.get("source")
    if isinstance(source, str):
        return _local_entry(tree, name, entry, source, plugin_root, repository)
    origin = _origin(source)
    if name not in plugin_paths:
        return _found(name, entry, {}, None, "", origin, external=True)
    path = plugin_paths[name].resolve()
    if not path.is_dir():
        raise RepositoryError(f"--plugin-path: {plugin_paths[name]} is not a folder")
    copy = Tree(path, tree.problems, plugin=name)
    origin = origin or _gitinfo.repository_name(path)
    folder = _subfolder(source)
    if folder and not copy.folder(folder):
        copy.report(folder, "the path of the source is not a folder of the copy")
        return _found(name, entry, {}, None, folder, origin, external=True)
    manifest = _manifest(copy, folder)
    return _found(name, entry, manifest, copy, folder, origin, external=True)


def _local_entry(
    tree: Tree,
    name: str,
    entry: dict[str, Any],
    source: str,
    plugin_root: str,
    repository: str | None,
) -> Found | None:
    # `pluginRoot` only applies to a bare folder name.
    bare = "/" not in source and source != "."
    folder = PurePosixPath(plugin_root if bare else "", source).as_posix()
    folder = "" if folder == "." else folder
    if folder and tree.excluded(folder):
        return None
    if folder and not tree.folder(folder):
        tree.report(MARKETPLACE_FILE, f"plugin {name}: {source!r} is not a folder to read")
        return _found(name, entry, {}, None, folder, repository, external=False)
    manifest = _manifest(tree, folder)
    return _found(name, entry, manifest, tree, folder, repository, external=False)


def _found(
    name: str,
    entry: dict[str, Any],
    manifest: dict[str, Any] | None,
    tree: Tree | None,
    folder: str,
    repository: str | None,
    external: bool,
) -> Found:
    """Merge a marketplace entry and a plugin manifest, `None` when there is no manifest file."""
    has_manifest = manifest is not None
    manifest = manifest or {}
    layout = Layout()
    if tree:
        strict = entry.get("strict") is not False
        if has_manifest and not strict and any(key in entry for key in _COMPONENT_KEYS):
            tree.report(
                MARKETPLACE_FILE,
                f"plugin {name}: plugin.json and a strict: false entry both declare components, "
                "so Claude Code does not load it",
            )
            tree = None
        else:
            layout = _layout(tree, name, entry, manifest, folder, external)
    return Found(
        name,
        _text(manifest.get("name")) or name,
        _text(manifest.get("version")) or _text(entry.get("version")),
        _text(entry.get("description")) or _text(manifest.get("description")),
        tree,
        folder,
        repository,
        external,
        layout,
    )


def _layout(
    tree: Tree,
    name: str,
    entry: dict[str, Any],
    manifest: dict[str, Any],
    folder: str,
    external: bool,
) -> Layout:
    """Combine the component keys of the entry and of the manifest."""
    sources = (manifest, entry)
    skills = [_paths(tree, name, "skills", data["skills"]) for data in sources if "skills" in data]
    agents = [_paths(tree, name, "agents", data["agents"]) for data in sources if "agents" in data]
    commands = [data["commands"] for data in sources if "commands" in data]
    # The manifest is a file of the plugin's folder; the marketplace entry, of the repository.
    listed_in = (
        (manifest, f"{folder}/{PLUGIN_FILE}" if folder else PLUGIN_FILE),
        (entry, MARKETPLACE_FILE),
    )
    mapped = [
        command
        for data, where in listed_in
        if isinstance(data.get("commands"), dict)
        for command in _mapped_commands(tree, name, data["commands"], where)
    ]
    if external:
        # The marketplace file is of this repository, not of the plugin's: it cannot be read there.
        mapped = [
            replace(command, elsewhere=command.declared_in == MARKETPLACE_FILE)
            for command in mapped
        ]
    command_paths = [
        _paths(tree, name, "commands", value) for value in commands if not isinstance(value, dict)
    ]
    experimental = manifest.get("experimental")
    evals = experimental.get("evals") if isinstance(experimental, dict) else None
    evals = evals[0] if isinstance(evals, list) and evals else evals
    evals = str(PurePosixPath(evals)) if isinstance(evals, str) and evals else None
    return Layout(
        skill_paths=tuple(dict.fromkeys(path for paths in skills for path in paths)),
        default_skills=not (not folder and not external and "skills" in entry),
        lists_skills=bool(skills),
        agent_files=tuple(dict.fromkeys(p for paths in agents for p in paths)) if agents else None,
        command_paths=(
            tuple(dict.fromkeys(p for paths in command_paths for p in paths)) if commands else None
        ),
        mapped_commands=tuple(mapped),
        evals_folder=evals if evals != "evals" else None,
        manifest_hooks=manifest.get("hooks"),
        entry_hooks=entry.get("hooks"),
    )


def _mapped_commands(
    tree: Tree, plugin: str, commands: dict[str, Any], where: str
) -> list[MappedCommand]:
    """Read a `commands` map; an entry Claude Code would refuse is reported and left out."""
    found = []
    for key, value in sorted(commands.items()):
        command = f"plugin {plugin}: command {key!r}"
        name = key.strip()
        value = value if isinstance(value, dict) else {}
        source, content = value.get("source"), value.get("content")
        if not name:
            tree.report(where, f"{command} has no name")
        elif (source is None) == (content is None) or not isinstance(source or content, str):
            tree.report(where, f"{command} must have either a source or a content text")
        else:
            settings = {
                front: value[own] for own, front in _COMMAND_SETTINGS.items() if own in value
            }
            paths = [] if source is None else _paths(tree, plugin, "commands", source)
            if source is None or paths:
                path = paths[0] if paths else None
                found.append(MappedCommand(name, path, content, settings, where))
    return found


def _paths(tree: Tree, name: str, key: str, value: Any) -> list[str]:
    """Read a path or a list of paths that stay inside the plugin; the root is ''."""
    where = MARKETPLACE_FILE if tree.exists(MARKETPLACE_FILE) else PLUGIN_FILE
    paths = []
    for item in value if isinstance(value, list) else [value]:
        path = PurePosixPath(item) if isinstance(item, str) and item else None
        if path is None or path.is_absolute() or ".." in path.parts:
            tree.report(where, f"plugin {name}: {key} path {item!r} is not inside the plugin")
        else:
            if not (item.startswith("./") or (key == "skills" and item == ".")):
                tree.report(where, f"plugin {name}: {key} path {item!r} must start with ./")
            paths.append("" if path.as_posix() == "." else path.as_posix())
    return paths


def _subfolder(source: Any) -> str:
    """Return the folder of a `git-subdir` source, empty for the root."""
    if not isinstance(source, dict) or source.get("source") != "git-subdir":
        return ""
    path = _text(source.get("path"))
    folder = PurePosixPath(path).as_posix() if path else ""
    return "" if folder == "." else folder


def _manifest(tree: Tree, folder: str) -> dict[str, Any] | None:
    """Return the manifest of a plugin folder: `None` without one, empty when it is unusable."""
    path = f"{folder}/{PLUGIN_FILE}" if folder else PLUGIN_FILE
    if not tree.exists(path):
        return None
    return _read_json(tree, path) or {}


def _read_json(tree: Tree, path: str) -> dict[str, Any] | None:
    try:
        data = clean_tree(json.loads(tree.text(path)))
    except FileError as error:
        tree.report(path, str(error))
        return None
    except (ValueError, RecursionError) as error:
        tree.report(path, f"invalid JSON: {error}")
        return None
    if not isinstance(data, dict):
        tree.report(path, "not a JSON object")
        return None
    return data


def _origin(source: Any) -> str | None:
    """Return the GitHub `owner/name` of a source that is another repository."""
    if not isinstance(source, dict):
        return None
    repo = _text(source.get("repo"))
    url = _text(source.get("url"))
    for text in (repo, url):
        if text and is_repository_name(text):
            return text.removesuffix(".git")
    return _gitinfo.parse_remote(url) if url else None


def _text(value: Any) -> str | None:
    """Return a stripped non-empty string, or None for anything else."""
    return value.strip() or None if isinstance(value, str) else None
