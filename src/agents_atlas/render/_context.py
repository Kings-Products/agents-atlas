"""What every page builder shares: the model indexed by page, caller and service."""

import posixpath
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property

from ..model import (
    Agent,
    Command,
    Hook,
    ItemKind,
    ItemRef,
    Model,
    Plugin,
    Relation,
    RelationKind,
    Skill,
)
from . import _markdown
from ._format import LOCAL_SERVICES, folder_groups, installable, named_kinds
from ._images import GuideImages
from ._links import PageIndex, PageLinks
from ._options import SiteOptions
from ._wiki import Guide, Guides


@dataclass(frozen=True, slots=True)
class Item:
    """A skill, agent or slash command with the plugin that holds it."""

    ref: ItemRef
    plugin: Plugin
    data: Skill | Agent

    @property
    def folder(self) -> str:
        """Folder of its file, from the root of its repository."""
        return posixpath.dirname(self.data.source)


@dataclass
class SiteContext:
    """The model and the indexes built once from it."""

    model: Model
    options: SiteOptions
    site_name: str
    pages: PageIndex
    items: dict[ItemRef, Item]
    outgoing: dict[tuple[ItemRef, RelationKind], list[Relation]]
    incoming: dict[tuple[ItemRef, RelationKind], list[Relation]]
    scripts: dict[str, list[tuple[ItemRef, Command]]]
    """Commands of other repositories, by name, with the items that run each."""
    guides: Guides | None = None
    """None when the site has no guide."""
    documents: Guides | None = None
    """The guides folder, when some page of it is a guide or is attached to an item."""
    attached_to: dict[str, list[ItemRef]] = field(default_factory=dict)
    """The items that show each attached page, by page name, in the order of the config."""
    anchors: dict[str, str] = field(default_factory=dict)
    """The id of the section of each attached page, by page name."""
    images: GuideImages | None = None
    host_folder: str | None = None
    """The way from the output folder to the folder of the host page; None without a host page."""
    guide_anchors: dict[str, frozenset[str]] = field(default_factory=dict)
    heading_cache: dict[ItemRef, frozenset[str]] = field(default_factory=dict)
    source_cache: dict[tuple[str | None, str | None], dict[str, ItemRef]] = field(
        default_factory=dict
    )
    near_cache: dict[str, dict[str, ItemRef]] = field(default_factory=dict)

    @classmethod
    def create(cls, model: Model, options: SiteOptions, folder_name: str) -> "SiteContext":
        """Index a model.

        Args:
            model: The read repository.
            options: Build options.
            folder_name: Title of the site when neither an option nor the model names it.
        """
        items = {item.ref: item for plugin in model.plugins for item in _items(plugin)}
        outgoing: dict[tuple[ItemRef, RelationKind], list[Relation]] = {}
        incoming: dict[tuple[ItemRef, RelationKind], list[Relation]] = {}
        for relation in model.relations:
            if relation.source in items and relation.target in items:
                outgoing.setdefault((relation.source, relation.kind), []).append(relation)
                incoming.setdefault((relation.target, relation.kind), []).append(relation)
        for found in outgoing.values():
            found.sort(key=lambda r: (r.line, r.target.name, r.target.plugin, r.target.kind))
        for found in incoming.values():
            found.sort(key=lambda r: (r.source.name, r.source.plugin, r.source.kind))
        scripts: dict[str, list[tuple[ItemRef, Command]]] = {}
        for ref, item in items.items():
            if isinstance(item.data, Skill):
                for command in item.data.commands:
                    scripts.setdefault(command.command, []).append((ref, command))
        plugins = installable(model.plugins)
        only = plugins[0].name if len(plugins) == 1 else None
        name = model.marketplace.name if model.marketplace else only
        found_guides = options.guides
        documents = (
            found_guides
            if found_guides and (found_guides.pages or found_guides.attachments)
            else None
        )
        guides = documents if documents and documents.pages else None
        attached_to: dict[str, list[ItemRef]] = {}
        for ref, attached in (documents.attached if documents else {}).items():
            for guide in attached:
                attached_to.setdefault(guide.name, []).append(ref)
        guide_names = [guide.name for guide in guides.pages] if guides else []
        return cls(
            model=model,
            options=options,
            site_name=options.site_name or name or folder_name,
            pages=PageIndex(
                model.plugins,
                list(items),
                guide_names,
                [found.id for found in model.automations],
            ),
            items=items,
            outgoing=outgoing,
            incoming=incoming,
            scripts=scripts,
            guides=guides,
            documents=documents,
            attached_to=attached_to,
            anchors=_anchors(documents.attachments if documents else []),
            images=GuideImages(documents.tree) if documents else None,
        )

    @cached_property
    def kinds(self) -> list[ItemKind]:
        """The kinds of item the site has at least one of."""
        return [kind for kind in ItemKind if self.of_kind(kind)]

    def named(self, *kinds: str, joiner: str = "or") -> str:
        """The kinds of item as a sentence of this site names them, as `named_kinds` does.

        A site of folders alone names only the kinds it has.
        """
        plugins = self.model.plugins
        only = bool(folder_groups(plugins)) and not installable(plugins)
        return named_kinds(self.kinds, *kinds, joiner=joiner, only_present=only)

    def hooks_of(self, plugin: Plugin) -> list[tuple[Hook, ItemRef | None]]:
        """Every hook of a plugin: its own, then those of its commands and skills with each."""
        found: list[tuple[Hook, ItemRef | None]] = [(hook, None) for hook in plugin.hooks]
        for kind, items in plugin.by_kind():
            for data in items:
                if isinstance(data, Skill):
                    ref = ItemRef(plugin.name, kind, data.name)
                    found += [(hook, ref) for hook in data.hooks]
        return found

    @cached_property
    def hook_counts(self) -> dict[str, int]:
        """How many hooks each plugin with any has, by name."""
        counts = {plugin.name: len(self.hooks_of(plugin)) for plugin in self.model.plugins}
        return {name: number for name, number in counts.items() if number}

    def links(self, here: str, markdown: bool = False) -> PageLinks:
        """Link builder of the page at `here`, or of its Markdown copy."""
        return PageLinks(self.pages, here, self.options.base_url, markdown)

    def of_kind(self, kind: ItemKind) -> list[Item]:
        """Every item of one kind, in the order of the plugins."""
        return [item for item in self.items.values() if item.ref.kind == kind]

    def written_in(self, relation: Relation) -> Item:
        """The item whose file holds the evidence of a relation.

        That is the source, except for a call known only from the target's description. The two
        can be in different repositories.
        """
        source = self.items[relation.source]
        return source if relation.file == source.data.source else self.items[relation.target]

    def calls(self, ref: ItemRef) -> list[Relation]:
        """What an item calls."""
        return self.outgoing.get((ref, RelationKind.CALLS), [])

    def mentions(self, ref: ItemRef) -> list[Relation]:
        """What an item names without calling it."""
        return self.outgoing.get((ref, RelationKind.MENTIONS), [])

    def callers(self, ref: ItemRef) -> list[Relation]:
        """The calls of an item."""
        return self.incoming.get((ref, RelationKind.CALLS), [])

    def mentioned_by(self, ref: ItemRef) -> list[Relation]:
        """The mentions of an item."""
        return self.incoming.get((ref, RelationKind.MENTIONS), [])

    def access(self, ref: ItemRef) -> dict[str, list[ItemRef]]:
        """What an item reaches outside the machine of the session, by service.

        An agent reaches what its tools do; the list of agents is then empty. A skill reaches
        what the agents it calls do, listed for each service.
        """
        if ref.kind == ItemKind.AGENT:
            services = sorted(_services(self.items[ref]) - LOCAL_SERVICES)
            return {service: [] for service in services}
        found: dict[str, list[ItemRef]] = {}
        for relation in self.calls(ref):
            if relation.target.kind != ItemKind.AGENT:
                continue
            for service in sorted(_services(self.items[relation.target]) - LOCAL_SERVICES):
                agents = found.setdefault(service, [])
                if relation.target not in agents:
                    agents.append(relation.target)
        return found

    def sources_near(self, plugin: Plugin) -> dict[str, ItemRef]:
        """The items whose files a relative link of `plugin` can reach, by path.

        Those are the items of the same repository. Without a known repository, the plugins of the
        folder that was read share it, and a plugin copied from elsewhere stands alone. A file
        that the plugin lists too is its own item, not the one of another plugin.
        """
        if plugin.name not in self.near_cache:
            shared = self._shared_sources(plugin)
            own = {
                item.data.source: ref
                for ref, item in self.items.items()
                if ref.plugin == plugin.name and _has_own_file(item)
            }
            taken = any(shared[path] != ref for path, ref in own.items())
            self.near_cache[plugin.name] = {**shared, **own} if taken else shared
        return self.near_cache[plugin.name]

    def _shared_sources(self, plugin: Plugin) -> dict[str, ItemRef]:
        if plugin.repository:
            key = (plugin.repository, None)
        else:
            key = (None, plugin.name if plugin.external else None)
        if key not in self.source_cache:
            self.source_cache[key] = {
                item.data.source: ref
                for ref, item in self.items.items()
                if _has_own_file(item)
                and item.plugin.repository == plugin.repository
                and (
                    plugin.repository
                    or (
                        item.plugin.name == plugin.name
                        if plugin.external
                        else not item.plugin.external
                    )
                )
            }
        return self.source_cache[key]

    @cached_property
    def guide_summaries(self) -> dict[str, str]:
        """The first paragraph of each guide, by name."""
        found = self.guides.pages if self.guides else []
        return {guide.name: _markdown.first_paragraph(guide.body, wiki=True) for guide in found}

    @cached_property
    def services(self) -> list[tuple[str, int]]:
        """The services some item reaches, the most common first, with how many items do."""
        counts: dict[str, int] = {}
        for ref in self.items:
            for service in self.access(ref):
                counts[service] = counts.get(service, 0) + 1
        return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))

    def lookup(self, text: str, plugin: Plugin) -> ItemRef | None:
        """The item a code span of `plugin` names, when there is no doubt about it.

        A slash before the name prefers a slash command, and no slash a skill or agent.
        `namespace:name` names an item of that plugin. A bare name is an item of the same plugin,
        or the only one of the site with that name when the name has a hyphen or a colon.
        """
        name = text.removeprefix("/")
        slashed = name != text
        namespace, separator, rest = name.partition(":")
        if separator:
            owners = [other for other in self.model.plugins if other.namespace == namespace]
            found = self._meant(rest, owners, slashed)
            if len(found) == 1:
                return found[0]
        own = self._meant(name, [plugin], slashed)
        if own:
            return own[0]
        if "-" not in name and ":" not in name:
            return None
        found = self._meant(name, self.model.plugins, slashed)
        return found[0] if len(found) == 1 else None

    def _meant(self, name: str, plugins: Iterable[Plugin], slashed: bool) -> list[ItemRef]:
        """The items a name may mean: with a slash, only the commands when there is one."""
        found = self._named(name, plugins)
        commands = [ref for ref in found if ref.kind is ItemKind.COMMAND]
        return commands if slashed and commands else found

    def _named(self, name: str, plugins: Iterable[Plugin]) -> list[ItemRef]:
        """The items of those plugins with this name; a skill, then an agent, then a command."""
        return [
            ref
            for plugin in plugins
            for kind in ItemKind
            if (ref := ItemRef(plugin.name, kind, name)) in self.items
        ]


def _anchors(pages: list[Guide]) -> dict[str, str]:
    """An id for each page. A slug holds no `.`, which sets the ids of its headings apart."""
    found: dict[str, str] = {}
    for page in pages:
        base = anchor = f"doc-{_markdown.heading_slug(page.name)}"
        number = 1
        while anchor in found.values():
            number += 1
            anchor = f"{base}-{number}"
        found[page.name] = anchor
    return found


def _items(plugin: Plugin) -> Iterable[Item]:
    for kind, found in plugin.by_kind():
        for data in found:
            yield Item(ItemRef(plugin.name, kind, data.name), plugin, data)


def _has_own_file(item: Item) -> bool:
    """Whether the item is a file, not a text written in a manifest."""
    return item.data.source.endswith(".md")


def _services(item: Item) -> set[str]:
    data = item.data
    return {group.service for group in data.tools or ()} if isinstance(data, Agent) else set()
