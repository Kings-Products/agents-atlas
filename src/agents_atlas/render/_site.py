"""Writes the whole site: Home, one page per plugin, skill, agent and guide, and the assets."""

import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path

from jinja2 import Environment

from ..model import Model
from . import _llms
from ._assets import resolve_style, write_assets
from ._automations import build_automation_page, build_automations_page
from ._context import SiteContext
from ._environment import create_environment
from ._flow import build_flow_page
from ._guides import build_guide_page, build_guides_page
from ._home import build_home
from ._item import build_item_page
from ._legend import build_icons_page
from ._links import (
    AUTOMATIONS_PATH,
    FLOW_PATH,
    GUIDES_PATH,
    ICONS_PATH,
    INDEX_PATH,
    LLMS_FULL_PATH,
    LLMS_PATH,
    PageLinks,
    markdown_path,
)
from ._markdown import has_diagram
from ._options import SiteOptions
from ._output import prepare_output, publish
from ._plugin_page import build_plugin_page
from ._search import write_search_data
from ._shell import TreeCache, build_shell


class _SiteWriter:
    """Renders pages of one build into a folder."""

    def __init__(self, ctx: SiteContext, output: Path, stylesheets: list[str]) -> None:
        self._ctx = ctx
        self._output = output
        self._stylesheets = stylesheets
        self._env: Environment = create_environment()
        self._trees = TreeCache(ctx, self._env)
        self.written: list[str] = []
        self.texts: dict[str, str] = {}
        """The Markdown of the pages, by the path of the page."""

    def write(
        self,
        links: PageLinks,
        template: str,
        page: object,
        title: str | None,
        description: str,
        open_plugin: str | None = None,
    ) -> None:
        """Render one page at the path of `links`."""
        tree = self._trees.tree(links, open_plugin)
        shell = build_shell(self._ctx, links, self._stylesheets, title, description, tree)
        html = self._env.get_template(template).render(shell=shell, page=page)
        target = self._output / links.here
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8", newline="\n")
        self.written.append(links.here)

    def copy(self, path: str, markdown: Callable, build: Callable, *args: object) -> None:
        """Write the Markdown copy of the page at `path`, unless the site has none.

        Args:
            path: Path of the page.
            markdown: Writes the data of the page as Markdown.
            build: Builds that data from the site, the link builder of the copy and `args`.
            args: What else `build` takes.
        """
        if not self._ctx.options.llms:
            return
        text = markdown(build(self._ctx, self._ctx.links(path, markdown=True), *args))
        self.texts[path] = text
        here = self._ctx.links(path)
        _write_text(self._output / markdown_path(path), _llms.rooted(text, here))


