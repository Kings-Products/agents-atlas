"""Turns a repository folder into a `Model`."""

from collections.abc import Mapping
from pathlib import Path

from . import _gitinfo
from ._config import CONFIG_NAME, Config, ConfigError, load_config, parse_config
from ._discovery import Found, Listing, RepositoryError, discover
from ._files import FileError, Tree
from ._plugin import Document, FolderId, read_items
from ._relations import find_relations
from .model import Marketplace, Model, Plugin, PluginKind


def read_repository(
    root: Path,
    repository: str | None = None,
    config: Path | None = None,
    plugin_paths: Mapping[str, Path] | None = None,
) -> Model:
    """Read a marketplace or plugin repository folder into a model. No network is used.

    The skill folders the config names are listed after the plugins, and are enough without any.

    Args:
        root: The repository folder.
        repository: `owner/name` of the repository. Defaults to the `origin` remote of the folder.
        config: Config file. Defaults to `agents-atlas.yml` at the repository root, if any.
        plugin_paths: Local copies of the repositories of the plugins that live elsewhere, by
            plugin name. A plugin without one is listed with no skills or agents.

    Returns:
        The model. A file that cannot be used is listed in `problems` and never fails the run.

    Raises:
        ConfigError: The config file is invalid, or a skill folder it names cannot be used.
        RepositoryError: The folder is not a marketplace nor a plugin and the config names no
            skill folder, there is no plugin and no skill folder has a skill to list, or
            `plugin_paths` does not fit it.
    """
    root = root.resolve()
    tree = Tree(root, [])
    settings = read_config(root, config)
    tree.exclude = settings.exclude
    repository = repository or _gitinfo.repository_name(root)
    listing, found = discover(tree, repository, plugin_paths or {}, settings.skills)
    model = Model(repository=repository, ref=_gitinfo.commit_sha(root), problems=tree.problems)
    model.marketplace = _marketplace(listing, repository)
    histories: dict[Path, dict[str, str]] = {}

    def history(where: Tree) -> dict[str, str]:
        if where.root not in histories:
            histories[where.root], shallow = _gitinfo.last_changes(where.root)
            if shallow:
                where.report(".", "shallow git history: dates of older changes are left out")
        return histories[where.root]

    history(tree)
    documents: list[Document] = []
    listed: set[FolderId] = set()
    for item in found:
        plugin = _plugin(item, listing)
        if item.tree:
            dates = history(item.tree)
            items = read_items(item.tree, item, dates, settings.commands, listed)
            if item.kind is PluginKind.FOLDER and not items.skills:
                continue
            plugin.skills, plugin.agents, plugin.evals = items.skills, items.agents, items.evals
            plugin.slash_commands = items.slash_commands
            plugin.updated = dates.get(item.folder)
            where = item.tree.root
            plugin.ref = model.ref if where == root else _gitinfo.commit_sha(where)
            documents.extend(items.documents)
        model.plugins.append(plugin)
    if settings.skills and not model.plugins:
        reasons = "".join(f"\n{problem.path}: {problem.reason}" for problem in tree.problems)
        raise RepositoryError(
            "no plugin, and no skill to list in the skill folders of the config, "
            f"in {root}{reasons}"
        )
    model.relations = find_relations(documents)
    model.problems.sort(key=lambda item: (item.plugin or "", item.path, item.reason))
    return model


def read_config(root: Path, config: Path | None = None) -> Config:
    """The settings of a repository.

    Args:
        root: The repository folder.
        config: Config file. Defaults to `agents-atlas.yml` at the repository root, if any.

    Raises:
        ConfigError: The config file is invalid.
    """
    return load_config(config) if config else _repository_config(Tree(root.resolve(), []))


def _repository_config(tree: Tree) -> Config:
    """Read the config file at the repository root, if any, without following a link."""
    if not tree.exists(CONFIG_NAME):
        return Config()
    try:
        text = tree.text(CONFIG_NAME)
    except FileError as error:
        raise ConfigError(f"{CONFIG_NAME}: {error}") from error
    return parse_config(text, CONFIG_NAME)


def _marketplace(listing: Listing | None, repository: str | None) -> Marketplace | None:
    if listing is None:
        return None
    return Marketplace(
        listing.name,
        listing.owner,
        listing.description,
        repository,
        f"claude plugin marketplace add {repository}" if repository else None,
    )


def _plugin(found: Found, listing: Listing | None) -> Plugin:
    return Plugin(
        name=found.name,
        namespace=found.namespace,
        version=found.version,
        description=found.description,
        folder=found.folder if found.tree else None,
        repository=found.repository,
        external=found.external,
        read=found.tree is not None,
        install=f"claude plugin install {found.name}@{listing.name}"
        if listing and found.kind is PluginKind.PLUGIN
        else None,
        updated=None,
        ref=None,
        kind=found.kind,
    )
