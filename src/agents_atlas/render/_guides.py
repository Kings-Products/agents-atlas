"""The pages of Guides and the block of Home, and the pages attached to an item."""

import posixpath
import stat
from dataclasses import dataclass
from urllib.parse import quote, unquote

from markupsafe import Markup

from .._files import Tree, is_ignored
from .._unicode import clean
from ..model import ItemKind, ItemRef, Plugin
from . import _rewrite
from ._context import SiteContext
from ._format import subject
from ._images import is_absolute
from ._links import GUIDES_PATH, PageLinks, github_url
from ._markdown import (
    Heading,
    Rendered,
    Resolver,
    heading_ids,
    heading_slug,
    render_blocks,
)
from ._text import TEXT_PREFIX
from ._views import Crumb, GuideCard, GuideGroup, Section, SectionId
from ._wiki import Guide, page_key


@dataclass(frozen=True, slots=True)
class HomeGuides:
    """The block of guides of Home; `all` links to the rest when not every guide is shown."""

    cards: list[GuideCard]
    total: int
    all: str | None


@dataclass(frozen=True, slots=True)
class GuidesPage:
    """The home of Guides."""

    crumbs: list[Crumb]
    lead: str
    groups: list[GuideGroup]


@dataclass(frozen=True, slots=True)
class Neighbour:
    """The guide before or after the one on the page."""

    title: str
    href: str


@dataclass(frozen=True, slots=True)
class GuidePage:
    """One guide."""

    name: str
    crumbs: list[Crumb]
    html: Markup
    toc: tuple[Heading, ...]
    previous: Neighbour | None
    next: Neighbour | None


def home_guides(ctx: SiteContext, links: PageLinks) -> HomeGuides | None:
    """The guides Home shows, or None when it shows none."""
    if not ctx.guides or not ctx.guides.on_home:
        return None
    shown, total = ctx.guides.on_home, len(ctx.guides.pages)
    return HomeGuides(
        [_card(ctx, links, guide) for guide in shown],
        total,
        links.to(GUIDES_PATH) if total > len(shown) else None,
    )


def build_guides_page(ctx: SiteContext, links: PageLinks) -> GuidesPage:
    """Build the home of Guides."""
    groups = [
        GuideGroup(section.title, [_card(ctx, links, guide) for guide in section.guides])
        for section in ctx.guides.sections
    ]
    lead = f"Guides to {subject(ctx.model)}, written by hand."
    return GuidesPage([Crumb("Guides")], lead, groups)


def build_guide_page(ctx: SiteContext, links: PageLinks, guide: Guide) -> GuidePage:
    """Build the page of one guide."""
    order = ctx.guides.pages
    index = order.index(guide)
    resolver = _GuideLinks(ctx, links, guide).resolver()
    if links.markdown:
        rendered = Rendered(_rewrite.blocks(guide.body, resolver, top_level=2))
    else:
        rendered = render_blocks(
            guide.body, resolver, id_prefix=TEXT_PREFIX, top_level=2, title=guide.heading
        )
    return GuidePage(
        name=guide.title,
        crumbs=[Crumb("Guides", links.to(GUIDES_PATH)), Crumb(guide.title)],
        html=rendered.html,
        toc=rendered.toc,
        previous=_neighbour(links, order[index - 1]) if index else None,
        next=_neighbour(links, order[index + 1]) if index + 1 < len(order) else None,
    )


def document_sections(ctx: SiteContext, links: PageLinks, owner: ItemRef) -> list[Section]:
    """One section for each page attached to an item, for the page of that item."""
    found = []
    for guide in ctx.documents.attached.get(owner, ()) if ctx.documents else ():
        anchor = ctx.anchors[guide.name]
        resolver = _GuideLinks(ctx, links, guide, owner).resolver()
        if links.markdown:
            text = _rewrite.blocks(guide.body, resolver)
        else:
            text = render_blocks(
                guide.body,
                resolver,
                id_prefix=f"{anchor}.",
                title=guide.heading,
                top=f"#{anchor}",
            ).html
        found.append(Section(SectionId.DOCUMENT, guide.title, text, anchor=anchor))
    return found


def _card(ctx: SiteContext, links: PageLinks, guide: Guide) -> GuideCard:
    return GuideCard(guide.title, links.guide(guide.name), ctx.guide_summaries[guide.name])


def _neighbour(links: PageLinks, guide: Guide) -> Neighbour:
    return Neighbour(guide.title, links.guide(guide.name))


