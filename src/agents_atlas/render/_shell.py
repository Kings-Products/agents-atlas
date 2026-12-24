"""The frame of a page: title, assets, sidebar tree and footer."""

from ..model import ItemKind, ItemRef, Plugin
from ._assets import FAVICON, FLOW_JS, SITE_JS
from ._context import SiteContext
from ._format import contents, installable, skill_folders
from ._links import (
    FLOW_PATH,
    GUIDES_DIR,
    GUIDES_PATH,
    ICONS_PATH,
    INDEX_PATH,
    PageLinks,
    github_url,
)
from ._options import PRODUCT_NAME
from ._search import DATA_JS
from ._views import (
    GuideEntry,
    GuideTree,
    Shell,
    Source,
    TreeGroup,
    TreePlugin,
    plugin_ref,
    ref,
)


def build_shell(
    ctx: SiteContext,
    links: PageLinks,
    stylesheets: list[str],
    title: str | None,
    description: str,
    open_plugin: str | None,
) -> Shell:
    """Build the frame of one page.

    Args:
        ctx: The site.
        links: Link builder of the page.
        stylesheets: Names of the sheets in the assets folder.
        title: Name of the page, or None on Home.
        description: For the `description` meta tag.
        open_plugin: Plugin whose items the sidebar shows, if the page is one of its own.
    """
    model = ctx.model
    icon = ctx.options.icon
    count = contents(model.plugins)
    folders = bool(skill_folders(model.plugins))
    label, tree_name = "Plugin", "Plugins"
    if folders:
        has_plugins = bool(installable(model.plugins))
        label = "Contents" if has_plugins else "Skill folders"
        tree_name = "Plugins and skill folders" if has_plugins else "Skill folders"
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
        home=links.to(INDEX_PATH),
        flow=links.to(FLOW_PATH),
        icons=links.to(ICONS_PATH),
        current=links.here,
        tree_label=label,
        tree=[_tree_plugin(ctx, links, plugin, open_plugin) for plugin in model.plugins],
        footer=", ".join(filter(None, [model.marketplace and model.marketplace.name, count])),
        repository=_repository(ctx),
        guides=links.to(GUIDES_PATH) if ctx.guides else None,
        folders=folders,
        kinds=[kind for kind in ItemKind if ctx.of_kind(kind)],
        tree_name=tree_name,
        guide_tree=_guide_tree(ctx, links),
        icon=icon.uri if icon else None,
    )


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


def _tree_plugin(
    ctx: SiteContext, links: PageLinks, plugin: Plugin, open_plugin: str | None
) -> TreePlugin:
    path = ctx.pages.plugin(plugin.name)
    is_open = plugin.name == open_plugin
    groups = []
    for kind, found in ((ItemKind.SKILL, plugin.skills), (ItemKind.AGENT, plugin.agents)):
        if not (is_open and found):
            continue
        refs = [ItemRef(plugin.name, kind, data.name) for data in found]
        items = [(ref(ctx, links, one), ctx.pages.item(one) == links.here) for one in refs]
        groups.append(TreeGroup(f"{kind.capitalize()}s", items))
    return TreePlugin(
        ref=plugin_ref(links, plugin),
        path=path,
        current=path == links.here,
        open=is_open,
        has_items=bool(plugin.skills or plugin.agents),
        groups=groups,
    )


def _repository(ctx: SiteContext) -> Source | None:
    model = ctx.model
    if not model.repository:
        return None
    root = Plugin("", "", None, None, "", model.repository, False, True, None, None, None)
    return Source(github_url(root, ""), model.repository)
