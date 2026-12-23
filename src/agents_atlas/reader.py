"""Turns a repository folder into a `Model`."""

from collections.abc import Mapping
from pathlib import Path

from . import _gitinfo
from ._config import find_config, load_config
from ._discovery import Found, Listing, discover
from ._files import Tree
from ._plugin import Document, read_items
from ._relations import find_relations
from .model import Marketplace, Model, Plugin


def read_repository(
    root: Path,
    repository: str | None = None,
    config: Path | None = None,
    plugin_paths: Mapping[str, Path] | None = None,
) -> Model:
    """Read a marketplace or plugin repository folder into a model. No network is used.

    Args:
        root: The repository folder.
        repository: `owner/name` of the repository. Defaults to the `origin` remote of the folder.
        config: Config file. Defaults to `agents-atlas.yml` at the repository root, if any.
        plugin_paths: Local copies of the plugins that live in other repositories, by name. A
            plugin without one is listed with no skills or agents.

    Returns:
        The model. A file that cannot be used is listed in `problems` and never fails the run.

    Raises:
        ConfigError: The config file is invalid.
        RepositoryError: The folder is not a marketplace nor a plugin, or `plugin_paths` does not
            fit it.
    """
    root = root.resolve()
    settings = load_config(config or find_config(root))
    repository = repository or _gitinfo.repository_name(root)
    tree = Tree(root, [], exclude=settings.exclude)
    listing, found = discover(tree, repository, plugin_paths or {})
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
    for item in found:
        plugin = _plugin(item, listing)
        if item.tree:
            dates = history(item.tree)
            items = read_items(item.tree, item.name, item.folder, dates, settings.commands)
            plugin.skills, plugin.agents, plugin.evals = items.skills, items.agents, items.evals
            plugin.updated = dates.get(item.folder)
            where = item.tree.root
            plugin.ref = model.ref if where == root else _gitinfo.commit_sha(where)
            documents.extend(items.documents)
        model.plugins.append(plugin)
    model.relations = find_relations(documents)
    model.problems.sort(key=lambda item: (item.plugin or "", item.path, item.reason))
    return model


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
        version=found.version,
        description=found.description,
        folder=found.folder if found.tree else None,
        repository=found.repository,
        external=found.external,
        read=found.tree is not None,
        install=f"claude plugin install {found.name}@{listing.name}" if listing else None,
        updated=None,
        ref=None,
    )
