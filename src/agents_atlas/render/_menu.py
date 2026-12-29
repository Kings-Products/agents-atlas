"""The navigation of the site as a menu of the host site, in its markup or as data.

The menu holds the pages of the site, the guides, the automations by group and the plugins. The
items of a plugin are listed only on its own pages: a menu is repeated on every page, so listing
them all would grow a site of hundreds of items with the square of their number.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from html import escape

from .._config import HostConfig
from ..model import ItemRef, Plugin
from ._automations import grouped
from ._context import SiteContext
from ._format import folder_groups, folder_noun, installable
from ._links import (
    AUTOMATIONS_PATH,
    FLOW_PATH,
    GUIDES_PATH,
    ICONS_PATH,
    INDEX_PATH,
    PageLinks,
)

MENU_PATH = "menu.json"
# Themes that number the depth of a menu entry (`toctree-l1`) need the number of the new depth.
_LEVEL = re.compile(r"(?<=-l)(\d)$")


@dataclass(frozen=True)
class MenuEntry:
    """One link of the menu."""

    label: str
    href: str
    current: bool = False


@dataclass(frozen=True)
class MenuGroup:
    """A titled list of entries; its link opens its part of the catalog."""

    label: str
    href: str
    entries: tuple[MenuEntry, ...]
    current: bool = False
    """Whether the open page is the one of its link, and of none of the entries."""


@dataclass(frozen=True)
class MenuClasses:
    """The classes copied from the host's menu at the place the groups are added.

    Attributes:
        list_class: Of the list that holds the entry the groups go under.
        item: Of a list item next to it, without the marks of the current page.
        link: Of the link in that item, without the marks.
        current_item: The marks of the current page on a list item.
        current_link: The marks of the current page on a link.
    """

    list_class: tuple[str, ...] = ()
    item: tuple[str, ...] = ()
    link: tuple[str, ...] = ()
    current_item: tuple[str, ...] = ()
    current_link: tuple[str, ...] = ()


def menu_groups(
    ctx: SiteContext, links: PageLinks, opened: Iterable[Plugin] = ()
) -> tuple[MenuGroup, ...]:
    """The groups of the menu of one page.

    Args:
        ctx: Shared build state.
        links: Link builder of the page that shows the menu.
        opened: Plugins whose items are listed: the one the page belongs to.
    """

    def entry(label: str, path: str) -> MenuEntry:
        return MenuEntry(label, links.to(path), path == links.here)

    def group(label: str, path: str, entries: list[MenuEntry], anchor: str = "") -> MenuGroup:
        return MenuGroup(label, f"{links.to(path)}{anchor}", tuple(entries))

    pages = [entry("Home", INDEX_PATH), entry("Flow", FLOW_PATH), entry("Icons", ICONS_PATH)]
    groups = [group("Overview", INDEX_PATH, pages)]
    if ctx.guides:
        found = [entry(g.title, ctx.pages.guide(g.name)) for g in ctx.guides.pages]
        groups.append(group("Guides", GUIDES_PATH, found))
    for title, automations in grouped(ctx.model):
        found = [entry(a.name, ctx.pages.automation(a.id)) for a in automations]
        groups.append(group(title or "Automations", AUTOMATIONS_PATH, found))
    plugins = ctx.model.plugins
    if not plugins:
        return _marked(groups, links)
    label = "Plugins"
    if folder_groups(plugins):
        noun = f"{folder_noun(plugins)}s"
        label = "Contents" if installable(plugins) else noun.capitalize()
    found = [entry(p.name, ctx.pages.plugin(p.name)) for p in plugins]
    groups.append(group(label, INDEX_PATH, found))
    for plugin in opened:
        for kind, items in plugin.by_kind():
            if not items:
                continue
            refs = [ItemRef(plugin.name, kind, data.name) for data in items]
            found = [entry(ref.name, ctx.pages.item(ref)) for ref in refs]
            title = f"{plugin.name}: {kind}s" if len(plugins) > 1 else f"{kind.capitalize()}s"
            path = ctx.pages.plugin(plugin.name)
            groups.append(group(title, path, found, f"#{kind}s"))
    return _marked(groups, links)


def _marked(groups: list[MenuGroup], links: PageLinks) -> tuple[MenuGroup, ...]:
    """The groups with the open page marked on a group's own link, when no entry is that page.

    Several groups may lead to one index page: the first of them is marked.
    """
    if not any(entry.current for group in groups for entry in group.entries):
        here = links.to(links.here)
        for at, group in enumerate(groups):
            if group.href == here:
                groups[at] = replace(group, current=True)
                break
    return tuple(groups)


def menu_html(
    groups: tuple[MenuGroup, ...], host: HostConfig, classes: MenuClasses | None = None
) -> str:
    """The groups as markup: the configured templates, else nested lists.

    Args:
        groups: What `menu_groups` returned.
        host: Templates and the class of the current entry.
        classes: Classes copied from the host's menu, when the groups go inside it.
    """
    classes = classes or MenuClasses()
    body = "".join(_group(group, host, classes) for group in groups)
    if host.group:
        return body
    return f"<ul{_class(classes.list_class)}>\n{body}</ul>\n"


def menu_json(ctx: SiteContext) -> str:
    """The whole menu as data, with links as seen from the site folder."""
    links = ctx.links(INDEX_PATH)
    data = {
        "catalog": links.to(INDEX_PATH),
        "groups": [
            {
                "label": group.label,
                "url": group.href,
                "items": [{"label": e.label, "url": e.href} for e in group.entries],
            }
            for group in menu_groups(ctx, links, ctx.model.plugins)
        ],
    }
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def _group(group: MenuGroup, host: HostConfig, classes: MenuClasses) -> str:
    open_group = group.current or any(entry.current for entry in group.entries)
    aria = ' aria-current="page"' if group.current else ""
    items = "".join(_entry(entry, host, classes) for entry in group.entries)
    if host.group:
        return _fill(
            host.group,
            label=escape(group.label),
            href=escape(group.href),
            items=items,
            **{"class": host.current if open_group else "", "aria": aria},
        )
    item = _deeper(classes.item, 1) + (classes.current_item if open_group else ())
    link = _deeper(classes.link, 1)
    if group.current:
        item += classes.current_item or (host.current,)
        link += classes.current_link
    return (
        f"<li{_class(item)}><a{_class(link)} "
        f'href="{escape(group.href)}"{aria}>{escape(group.label)}</a>\n'
        f"<ul{_class(classes.list_class)}>\n{items}</ul></li>\n"
    )


def _entry(entry: MenuEntry, host: HostConfig, classes: MenuClasses) -> str:
    aria = ' aria-current="page"' if entry.current else ""
    if host.item:
        return _fill(
            host.item,
            label=escape(entry.label),
            href=escape(entry.href),
            aria=aria,
            **{"class": host.current if entry.current else ""},
        )
    item = _deeper(classes.item, 2)
    link = _deeper(classes.link, 2)
    if entry.current:
        item += classes.current_item or (host.current,)
        link += classes.current_link
    return (
        f'<li{_class(item)}><a{_class(link)} href="{escape(entry.href)}"{aria}>'
        f"{escape(entry.label)}</a></li>\n"
    )


def _fill(template: str, **values: str) -> str:
    """Replace `{name}` in one pass, so a value that holds a brace is not filled again."""
    names = "|".join(values)
    return re.sub(rf"\{{({names})\}}", lambda found: values[found.group(1)], template) + "\n"


def _class(names: tuple[str, ...]) -> str:
    return f' class="{escape(" ".join(dict.fromkeys(names)))}"' if names else ""


def _deeper(names: tuple[str, ...], levels: int) -> tuple[str, ...]:
    return tuple(_LEVEL.sub(lambda m: str(int(m.group()) + levels), name) for name in names)
