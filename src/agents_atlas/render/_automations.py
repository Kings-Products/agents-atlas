"""The pages of Automations, the block of Home, and each automation as a graph of cards."""

import posixpath
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

from yaml2flow import (
    Card,
    Detail,
    Edge,
    Flow,
    Part,
    Rendered,
    Step,
    Tag,
    TrustedLink,
    render,
)

from ..model import Automation, AutomationCard, AutomationStep, ItemRef, Model, Problem
from ._context import SiteContext
from ._format import subject
from ._links import AUTOMATIONS_PATH, PageLinks, github_url
from ._markdown import heading_names, heading_slug
from ._text import TEXT_PREFIX
from ._views import Crumb, GuideCard, GuideGroup
from ._wiki import Guide, Guides, page_key


@dataclass(frozen=True, slots=True)
class AutomationsPage:
    """The index of the automations."""

    crumbs: list[Crumb]
    lead: str
    groups: list[GuideGroup]


_PREFIX = "cg"
"""Starts the ids of the drawing; the anchors of the cards are part of the site's addresses."""

_MAX_USES = 50
"""Rows of a list of who points here; a file of aliases can ask for thousands."""


@dataclass(frozen=True, slots=True)
class Use:
    """A card, or one of its steps, that points to the thing a page is about."""

    name: str
    href: str
    """The page of the automation."""
    card_href: str
    """The card on that page; the page alone in a Markdown copy."""
    card: str
    step: str | None


@dataclass(frozen=True, slots=True)
class Uses:
    """The first of the places that point somewhere, and how many more there are."""

    rows: list[Use]
    more: int

    @property
    def total(self) -> int:
        return len(self.rows) + self.more


def _first(found: list[Use]) -> Uses:
    return Uses(found[:_MAX_USES], max(0, len(found) - _MAX_USES))


@dataclass(frozen=True, slots=True)
class AutomationPage:
    """One automation."""

    name: str
    crumbs: list[Crumb]
    description: str | None
    trigger: tuple[str, ...]
    used_by: Uses
    graph: Rendered
    cards: list[tuple[Card, list[Detail]]]
    """Each card with what it needs, receives and passes on, in words, for the Markdown copy."""


def grouped(model: Model) -> list[tuple[str, list[Automation]]]:
    """The automations under their group.

    Those without one come first, under an empty title, then the groups the config lists, in its
    order, then the others in the order the files first name them.
    """
    groups: dict[str, list[Automation]] = {title: [] for title in ("", *model.automation_groups)}
    for found in model.automations:
        groups.setdefault(found.group or "", []).append(found)
    return [(title, found) for title, found in groups.items() if found]


def automation_groups(ctx: SiteContext, links: PageLinks) -> list[GuideGroup]:
    """Every automation as a card, group by group, for the index and for Home."""
    return [
        GuideGroup(
            title,
            [GuideCard(a.name, links.automation(a.id), a.description or "") for a in automations],
        )
        for title, automations in grouped(ctx.model)
    ]


def item_uses(ctx: SiteContext, links: PageLinks, target: ItemRef) -> Uses:
    """The steps that use a skill, agent or command."""
    found = [
        _use(links, automation, number, card, step.name)
        for automation in ctx.model.automations
        for number, card in enumerate(automation.cards)
        for step in card.steps
        if step.item == target
    ]
    return _first(found)


def _used_by(ctx: SiteContext, links: PageLinks, target: Automation) -> Uses:
    """The cards and steps of the other automations that start this one."""
    found = []
    for automation in ctx.model.automations:
        if automation.id == target.id:
            continue
        for number, card in enumerate(automation.cards):
            if card.automation == target.id:
                found.append(_use(links, automation, number, card, None))
            found += [
                _use(links, automation, number, card, step.name)
                for step in card.steps
                if step.automation == target.id
            ]
    return _first(found)


def _use(
    links: PageLinks,
    automation: Automation,
    number: int,
    card: AutomationCard,
    step: str | None,
) -> Use:
    href = links.automation(automation.id)
    anchor = "" if links.markdown else f"#{_PREFIX}-card-{number}"
    return Use(automation.name, href, f"{href}{anchor}", card.name, step)


def build_automations_page(ctx: SiteContext, links: PageLinks) -> AutomationsPage:
    """Build the index of the automations."""
    lead = f"What runs in {subject(ctx.model)}, step by step."
    return AutomationsPage([Crumb("Automations")], lead, automation_groups(ctx, links))


