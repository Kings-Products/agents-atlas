"""Markdown of a repository rendered as HTML that is safe to publish.

The text may come from someone else. Raw HTML is shown as text, a link is kept only for the web,
email, the pages of this site and the files of the repository, and no image is ever loaded.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from itertools import islice
from urllib.parse import unquote

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml
from markdown_it.token import Token
from markupsafe import Markup

_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.IGNORECASE)
_WEB = re.compile(r"(https?://|mailto:)", re.IGNORECASE)
_CHECK = "\u00d7"
_NOT_SLUG = re.compile(r"[^\w\s-]")
_NOTE = re.compile(r"^\[!(\w+)\]\s*")
_TASK = re.compile(r"^\[([ xX])\] +")


@dataclass(frozen=True, slots=True)
class Link:
    """Where a link or a code span goes."""

    href: str
    css: str = ""
    """Classes of the anchor."""
    html: Markup | None = None
    """Replaces the whole code span, anchor included."""


@dataclass(frozen=True, slots=True)
class Heading:
    """A heading that got an id, for the index of the page."""

    level: int
    """Relative to the highest level of the text, from 1."""
    title: str
    ident: str


@dataclass(frozen=True, slots=True)
class Rendered:
    """A whole text as HTML."""

    html: Markup
    toc: tuple[Heading, ...] = ()


@dataclass(frozen=True, slots=True)
class Resolver:
    """How one text reaches the rest of the site.

    Attributes:
        link: Turns a relative link into a target; None leaves only its label.
        code: Turns a code span that names something into a link; None leaves it as code.
    """

    link: Callable[[str], str | None] = lambda href: None
    code: Callable[[str], Link | None] = lambda text: None


def render_blocks(
    text: str, resolver: Resolver, id_prefix: str = "", top_level: int = 3
) -> Rendered:
    """Render a text of several blocks.

    Args:
        text: The Markdown.
        resolver: Where its links and code spans go.
        id_prefix: Gives headings the ids `<prefix><slug>`; empty gives them none.
        top_level: The HTML level of the highest heading of the text.
    """
    parser = _parser()
    tokens = parser.parse(text)
    headings = _headings(tokens, id_prefix, top_level)
    anchors = {heading.ident for heading in headings}
    _walk(tokens, resolver, anchors, id_prefix)
    html = parser.renderer.render(tokens, parser.options, {})
    return Rendered(Markup(html), _index(headings))


def render_inline(text: str, resolver: Resolver | None = None, links: bool = True) -> Markup:
    """Render one line or paragraph, without the paragraph around it.

    Args:
        text: The Markdown.
        resolver: Where its links and code spans go.
        links: Off inside something that is already a link: every link is left as its label.
    """
    parser = _parser()
    tokens = parser.parseInline(text)
    _walk(tokens, resolver if resolver and links else Resolver(), set(), "", links)
    return Markup(parser.renderer.render(tokens, parser.options, {}))


def heading_ids(text: str, id_prefix: str) -> frozenset[str]:
    """The ids `render_blocks` gives the headings of a text."""
    return frozenset(h.ident for h in _headings(_parser().parse(text), id_prefix, 3))


def _parser() -> MarkdownIt:
    parser = MarkdownIt("commonmark", {"html": False}).enable("table")
    rules = parser.renderer.rules
    rules["code_inline"] = _code_inline
    rules["fence"] = _code_block
    rules["code_block"] = _code_block
    return parser


def _code_inline(tokens: list[Token], index: int, *_: object) -> str:
    token = tokens[index]
    plain = f"<code>{escapeHtml(token.content)}</code>"
    link: Link | None = token.meta.get("link")
    if not link:
        return plain
    if link.html is not None:
        return str(link.html)
    css = f' class="{link.css}"' if link.css else ""
    return f'<a href="{escapeHtml(link.href)}"{css}>{plain}</a>'


def _code_block(tokens: list[Token], index: int, *_: object) -> str:
    token = tokens[index]
    words = token.info.split()
    language = f' data-lang="{escapeHtml(words[0])}"' if words else ""
    return (
        f'<div class="code"{language}><pre tabindex="0"><code>'
        f"{escapeHtml(token.content.removesuffix(chr(10)))}</code></pre>"
        '<button type="button" class="btn copy-code" data-copy-code>Copy</button></div>\n'
    )


def _headings(tokens: list[Token], id_prefix: str, top_level: int) -> list[Heading]:
    """Give each heading its HTML level, classes and id."""
    opens = [n for n, token in enumerate(tokens) if token.type == "heading_open"]
    if not opens:
        return []
    highest = min(int(tokens[n].tag[1]) for n in opens)
    taken: set[str] = set()
    repeats: dict[str, int] = {}
    found = []
    for n in opens:
        level = int(tokens[n].tag[1])
        close = next(m for m in range(n, len(tokens)) if tokens[m].type == "heading_close")
        tag = f"h{min(6, level - highest + top_level)}"
        tokens[n].attrSet("class", f"md-h md-h{level}")
        tokens[n].tag = tokens[close].tag = tag
        if not id_prefix:
            continue
        title = "".join(
            child.content
            for child in tokens[n + 1].children or []
            if child.type in ("text", "code_inline")
        )
        slug = re.sub(r"\s", "-", _NOT_SLUG.sub("", title.lower()).strip())
        base = f"{id_prefix}{slug}"
        number = repeats.get(base, 0)
        ident = f"{base}-{number}" if number else base
        while ident in taken:
            number += 1
            ident = f"{base}-{number}"
        repeats[base] = number
        taken.add(ident)
        tokens[n].attrSet("id", ident)
        found.append(Heading(level, title, ident))
    return found


def _index(headings: list[Heading]) -> tuple[Heading, ...]:
    """Keep the two highest levels, leaving out a single title above everything."""
    if not headings:
        return ()
    highest = min(heading.level for heading in headings)
    deepest = 3 if highest == 1 else highest + 1
    kept = [
        Heading(h.level - highest + 1, h.title, h.ident) for h in headings if h.level <= deepest
    ]
    if highest == 1 and sum(h.level == 1 for h in kept) == 1:
        kept = [Heading(h.level - 1, h.title, h.ident) for h in kept if h.level > 1]
    return tuple(kept)


def _walk(
    tokens: list[Token],
    resolver: Resolver,
    anchors: set[str],
    id_prefix: str,
    links: bool = True,
) -> None:
    """Apply the rules of links, images, tables, notes and task lists to a parsed text."""
    for position, token in enumerate(tokens):
        if token.type == "table_open":
            columns = _columns(tokens, position)
            token.type, token.tag, token.nesting = "html_block", "", 0
            token.content = f'<div class="table-wrap cols-{columns}" tabindex="0"><table>\n'
        elif token.type == "table_close":
            token.type, token.tag, token.nesting = "html_block", "", 0
            token.content = "</table></div>\n"
        elif token.type == "th_open":
            token.attrSet("scope", "col")
        elif token.type == "blockquote_open":
            _note(tokens, position)
        elif token.type == "list_item_open":
            _task(tokens, position)
        elif token.type == "inline":
            token.children = _inline(token.children or [], resolver, anchors, id_prefix, links)


def _inline(
    children: list[Token],
    resolver: Resolver,
    anchors: set[str],
    id_prefix: str,
    links: bool,
) -> list[Token]:
    kept: list[Token] = []
    open_links: list[bool] = []
    for child in children:
        if not links and child.type in ("link_open", "link_close"):
            continue
        if child.type == "link_open":
            href = _href(str(child.attrGet("href") or ""), resolver, anchors, id_prefix)
            open_links.append(href is not None)
            if href is None:
                continue
            child.attrs = {"href": href}
        elif child.type == "link_close":
            if not open_links.pop():
                continue
        elif child.type == "image":
            kept.extend(_image(child, inside_link=not links or any(open_links)))
            continue
        elif child.type == "code_inline" and not any(open_links):
            child.meta = {"link": resolver.code(child.content)}
        kept.append(child)
    return kept


def _href(href: str, resolver: Resolver, anchors: set[str], id_prefix: str) -> str | None:
    """The address a link may have, or None to leave only its label."""
    if _SCHEME.match(href):
        return href if _WEB.match(href) else None
    if href.startswith("#"):
        ident = id_prefix + unquote(href[1:])
        return f"#{ident}" if ident in anchors else None
    if href.startswith(("/", "\\")):
        return None
    return resolver.link(href)


def _image(token: Token, inside_link: bool) -> list[Token]:
    """An image as its text, linked to its address when that is on the web."""
    source = str(token.attrGet("src") or "")
    label = Token("text", "", 0, content=token.content or "Image")
    if inside_link or not _WEB.match(source):
        return [label]
    opening = Token("link_open", "a", 1, attrs={"href": source})
    return [opening, label, Token("link_close", "a", -1)]


def _columns(tokens: list[Token], start: int) -> int:
    count = 0
    for token in islice(tokens, start, None):
        if token.type == "th_open":
            count += 1
        elif token.type == "thead_close":
            break
    return count


def _first_inline(tokens: list[Token], start: int) -> Token | None:
    """The text that opens a block that starts at `start`."""
    after = tokens[start + 1 : start + 3]
    if len(after) == 2 and after[0].type == "paragraph_open" and after[1].children:
        return after[1]
    return None


def _note(tokens: list[Token], start: int) -> None:
    """Show the `[!NOTE]` that opens a quote as its label."""
    inline = _first_inline(tokens, start)
    found = inline and _NOTE.match(inline.children[0].content)
    if not found:
        return
    first = inline.children[0]
    first.content = first.content[found.end() :]
    label = Token("html_inline", "", 0)
    label.content = f'<strong class="quote-label">{found[1].capitalize()}</strong> '
    inline.children.insert(0, label)


def _task(tokens: list[Token], start: int) -> None:
    """Draw the box of a `[ ]` or `[x]` list item."""
    inline = _first_inline(tokens, start)
    found = inline and _TASK.match(inline.children[0].content)
    if not found:
        return
    first = inline.children[0]
    first.content = first.content[found.end() :]
    box = Token("html_inline", "", 0)
    box.content = f"{_box(found[1])} "
    inline.children.insert(0, box)
    tokens[start].attrSet("class", "task")


def _box(mark: str) -> str:
    done = mark != " "
    return (
        f'<span class="box" role="img" aria-label="{"Done" if done else "To do"}">'
        f"{_CHECK if done else ''}</span>"
    )


def split_task(text: str) -> tuple[Markup | None, str]:
    """The box of an entry that starts with `[ ]` or `[x]`, and the entry without that mark."""
    found = _TASK.match(text)
    if not found:
        return None, text
    return Markup(_box(found[1])), text[found.end() :]
