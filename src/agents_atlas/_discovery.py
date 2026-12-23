"""Finds the marketplace and the plugin folders of a repository."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from . import _gitinfo
from ._files import FileError, Tree

MARKETPLACE_FILE = ".claude-plugin/marketplace.json"
PLUGIN_FILE = ".claude-plugin/plugin.json"
_CUSTOM_PATH_KEYS = ("skills", "agents")


class RepositoryError(Exception):
    """A folder that is neither a marketplace nor a plugin, or an option that does not fit it."""


@dataclass(frozen=True, slots=True)
class Listing:
    """The marketplace file, without its plugins."""

    name: str
    owner: str | None
    description: str | None


@dataclass(frozen=True, slots=True)
class Found:
    """A plugin of the repository, before its items are read."""

    name: str
    version: str | None
    description: str | None
    tree: Tree | None
    """Where its files are read from; `None` when there is no local copy."""
    folder: str
    """Its folder inside the tree, empty for the root."""
    repository: str | None
    external: bool


def discover(
    tree: Tree, repository: str | None, plugin_paths: Mapping[str, Path]
) -> tuple[Listing | None, list[Found]]:
    """Find the plugins of the repository at the root of `tree`.

    Args:
        tree: The repository.
        repository: Its `owner/name`.
        plugin_paths: Local copies of the plugins that live in other repositories, by name.

    Raises:
        RepositoryError: There is no marketplace nor plugin file, or `plugin_paths` names a
            plugin that is not external or a folder that does not exist.
    """
    listed = tree.exists(MARKETPLACE_FILE)
    if not listed and not tree.exists(PLUGIN_FILE):
        raise RepositoryError(f"no {MARKETPLACE_FILE} nor {PLUGIN_FILE} in {tree.root}")
    market = _read_json(tree, MARKETPLACE_FILE) if listed else None
    if market is None:
        listing, plugins = None, _lone_plugin(tree, repository)
    else:
        listing, plugins = _marketplace(tree, market, repository, plugin_paths)
    unused = sorted(set(plugin_paths) - {found.name for found in plugins if found.external})
    if unused:
        raise RepositoryError(f"--plugin-path: no external plugin named {', '.join(unused)}")
    return listing, sorted(plugins, key=lambda found: found.name)


def _lone_plugin(tree: Tree, repository: str | None) -> list[Found]:
    if not tree.exists(PLUGIN_FILE):
        return []
    manifest = _manifest(tree, "")
    name = _text(manifest.get("name"))
    if not name:
        tree.report(PLUGIN_FILE, "missing name")
        name = tree.root.name
    return [_found(name, {}, manifest, tree, "", repository, False)]


def _marketplace(
    tree: Tree,
    market: dict[str, Any],
    repository: str | None,
    plugin_paths: Mapping[str, Path],
) -> tuple[Listing, list[Found]]:
    name = _text(market.get("name"))
    if not name:
        tree.report(MARKETPLACE_FILE, "missing name")
        name = tree.root.name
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
    base = _text(metadata.get("pluginRoot")) or ""
    for index, entry in enumerate(entries):
        entry_name = _text(entry.get("name")) if isinstance(entry, dict) else None
        if not entry_name:
            tree.report(MARKETPLACE_FILE, f"plugins[{index}] has no name")
        elif entry_name in plugins:
            tree.report(MARKETPLACE_FILE, f"plugin {entry_name} is listed twice")
        else:
            found = _entry(tree, entry_name, entry, base, repository, plugin_paths)
            if found:
                plugins[entry_name] = found
    return listing, list(plugins.values())


def _entry(
    tree: Tree,
    name: str,
    entry: dict[str, Any],
    base: str,
    repository: str | None,
    plugin_paths: Mapping[str, Path],
) -> Found | None:
    source = entry.get("source")
    if isinstance(source, str):
        folder = PurePosixPath(base, source).as_posix()
        folder = "" if folder == "." else folder
        if folder and tree.excluded(folder):
            return None
        if folder and not tree.folder(folder):
            tree.report(MARKETPLACE_FILE, f"plugin {name}: {source!r} is not a folder to read")
            return _found(name, entry, {}, None, folder, repository, False)
        return _found(name, entry, _manifest(tree, folder), tree, folder, repository, False)
    origin = _origin(source)
    if name not in plugin_paths:
        return _found(name, entry, {}, None, "", origin, True)
    path = plugin_paths[name].resolve()
    if not path.is_dir():
        raise RepositoryError(f"--plugin-path: {plugin_paths[name]} is not a folder")
    copy = Tree(path, tree.problems, plugin=name)
    origin = origin or _gitinfo.repository_name(path)
    return _found(name, entry, _manifest(copy, ""), copy, "", origin, True)


def _found(
    name: str,
    entry: dict[str, Any],
    manifest: dict[str, Any],
    tree: Tree | None,
    folder: str,
    repository: str | None,
    external: bool,
) -> Found:
    """Merge a marketplace entry and a plugin manifest; the manifest wins."""
    return Found(
        name,
        _text(manifest.get("version")) or _text(entry.get("version")),
        _text(manifest.get("description")) or _text(entry.get("description")),
        tree,
        folder,
        repository,
        external,
    )


def _manifest(tree: Tree, folder: str) -> dict[str, Any]:
    path = f"{folder}/{PLUGIN_FILE}" if folder else PLUGIN_FILE
    if not tree.exists(path):
        return {}
    manifest = _read_json(tree, path) or {}
    for key in _CUSTOM_PATH_KEYS:
        if key in manifest:
            tree.report(path, f"custom {key} paths are not read, only the {key}/ folder")
    return manifest


def _read_json(tree: Tree, path: str) -> dict[str, Any] | None:
    try:
        data = json.loads(tree.text(path))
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
    """Return `owner/name` of a source that is another repository."""
    if not isinstance(source, dict):
        return None
    repo = _text(source.get("repo"))
    if repo:
        return repo
    url = _text(source.get("url"))
    return _gitinfo.parse_remote(url) if url else None


def _text(value: Any) -> str | None:
    """Return a stripped non-empty string, or None for anything else."""
    return value.strip() or None if isinstance(value, str) else None