def build_automation_page(
    ctx: SiteContext, links: PageLinks, automation: Automation
) -> AutomationPage:
    """Build the page of one automation."""
    cards = [_card(ctx, links, card) for card in automation.cards]
    values = {
        (card.id, handover.card): handover.values
        for card in automation.cards
        for handover in card.passes
    }
    edges = [
        Edge(other, card.id, values.get((other, card.id), ()))
        for card in automation.cards
        for other in card.needs
    ]
    titles = {card.key: card.title for card in cards}
    return AutomationPage(
        name=automation.name,
        crumbs=[Crumb("Automations", links.to(AUTOMATIONS_PATH)), Crumb(automation.name)],
        description=automation.description,
        trigger=automation.trigger,
        used_by=_used_by(ctx, links, automation),
        graph=render(Flow(tuple(cards), tuple(edges)), prefix=_PREFIX),
        cards=[(card, _links(card.key, edges, titles)) for card in cards],
    )


def _links(key: str, edges: list[Edge], titles: dict[str, str]) -> list[Detail]:
    """What a card needs, receives and passes on, in the words of the list of the drawing."""
    incoming = [edge for edge in edges if edge.target == key]
    found = []
    if incoming:
        needs = ", ".join(titles[edge.source] for edge in incoming)
        found.append(Detail("Needs", (Part(needs),)))
    found += [
        Detail(f"Receives from {titles[edge.source]}", (Part(", ".join(edge.values)),))
        for edge in incoming
        if edge.values
    ]
    found += [
        Detail(f"Passes to {titles[edge.target]}", (Part(", ".join(edge.values)),))
        for edge in edges
        if edge.source == key and edge.values
    ]
    return found


def check_guides(model: Model, guides: Guides | None, hosted: bool = False) -> None:
    """Report, in the model, the `optional.guide` of a card that no guide or section answers.

    Args:
        model: The read repository.
        guides: The guides of the site, or None when none are configured.
        hosted: Whether the pages go inside a site, whose pages an address may name.
    """
    for automation in model.automations:
        for card in automation.cards:
            wanted = card.optional.guide if card.optional else None
            if not wanted or (hosted and guides is None and _is_address(wanted)):
                continue
            name, _, section = wanted.partition("#")
            guide = _guide(guides, name)
            if guide is None:
                reason = f"card {card.id!r}: no page of the guides is called {name!r}"
            elif section and _anchor(guide, TEXT_PREFIX, section) is None:
                reason = f"card {card.id!r}: the guide {name!r} has no section {section!r}"
            else:
                continue
            model.problems.append(Problem(automation.source, reason))


def _guide(guides: Guides | None, name: str) -> Guide | None:
    found = [*guides.pages, *guides.attachments] if guides else []
    return next((guide for guide in found if page_key(guide.name) == page_key(name)), None)


def _anchor(guide: Guide, prefix: str, section: str) -> str | None:
    """The id of the heading a section names; empty for the title, None when there is none."""
    if section.lower() == heading_slug(guide.heading):
        return ""
    ids = heading_names(guide.body, prefix, wiki=True, title=guide.heading)
    for anchor in (section, section.lower()):
        if f"{prefix}{anchor}" in ids:
            return f"{prefix}{anchor}"
    return None


def _is_address(wanted: str) -> bool:
    """Whether a value is the address of a page: of the web, or a path no page name can be.

    The text comes from the repository, so nothing but `http` and `https` may have a scheme. A
    relative path holds no `:`, which would read as a scheme once `./` and `..` are resolved, and
    no address starts with `//` without naming its scheme.
    """
    if any(char <= " " or char in "\\\x7f" for char in wanted):
        return False
    try:
        parts = urlsplit(wanted)
    except ValueError:
        return False
    if parts.scheme or parts.netloc:
        return parts.scheme in ("http", "https") and bool(parts.netloc)
    if wanted.startswith("//") or (":" in parts.path and not parts.path.startswith("/")):
        return False
    return "/" in parts.path or parts.path.endswith(".html")


def _address_part(ctx: SiteContext, links: PageLinks, address: str) -> Part:
    """A link to a page outside the reference, named after the address.

    A relative path is seen from the folder of the host page, as a link written in that page.
    """
    parts = urlsplit(address)
    names = [name for name in parts.path.split("/") if name not in ("", ".", "..", "index.html")]
    name = unquote(names[-1]).removesuffix(".html") if names else parts.netloc or address
    words = [name, unquote(parts.fragment)] if parts.fragment else [name]
    text = ", ".join(word.replace("-", " ").replace("_", " ") for word in words if word)
    if parts.scheme or parts.path.startswith("/"):
        return Part(text, address)
    path = posixpath.normpath(posixpath.join(quote(ctx.host_folder), parts.path))
    if parts.path.endswith("/") or posixpath.basename(parts.path) in (".", ".."):
        path += "/"
    query = f"?{parts.query}" if parts.query else ""
    fragment = f"#{parts.fragment}" if parts.fragment else ""
    return Part(text, f"{links.root}{path}{query}{fragment}" or "./")