class _GuideLinks:
    """Where the relative links and images of one guide or attached page go."""

    def __init__(
        self, ctx: SiteContext, links: PageLinks, guide: Guide, owner: ItemRef | None = None
    ) -> None:
        self.ctx = ctx
        self.links = links
        self.guide = guide
        self.owner = owner
        """The item whose page shows the text; None for a guide."""
        self._guides = {page_key(other.name): other for other in ctx.documents.pages}
        self._attached = {page_key(other.name): other for other in ctx.documents.attachments}

    def resolver(self) -> Resolver:
        return Resolver(link=self._link, image=self._image, wiki=True, diagrams=True)

    def _image(self, source: str) -> str | None:
        path = unquote(source.partition("#")[0].partition("?")[0])
        copy = self.ctx.images.add(posixpath.normpath(path), self.guide.source)
        return self.links.to(copy) if copy else None

    def _link(self, href: str) -> str | None:
        """The page of a guide or of an item, else the file on GitHub."""
        path, _, fragment = href.partition("#")
        path = unquote(path.partition("?")[0])
        if not path:
            return None
        normal = posixpath.normpath(path)
        fragment = unquote(fragment)
        if "/" not in normal and normal != "..":
            other = self._guides.get(page_key(normal))
            if other:
                return self._to_guide(other, fragment)
            attached = self._attached.get(page_key(normal))
            if attached:
                return self._to_section(attached, fragment)
            page = self._named(normal)
            if page:
                return page
        return self._in_repository(normal, fragment, folder=path.endswith("/"))

    def _to_guide(self, guide: Guide, fragment: str) -> str:
        page = self.links.guide(guide.name)
        ident = self._heading(guide, TEXT_PREFIX, fragment)
        return f"{page}#{ident}" if ident else page

    def _to_section(self, guide: Guide, fragment: str) -> str:
        """The section of an attached page: on this item's page when it has it."""
        owners = self.ctx.attached_to[guide.name]
        page = self.links.item(self.owner if self.owner in owners else owners[0])
        if self.links.markdown:
            return page
        anchor = self.ctx.anchors[guide.name]
        return f"{page}#{self._heading(guide, f'{anchor}.', fragment) or anchor}"

    def _heading(self, guide: Guide, prefix: str, fragment: str) -> str | None:
        """The id of the heading a fragment names; None for the top of the text."""
        # The title is not in the body: a link to it is a link to the top.
        if self.links.markdown or not fragment or fragment.lower() == heading_slug(guide.heading):
            return None
        if guide.name not in self.ctx.guide_anchors:
            found = heading_ids(guide.body, prefix, wiki=True, title=guide.heading)
            self.ctx.guide_anchors[guide.name] = found
        ids = self.ctx.guide_anchors[guide.name]
        for anchor in (fragment, fragment.lower()):
            if f"{prefix}{anchor}" in ids:
                return f"{prefix}{anchor}"
        return None

    def _named(self, name: str) -> str | None:
        """The page of the plugin, skill or agent with this name, when only one has it."""
        key = page_key(name)
        for plugin in self.ctx.model.plugins:
            if page_key(plugin.name) == key:
                return self.links.plugin(plugin.name)
        for kind in ItemKind:
            found = [r for r in self.ctx.items if r.kind == kind and page_key(r.name) == key]
            if found:
                return self.links.item(found[0]) if len(found) == 1 else None
        return None

    def _in_repository(self, path: str, fragment: str, folder: bool) -> str | None:
        """A link to a file of the repository, when the guides folder belongs to it."""
        root, model = self.ctx.documents.repository_root, self.ctx.model
        if root is None:
            return None
        inside = self.ctx.documents.tree.root.relative_to(root).as_posix()
        if is_absolute(path):
            return None
        full = posixpath.normpath(posixpath.join(inside, path))
        full = "" if full == "." else full
        source = self._source(full)
        if source:
            return self.links.item(source)
        if any(is_ignored(part) for part in full.split("/") if part):
            return None
        # Refuses `..` and links, so nothing tells what exists outside the repository.
        found = Tree(root, []).info(full)
        if found is None:
            return None
        here = Plugin("", "", None, None, "", model.repository, False, True, None, None, model.ref)
        url = github_url(here, clean(full), folder=folder or stat.S_ISDIR(found.st_mode))
        return f"{url}#{quote(fragment)}" if url and fragment else url

    def _source(self, path: str) -> ItemRef | None:
        """The item written in a file of the repository."""
        wanted = (path, posixpath.join(path, "SKILL.md"))
        return next(
            (
                ref
                for ref, item in self.ctx.items.items()
                if not item.plugin.external
                and item.data.source in wanted
                and item.data.source.endswith(".md")
            ),
            None,
        )
