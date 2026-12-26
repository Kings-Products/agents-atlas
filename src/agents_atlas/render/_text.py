"""The Markdown of an item, a plugin or an eval rendered with the links of one page."""

import posixpath
import re
from urllib.parse import quote, unquote

from markupsafe import Markup

from ..model import Command, Plugin, PluginKind, Skill
from . import _markdown, _rewrite
from ._context import Item, SiteContext
from ._links import PageLinks, github_url
from ._markdown import Link, Resolver, split_task
from ._views import Source

TEXT_PREFIX = "text-"
"""Prefix of the heading ids of the instructions, so they never equal an id of the page."""


class Texts:
    """Renders the texts written in the files of one plugin, as seen from one page."""

    def __init__(
        self,
        ctx: SiteContext,
        links: PageLinks,
        plugin: Plugin,
        item: Item | None = None,
    ) -> None:
        self.ctx = ctx
        self.links = links
        self.plugin = plugin
        self.item = item
        self._by_source = ctx.sources_near(plugin)

    def resolver(self, icons: bool = True) -> Resolver:
        """How the text of the item reaches the site.

        Args:
            icons: Whether a code span that names an item is shown as its icon and name. Off
                where the text must stay as written in the file.
        """
        return Resolver(link=self._link, code=self._named if icons else self._as_written)

    def inline(self, text: str, icons: bool = True, links: bool = True) -> Markup:
        """One line or paragraph."""
        return _markdown.render_inline(text, self.resolver(icons), links=links)

    def blocks(self, text: str, icons: bool = True) -> Markup:
        """A text of several blocks, with no heading ids."""
        return _markdown.render_blocks(text, self.resolver(icons)).html

    def instructions(self, text: str) -> _markdown.Rendered:
        """The body of the file, with its headings indexed."""
        return _markdown.render_blocks(text, self.resolver(icons=False), id_prefix=TEXT_PREFIX)

    def _folder(self) -> str:
        return self.item.folder if self.item else self.plugin.folder or ""

    def _link(self, href: str) -> str | None:
        """A relative link: the page of the item it points at, else the file on GitHub."""
        path, _, fragment = href.partition("#")
        if not path:
            return None
        full = posixpath.normpath(posixpath.join(self._folder(), unquote(path.split("?")[0])))
        if full == ".." or full.startswith("../"):
            return None
        full = "" if full == "." else full
        target = self._by_source.get(full) or self._by_source.get(posixpath.join(full, "SKILL.md"))
        if target:
            page = self.links.item(target)
            ident = TEXT_PREFIX + unquote(fragment)
            return f"{page}#{ident}" if fragment and ident in self._ids(target) else page
        url = github_url(self.plugin, full, folder=path.endswith("/"))
        if url and fragment:
            url += f"#{quote(unquote(fragment))}"
        return url

    def _ids(self, target) -> frozenset[str]:
        if target not in self.ctx.heading_cache:
            body = self.ctx.items[target].data.body
            self.ctx.heading_cache[target] = _markdown.heading_ids(body, TEXT_PREFIX)
        return self.ctx.heading_cache[target]

    def _named(self, text: str) -> Link | None:
        return self._code(text, icons=True)

    def _as_written(self, text: str) -> Link | None:
        return self._code(text, icons=False)

    def _code(self, text: str, icons: bool) -> Link | None:
        """What a code span names: an item, a plugin, a command or a file of the skill."""
        target = self.ctx.lookup(text, self.plugin)
        if target and (not self.item or target != self.item.ref):
            href = self.links.item(target)
            html = _inline_ref(str(target.kind), target.name, href) if icons else None
            return Link(href, html=html)
        # A folder's name is often a plain word, such as `skills`, so code never names one.
        if any(
            text == other.name and other.kind is PluginKind.PLUGIN
            for other in self.ctx.model.plugins
            if other != self.plugin
        ):
            href = self.links.plugin(text)
            return Link(href, html=_inline_ref("plugin", text, href) if icons else None)
        command = self._command(text)
        if command:
            return Link(command.url, html=_command_link(command, text))
        data = self.item.data if self.item else None
        if isinstance(data, Skill) and text in data.files:
            url = github_url(self.plugin, posixpath.join(self._folder(), text))
            return Link(url) if url else None
        return None

    def _command(self, text: str) -> Command | None:
        """The command of another repository that a code span runs, the longest name first."""
        hit = max(
            (name for name in self.ctx.scripts if text == name or text.startswith(f"{name} ")),
            key=len,
            default=None,
        )
        return self.ctx.scripts[hit][0][1] if hit else None

    def excerpt(self, line: str) -> Markup:
        """A line of a file quoted as evidence, without the marks of its block."""
        text = line.strip()
        if text.startswith("|"):
            text = " · ".join(cell.strip() for cell in text.strip("|").split("|") if cell.strip())
        else:
            text = re.sub(r"^(#+|>|[-*]|\d+\.)\s+", "", text)
        text = text.replace("**", "")
        if text.count("`") % 2:
            text = text.replace("`", "")
        end = "" if re.search(r"[.!?|:]$", line.strip()) else "…"
        return self.inline(text, links=False) + end

    def plain(self, text: str) -> Markup:
        """A text that is not Markdown."""
        return Markup.escape(text)

    def task(self, entry: str) -> tuple[Markup | None, str]:
        """The box of a task list entry, and the entry without it."""
        return split_task(entry)

    def phrase(self, template: str, *parts: str) -> Markup:
        """Words of the site, with `{}` for each part that was already rendered."""
        return Markup(template).format(*parts)

    def code(self, text: str) -> Markup:
        """A code span."""
        return Markup("<code>{}</code>").format(text)

    def paragraph(self, content: str, verdict: str | None = None) -> Markup:
        """A paragraph; one that opens with a verdict, `PASS` or `FAIL`, shows it first."""
        if not verdict:
            return Markup("<p>{}</p>").format(content)
        return Markup('<p class="{}"><strong>{}</strong> {}</p>').format(
            verdict.lower(), verdict, content
        )

    def entries(self, entries: list[str], ordered: bool = False) -> Markup:
        """A list."""
        items = Markup("").join(Markup("<li>{}</li>").format(entry) for entry in entries)
        wrapper = "<ol>{}</ol>" if ordered else "<ul>{}</ul>"
        return Markup(wrapper).format(items)