def _write_text(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def build_site(
    model: Model,
    output: Path,
    options: SiteOptions | None = None,
    folder_name: str = "site",
    source_roots: Iterable[Path] = (),
    read_files: Iterable[Path] = (),
) -> list[str]:
    """Generate the site of a model.

    The site is rendered in a temporary folder and only then copied to `output`, so a failure
    leaves an earlier site untouched. A rebuild removes exactly the files its predecessor listed
    in `.agents-atlas.json`; any other file of the folder stays.

    Args:
        model: The read repository.
        output: Folder of the site; created when missing. It must be empty or hold an earlier
            build.
        options: What shapes the site.
        folder_name: Title of the site when the model names no marketplace nor lone plugin.
        source_roots: The repository folders that were read; the output may not be one of them
            or a parent.
        read_files: Other files the build read (config); the output may not contain them.

    Returns:
        The page paths written, relative to `output`, in the order they were rendered.

    Raises:
        OptionsError: The style option names nothing usable, or `output` cannot receive a site.
    """
    options = options or SiteOptions()
    custom_style = resolve_style(options.style)
    roots = list(source_roots)
    inputs = [*read_files, *([custom_style] if custom_style else [])]
    inputs += [root / path for root in roots for path in _source_paths(model)]
    if options.guides:
        shown = [*options.guides.pages, *options.guides.attachments]
        inputs += [options.guides.tree.root / guide.source for guide in shown]
    previous = prepare_output(output, None, inputs)
    for root in roots:
        prepare_output(output, root, inputs)
    ctx = SiteContext.create(model, options, folder_name)
    with tempfile.TemporaryDirectory(prefix="agents-atlas-") as tmp:
        staged = Path(tmp)
        written = _render(ctx, staged, custom_style)
        publish(output, staged, previous)
    return written


def _source_paths(model: Model) -> list[str]:
    """Paths, from the root of their repository, of the files the pages were made from."""
    paths = []
    for plugin in model.plugins:
        paths += [item.source for _, items in plugin.by_kind() for item in items]
        paths += [case.path for case in plugin.evals]
    return paths + [automation.source for automation in model.automations]


def _render(ctx: SiteContext, staged: Path, custom_style: Path | None) -> list[str]:
    """Write the pages and assets into `staged`; return the page paths."""
    (staged / ".nojekyll").write_text("", encoding="utf-8")
    llms = ctx.options.llms
    written_by_hand = [*ctx.documents.pages, *ctx.documents.attachments] if ctx.documents else []
    sheets = write_assets(
        staged,
        custom_style,
        guides=ctx.documents is not None,
        llms=llms,
        diagrams=any(has_diagram(guide.body) for guide in written_by_hand),
        automations=bool(ctx.model.automations),
    )
    writer = _SiteWriter(ctx, staged, sheets)
    write_search_data(ctx, staged)
    links = ctx.links(INDEX_PATH)
    home = build_home(ctx, links)
    writer.write(links, "home.html", home, None, home.lead)
    writer.copy(INDEX_PATH, _llms.home_page, build_home)
    links = ctx.links(FLOW_PATH)
    flow = build_flow_page(ctx, links)
    writer.write(links, "flow.html", flow, "Flow", flow.lead)
    writer.copy(FLOW_PATH, _llms.flow_page, build_flow_page)
    links = ctx.links(ICONS_PATH)
    legend = "Legend of icons, colours and borders."
    writer.write(links, "icons.html", build_icons_page(ctx, links), "Icons", legend)
    for plugin in ctx.model.plugins:
        path = ctx.pages.plugin(plugin.name)
        links = ctx.links(path)
        page = build_plugin_page(ctx, links, plugin)
        writer.write(links, "plugin.html", page, plugin.name, page.lead, plugin.name)
        writer.copy(path, _llms.plugin_page, build_plugin_page, plugin)
    for target, item in ctx.items.items():
        path = ctx.pages.item(target)
        links = ctx.links(path)
        page = build_item_page(ctx, links, target)
        writer.write(links, "item.html", page, target.name, item.data.summary, target.plugin)
        writer.copy(path, _llms.item_page, build_item_page, target)
    if ctx.guides:
        _render_guides(ctx, writer)
    if ctx.model.automations:
        _render_automations(ctx, writer)
    if ctx.images:
        ctx.images.write(staged)
    if llms:
        _write_indexes(ctx, writer, staged)
    return writer.written


def _write_indexes(ctx: SiteContext, writer: _SiteWriter, staged: Path) -> None:
    """Write `llms.txt` and the file of all pages, in the same order."""
    links = ctx.links(LLMS_PATH)
    sections = _llms.index_sections(ctx, ctx.links(LLMS_PATH, markdown=True))
    index = _llms.index_file(ctx, sections)
    _write_text(staged / LLMS_PATH, _llms.rooted(index, links))
    full = _llms.full_file(writer.texts, sections)
    _write_text(staged / LLMS_FULL_PATH, _llms.rooted(full, links))


def _render_automations(ctx: SiteContext, writer: _SiteWriter) -> None:
    links = ctx.links(AUTOMATIONS_PATH)
    index = build_automations_page(ctx, links)
    writer.write(links, "automations.html", index, "Automations", index.lead)
    writer.copy(AUTOMATIONS_PATH, _llms.automations_page, build_automations_page)
    for automation in ctx.model.automations:
        path = ctx.pages.automation(automation.id)
        links = ctx.links(path)
        page = build_automation_page(ctx, links, automation)
        description = automation.description or automation.name
        writer.write(links, "automation.html", page, automation.name, description)
        writer.copy(path, _llms.automation_page, build_automation_page, automation)


def _render_guides(ctx: SiteContext, writer: _SiteWriter) -> None:
    links = ctx.links(GUIDES_PATH)
    home = build_guides_page(ctx, links)
    writer.write(links, "guides.html", home, "Guides", home.lead)
    writer.copy(GUIDES_PATH, _llms.guides_page, build_guides_page)
    for guide in ctx.guides.pages:
        path = ctx.pages.guide(guide.name)
        links = ctx.links(path)
        page = build_guide_page(ctx, links, guide)
        description = ctx.guide_summaries[guide.name] or guide.title
        writer.write(links, "guide.html", page, guide.title, description)
        writer.copy(path, _llms.guide_page, build_guide_page, guide)
