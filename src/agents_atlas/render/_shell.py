"""The frame of a page: title, assets, sidebar tree and footer."""

import posixpath

from jinja2 import Environment
from markupsafe import Markup, escape

from ..model import ItemRef, Plugin
from ._assets import CARDGRAPH_JS, FAVICON, FLOW_JS, SITE_JS
from ._automations import grouped
from ._context import SiteContext
from ._format import contents, folder_groups, folder_noun, installable
from ._links import (
    AUTOMATIONS_DIR,
    AUTOMATIONS_PATH,
    FLOW_PATH,
    GUIDES_DIR,
    GUIDES_PATH,
    ICONS_PATH,
    INDEX_PATH,
    LLMS_FULL_PATH,
    LLMS_PATH,
    PageLinks,
    github_url,
    markdown_path,
)
from ._options import PRODUCT_NAME
from ._search import DATA_JS
from ._views import (
    GuideEntry,
    GuideTree,
    Shell,
    Source,
    TextLinks,
    TreeGroup,
    TreePlugin,
    plugin_ref,
    ref,
)


class TreeCache:
    """The list of plugins of the sidebar, drawn once for every folder of pages and open plugin.

    The list of a plugin with many items is most of each of its pages, so drawing it again for
    each would make the time of a build grow with the square of the number of items. Pages of one
    folder have the same links, and differ only in the one marked as current. Only the lists of
    the last open plugin are kept: its pages are written one after the other, and keeping every
    list would fill the memory on a site with many plugins.
    """

    def __init__(self, ctx: SiteContext, env: Environment) -> None:
        self._ctx = ctx
        self._template = env.get_template("partials/tree.html")
        self._open: str | None = None
        self._drawn: dict[str, str] = {}
        """By folder of the pages."""

    def tree(self, links: PageLinks, open_plugin: str | None) -> Markup:
        """The list as the page of `links` shows it.

        Args:
            links: Link builder of the page.
            open_plugin: Plugin whose items are listed, if the page is one of its own.
        """
        plugins = self._ctx.model.plugins
        if not plugins:
            return Markup()
        if open_plugin != self._open:
            self._open = open_plugin
            self._drawn.clear()
        key = posixpath.dirname(links.here)
        if key not in self._drawn:
            found = [_tree_plugin(self._ctx, links, plugin, open_plugin) for plugin in plugins]
            self._drawn[key] = self._template.render(tree=found)
        # Each page has one link in the list at most, and no text can write an attribute.
        here = f'href="{escape(links.to(links.here))}"'
        return Markup(self._drawn[key].replace(f"{here}>", f'{here} aria-current="page">', 1))


def build_shell(
    ctx: SiteContext,
    links: PageLinks,
    stylesheets: list[str],
    title: str | None,
    description: str,
    tree: Markup,
) -> Shell:
    """Build the frame of one page.

    Args:
        ctx: The site.
        links: Link builder of the page.
        stylesheets: Names of the sheets in the assets folder.
        title: Name of the page, or None on Home.
        description: For the `description` meta tag.
        tree: The list of plugins of the sidebar, from `TreeCache`.
    """
    model = ctx.model
    icon = ctx.options.icon
    count = contents(model.plugins)
    folders = bool(folder_groups(model.plugins))
    several = f"{folder_noun(model.plugins)}s"
    label, tree_name = "Plugin", "Plugins"
    if folders:
        has_plugins = bool(installable(model.plugins))
        label = "Contents" if has_plugins else several.capitalize()
        tree_name = f"Plugins and {several}" if has_plugins else several.capitalize()
    elif model.marketplace:
        label = model.marketplace.name
    return Shell(
        title=f"{title} · {ctx.site_name}" if title else f"{ctx.site_name} · {PRODUCT_NAME}",
        description=description,
        site_name=ctx.site_name,
        favicon=icon.uri if icon else links.asset(FAVICON),
        favicon_type=icon.media_type if icon else "image/svg+xml",
        root=links.root,
        stylesheets=[links.asset(name) for name in stylesheets],
        data_script=links.asset(DATA_JS),
        script=links.asset(SITE_JS),
        flow_script=links.asset(FLOW_JS),
        map_script=links.asset(CARDGRAPH_JS),
        home=links.to(INDEX_PATH),
        flow=links.to(FLOW_PATH),
        icons=links.to(ICONS_PATH),
        current=links.here,
        tree_label=label,
        tree=tree,
        footer=", ".join(filter(None, [model.marketplace and model.marketplace.name, count])),
        repository=_repository(ctx),
        guides=links.to(GUIDES_PATH) if ctx.guides else None,
        folders=folders,
        kinds=ctx.kinds,
        hooks=bool(ctx.hook_counts),
        tree_name=tree_name,
        guide_tree=_guide_tree(ctx, links),
        icon=icon.uri if icon else None,
        llms=_text_links(ctx, links),
        automations=links.to(AUTOMATIONS_PATH) if model.automations else None,
        automation_tree=_automation_tree(ctx, links),
        layout="fragment.html" if ctx.options.host_page else "base.html",
        theme=ctx.options.host.theme,
    )


def _text_links(ctx: SiteContext, links: PageLinks) -> TextLinks | None:
    if not ctx.options.llms:
        return None
    # The legend of icons says nothing without its drawings, so it has no copy.
    page = None if links.here == ICONS_PATH else links.to(markdown_path(links.here))
    return TextLinks(links.to(LLMS_PATH), links.to(LLMS_FULL_PATH), page)


def _guide_tree(ctx: SiteContext, links: PageLinks) -> list[GuideTree] | None:
    if not ctx.guides or not links.here.startswith(f"{GUIDES_DIR}/"):
        return None
    return [
        GuideTree(
            section.title,
            [
                GuideEntry(
                    guide.title,
                    links.guide(guide.name),
                    ctx.pages.guide(guide.name) == links.here,
                )
                for guide in section.guides
            ],
        )
        for section in ctx.guides.sections
    ]


def _automation_tree(ctx: SiteContext, links: PageLinks) -> list[GuideTree] | None:
    if not ctx.model.automations or not links.here.startswith(f"{AUTOMATIONS_DIR}/"):
        return None
    return [
        GuideTree(
            title,
            [
                GuideEntry(
                    found.name,
                    links.automation(found.id),
                    ctx.pages.automation(found.id) == links.here,
                )
                for found in automations
            ],
        )
        for title, automations in grouped(ctx.model)
    ]


def _tree_plugin(
    ctx: SiteContext, links: PageLinks, plugin: Plugin, open_plugin: str | None
) -> TreePlugin:
    is_open = plugin.name == open_plugin
    groups = []
    for kind, found in plugin.by_kind():
        if not (is_open and found):
            continue
        items = [ref(ctx, links, ItemRef(plugin.name, kind, data.name)) for data in found]
        groups.append(TreeGroup(f"{kind.capitalize()}s", items))
    hooks = ctx.hook_counts.get(plugin.name, 0)
    return TreePlugin(
        ref=plugin_ref(links, plugin),
        path=ctx.pages.plugin(plugin.name),
        open=is_open,
        has_items=hooks > 0 or any(found for _, found in plugin.by_kind()),
        groups=groups,
        hooks=hooks,
    )


def _repository(ctx: SiteContext) -> Source | None:
    model = ctx.model
    if not model.repository:
        return None
    root = Plugin("", "", None, None, "", model.repository, False, True, None, None, None)
    return Source(github_url(root, ""), model.repository)