def _guide_part(ctx: SiteContext, links: PageLinks, wanted: str) -> Part:
    """The link to a page of the guides; the words of the file when there is no such page.

    Without guides, a page inside a host site may name one of that site's pages by its address.
    """
    if ctx.host_folder is not None and ctx.options.guides is None and _is_address(wanted):
        return _address_part(ctx, links, wanted)
    name, _, section = wanted.partition("#")
    guide = _guide(ctx.documents, name)
    if guide is None:
        return Part(wanted)
    if guide in ctx.documents.pages:
        page, prefix = links.guide(guide.name), TEXT_PREFIX
        top = ""
    else:
        top = ctx.anchors[guide.name]
        page, prefix = links.item(ctx.attached_to[guide.name][0]), f"{top}."
    anchor = (_anchor(guide, prefix, section) if section else None) or top
    if anchor and not links.markdown:
        page = f"{page}#{anchor}"
    found = _anchor(guide, prefix, section) if section else None
    names = heading_names(guide.body, prefix, wiki=True, title=guide.heading)
    heading = guide.heading if found == "" else names.get(found or "", section)
    title = f"{guide.title}, {heading}" if section else guide.title
    # A page of this site, under a base that only the operator sets.
    return Part(title, TrustedLink(page))


def _card(ctx: SiteContext, links: PageLinks, card: AutomationCard) -> Card:
    tags, details = [], []
    option = card.optional
    if option:
        tags.append(Tag("optional", "optional", option.reason or ""))
        parts = [Part(option.reason)] if option.reason else []
        if parts:
            details.append(Detail("Optional", tuple(parts)))
        setting = []
        if option.setting:
            # A setting is a key, or a sentence that says where to turn it on.
            setting = [Part(option.setting, code=" " not in option.setting)]
        if option.default is not None:
            setting += [Part("default"), Part(option.default, code=True)]
        if setting:
            details.append(Detail("Setting" if option.setting else "", tuple(setting)))
        if option.guide:
            details.append(Detail("Guide", (_guide_part(ctx, links, option.guide),)))
    if card.when:
        tags.append(Tag("if", "has a condition", card.when))
        details.append(Detail("When", (Part(card.when),)))
    if card.note:
        details.append(Detail("Note", (Part(card.note),)))
    waits = [step.waits for step in card.steps if step.waits is not None]
    if card.waits is not None or waits:
        tags.append(Tag("waits", "waits for you", card.waits or ""))
    if card.waits is not None:
        details.append(Detail("Waits for you", (Part(card.waits),) if card.waits else ()))
    if card.automation:
        details.append(_automation_detail(ctx, links, card.automation))
    return Card(
        key=card.id,
        title=card.name,
        description=card.description,
        tags=tuple(tags),
        details=tuple(details),
        steps=tuple(_step(ctx, links, step) for step in card.steps),
    )


def _automation_detail(ctx: SiteContext, links: PageLinks, ident: str) -> Detail:
    """A link to another automation; its id as words when no file answers it."""
    found = next((a for a in ctx.model.automations if a.id == ident), None)
    # A page of this site, under a base that only the operator sets.
    part = Part(found.name, TrustedLink(links.automation(ident))) if found else Part(ident)
    return Detail("Automation", (part,))


def _file_url(ctx: SiteContext, step: AutomationStep) -> str | None:
    """The address of a script file, when the repository of its plugin is known."""
    plugin = next((p for p in ctx.model.plugins if p.name == step.file_plugin), None)
    return github_url(plugin, step.file) if plugin and step.file else None


def _step(ctx: SiteContext, links: PageLinks, step: AutomationStep) -> Step:
    uses = None
    if step.uses:
        href = step.url or _file_url(ctx, step)
        if step.item in ctx.items:
            # A page of this site; the other addresses come from the repository and stay checked.
            href = TrustedLink(links.item(step.item))
        uses = Part(step.uses, href, code=True)
    tags, details = [], []
    if step.note:
        details.append(Detail("", (Part(step.note),)))
    if step.waits is not None:
        tags.append(Tag("waits", "waits for you", step.waits))
        details.append(Detail("Waits for you", (Part(step.waits),) if step.waits else ()))
    if step.automation:
        details.append(_automation_detail(ctx, links, step.automation))
    return Step(step.name, uses, tuple(tags), tuple(details))