class MarkdownTexts(Texts):
    """The same texts for the Markdown copy of a page: every method gives Markdown."""

    def inline(self, text: str, icons: bool = True, links: bool = True) -> str:
        """One line or paragraph."""
        return _rewrite.inline(text, self.resolver(icons), links=links)

    def blocks(self, text: str, icons: bool = True) -> str:
        """A text of several blocks."""
        return _rewrite.blocks(text, self.resolver(icons))

    def instructions(self, text: str) -> _markdown.Rendered:
        """The body of the file; a Markdown page has no index of its headings."""
        return _markdown.Rendered(_rewrite.blocks(text, self.resolver(icons=False)))

    def plain(self, text: str) -> str:
        """A text that is not Markdown."""
        return _rewrite.paragraph(text)

    def task(self, entry: str) -> tuple[str | None, str]:
        """The box of a task list entry, and the entry without it."""
        box, rest = split_task(entry)
        return (entry[: len(entry) - len(rest)].strip() if box else None), rest

    def phrase(self, template: str, *parts: str) -> str:
        """Words of the site, with `{}` for each part that was already rendered."""
        return template.format(*parts)

    def code(self, text: str) -> str:
        """A code span."""
        return _rewrite.code(text)

    def paragraph(self, content: str, verdict: str | None = None) -> str:
        """A paragraph, with the blank line that ends it."""
        return f"**{verdict}** {content}\n\n" if verdict else f"{content}\n\n"

    def entries(self, entries: list[str], ordered: bool = False) -> str:
        """A list, with the blank line that ends it."""
        rows = (
            _rewrite.item(f"{number}. " if ordered else "- ", entry)
            for number, entry in enumerate(entries, 1)
        )
        return "\n".join(rows) + "\n\n"

    def _ids(self, target) -> frozenset[str]:
        # A Markdown page has no ids to point at.
        return frozenset()


def texts_for(
    ctx: SiteContext, links: PageLinks, plugin: Plugin, item: Item | None = None
) -> Texts:
    """The renderer of the texts of a plugin for the page of `links`."""
    kind = MarkdownTexts if links.markdown else Texts
    return kind(ctx, links, plugin, item)


def summary_of(links: PageLinks, text: str) -> Markup | str:
    """A summary as a list shows it: its code as written and no link."""
    if links.markdown:
        return _rewrite.inline(text, links=False)
    return _markdown.render_inline(text, links=False)


def _inline_ref(kind: str, name: str, href: str) -> Markup:
    return Markup(
        '<a class="ref {kind} inline" href="{href}"><svg class="i i-{kind}" aria-hidden="true">'
        '<use href="#i-{kind}"/></svg><span>{name}</span></a>'
    ).format(kind=kind, href=href, name=name)


def _command_link(command: Command, text: str) -> Markup:
    return Markup(
        '<a class="cmd" href="{url}" title="{repository}"><code>{text}</code>'
        '<svg class="i i-out" aria-hidden="true"><use href="#i-out"/></svg></a>'
    ).format(url=command.url, repository=command.repository, text=text)


def source_of(plugin: Plugin) -> Source | None:
    """The repository of a plugin that lives elsewhere, or None."""
    if not plugin.external or not plugin.repository:
        return None
    return Source(github_url(plugin, ""), plugin.repository)
