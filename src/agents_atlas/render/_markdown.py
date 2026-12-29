"""Markdown of a repository rendered as HTML that is safe to publish.

The text may come from someone else. Raw HTML is shown as text, a link is kept only for the web,
email, the pages of this site and the files of the repository, and the only images loaded are
those a resolver copies into the site.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from itertools import islice
from urllib.parse import quote, unquote

from markdown_it import MarkdownIt
from markdown_it.common.utils import escapeHtml
from markdown_it.rules_block import StateBlock
from markdown_it.rules_inline import StateInline
from markdown_it.token import Token
from markupsafe import Markup

_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:", re.IGNORECASE)
_WEB = re.compile(r"(https?://|mailto:)", re.IGNORECASE)
_CHECK = "\u00d7"
_NOT_SLUG = re.compile(r"[^\w\s-]")
_NOTE = re.compile(r"^\[!(\w+)\]\s*")
_TASK = re.compile(r"^\[([ xX])\] +")
_WIKI = re.compile(r"\[\[([^\[\]|\n]+)(?:\|([^\[\]\n]+))?\]\]")
_SUMMARY_LENGTH = 140
_TOP = "#content"
"""The element of every page that holds its title."""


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
        image: Turns a relative image source into the address of its copy; None leaves its text.
        wiki: Whether the text is a wiki page: `[[Page]]` and `[[Name|Page]]` are links and
            HTML comments are left out.
        diagrams: Whether a `mermaid` block is marked to be drawn by the script of the site.
    """

    link: Callable[[str], str | None] = lambda href: None
    code: Callable[[str], Link | None] = lambda text: None
    image: Callable[[str], str | None] = lambda source: None
    wiki: bool = False
    diagrams: bool = False


def render_blocks(
    text: str,
    resolver: Resolver,
    id_prefix: str = "",
    top_level: int = 3,
    title: str = "",
    top: str = _TOP,
) -> Rendered:
    """Render a text of several blocks.

    Args:
        text: The Markdown.
        resolver: Where its links and code spans go.
        id_prefix: Gives headings the ids `<prefix><slug>`; empty gives them none.
        top_level: The HTML level of the highest heading of the text.
        title: Heading taken from the top of the text: its anchor stays taken, and a link to it
            goes to the top of the text.
        top: Where that link goes; by default the top of the page.
    """
    parser = _parser(resolver.wiki)
    tokens = parser.parse(text)
    headings = _headings(tokens, id_prefix, top_level, title)
    anchors = {heading.ident: f"#{heading.ident}" for heading in headings}
    if title:
        anchors.setdefault(f"{id_prefix}{heading_slug(title)}", top)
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
    parser = _parser(bool(resolver and resolver.wiki))
    tokens = parser.parseInline(text)
    _walk(tokens, resolver if resolver and links else Resolver(), {}, "", links)
    return Markup(parser.renderer.render(tokens, parser.options, {}))


def parse(text: str, wiki: bool = False) -> list[Token]:
    """The blocks of a text, as the parser of the pages reads them."""
    return _parser(wiki).parse(text)


def parse_inline(text: str, wiki: bool = False) -> list[Token]:
    """One line or paragraph, as the parser of the pages reads it."""
    return _parser(wiki).parseInline(text)


def resolve_inline(children: list[Token], resolver: Resolver, links: bool = True) -> list[Token]:
    """Apply the rules of links, images and code spans; a link to a heading is left as its label."""
    return _inline(children, resolver, {}, "", links)


def heading_ids(text: str, id_prefix: str, wiki: bool = False, title: str = "") -> frozenset[str]:
    """The ids `render_blocks` gives the headings of a text."""
    return frozenset(heading_names(text, id_prefix, wiki, title))


def heading_names(text: str, id_prefix: str, wiki: bool = False, title: str = "") -> dict[str, str]:
    """The text of each heading of a text, by the id `render_blocks` gives it."""
    found = _headings(_parser(wiki).parse(text), id_prefix, 3, title)
    return {heading.ident: heading.title for heading in found}


def has_diagram(text: str) -> bool:
    """Whether a wiki page holds a block that `render_blocks` marks to be drawn."""
    return any(_is_diagram(token) for token in _parser(wiki=True).parse(text))


def _is_diagram(token: Token) -> bool:
    return token.type == "fence" and token.info.split()[:1] == ["mermaid"]


def heading_slug(title: str) -> str:
    """The anchor GitHub gives a heading with this title."""
    return re.sub(r"\s", "-", _NOT_SLUG.sub("", title.lower()).strip())


def heading_titles(text: str, wiki: bool = False) -> list[str]:
    """The headings of a text as plain text, in order."""
    tokens = _parser(wiki).parse(text)
    return [_words(tokens[n + 1]) for n, token in enumerate(tokens) if token.type == "heading_open"]


def plain_text(text: str) -> str:
    """One line of a wiki page as a reader sees it, without marks, entities or images."""
    return " ".join(_words(_parser(wiki=True).parseInline(text)[0]).split())


def heading_text(line: str) -> str:
    """The plain text of a line that is a heading; empty for any other line."""
    tokens = _parser(wiki=True).parse(line)
    if not tokens or tokens[0].type != "heading_open":
        return ""
    return " ".join(_words(tokens[1]).split())


def split_title(text: str) -> tuple[str, str]:
    """The level 1 heading that opens a wiki page, as plain text, and the page without it."""
    text = text.replace("\r", "\n")
    tokens = _parser(wiki=True).parse(text)
    if not tokens or tokens[0].type != "heading_open" or tokens[0].tag != "h1":
        return "", text
    start, end = tokens[0].map
    rows = text.split("\n")
    return " ".join(_words(tokens[1]).split()), "\n".join(rows[:start] + rows[end:])


def first_paragraph(text: str, wiki: bool = False) -> str:
    """The introduction of a text as plain text cut to a short length.

    That is its first paragraph outside lists, quotes and tables, before any heading; empty when
    there is none. A paragraph with no words, such as a row of badges, is passed over.
    """
    tokens = _parser(wiki).parse(text)
    for n, token in enumerate(tokens):
        if token.type == "heading_open" and not token.level:
            break
        if token.type != "paragraph_open" or token.level:
            continue
        found = " ".join(_words(tokens[n + 1]).split())
        if not found:
            continue
        if len(found) <= _SUMMARY_LENGTH:
            return found
        cut = found[:_SUMMARY_LENGTH].rsplit(" ", 1)[0]
        return f"{cut.rstrip(' .,;:—-')}…"
    return ""


def _words(inline: Token) -> str:
    """The text a reader sees in a line or paragraph, images left out."""
    parts = []
    for child in inline.children or []:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
    return "".join(parts)


def _parser(wiki: bool = False) -> MarkdownIt:
    parser = MarkdownIt("commonmark", {"html": False}).enable("table")
    if wiki:
        parser.inline.ruler.before("link", "wiki_link", _wiki_link)
        parser.inline.ruler.before("link", "comment", _comment)
        # Before `html_block`: indented and fenced code are read first, so theirs stay.
        parser.block.ruler.before(
            "html_block",
            "comment",
            _comment_block,
            {"alt": ["paragraph", "reference", "blockquote"]},
        )
    rules = parser.renderer.rules
    rules["code_inline"] = _code_inline
    rules["fence"] = _code_block
    rules["code_block"] = _code_block
    return parser


def _wiki_link(state: StateInline, silent: bool) -> bool:
    """Read `[[Page]]` or `[[Name|Page]]` as a link to the page."""
    found = _WIKI.match(state.src, state.pos, state.posMax)
    if not found:
        return False
    if not silent:
        target = (found[2] or found[1]).strip()
        if not (_WEB.match(target) or target.startswith("#")):
            # Quoted, so that a page name with a colon does not read as a scheme.
            target = quote(target, safe="#/")
        state.push("link_open", "a", 1).attrs = {"href": target}
        state.push("text", "", 0).content = found[1].strip()
        state.push("link_close", "a", -1)
    state.pos = found.end()
    return True


def _comment(state: StateInline, silent: bool) -> bool:
    """Leave out an HTML comment inside a line or paragraph."""
    if not state.src.startswith("<!--", state.pos) or getattr(state, "no_comment_end", False):
        return False
    end = state.src.find("-->", state.pos + 2, state.posMax)
    if end < 0:
        # None further on either: not looking again keeps many open comments linear.
        state.no_comment_end = True
        return False
    state.pos = end + 3
    return True


def _comment_block(state: StateBlock, start: int, end: int, silent: bool) -> bool:
    """Leave out a comment that opens a line, to its end or, left open, to the end of the text."""
    begin = state.bMarks[start] + state.tShift[start]
    if state.is_code_block(start) or not state.src.startswith("<!--", begin):
        return False
    if silent:
        return True
    line, rest = start, ""
    while line < end:
        first = begin + 2 if line == start else state.bMarks[line]
        close = state.src.find("-->", first, state.eMarks[line])
        if close >= 0:
            rest = state.src[close + 3 : state.eMarks[line]].strip()
            break
        line += 1
    state.line = min(line + 1, end)
    if rest:
        state.push("paragraph_open", "p", 1).map = [line, state.line]
        inline = state.push("inline", "", 0)
        inline.content, inline.children, inline.map = rest, [], [line, state.line]
        state.push("paragraph_close", "p", -1)
    return True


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
    if token.meta.get("diagram"):
        language += " data-diagram"
    return (
        f'<div class="code"{language}><pre tabindex="0"><code>'
        f"{escapeHtml(token.content.removesuffix(chr(10)))}</code></pre>"
        '<button type="button" class="btn copy-code" data-copy-code>Copy</button></div>\n'
    )


def _headings(
    tokens: list[Token], id_prefix: str, top_level: int, title: str = ""
) -> list[Heading]:
    """Give each heading its HTML level, classes and id."""
    opens = [n for n, token in enumerate(tokens) if token.type == "heading_open"]
    if not opens:
        return []
    highest = min(int(tokens[n].tag[1]) for n in opens)
    taken = {f"{id_prefix}{heading_slug(title)}"} if title else set()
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
        base = f"{id_prefix}{heading_slug(title)}"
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
    anchors: dict[str, str],
    id_prefix: str,
    links: bool = True,
) -> None:
    """Apply the rules of links, images, tables, notes and task lists to a parsed text."""
    for position, token in enumerate(tokens):
        if resolver.diagrams and _is_diagram(token):
            token.meta = {"diagram": True}
        elif token.type == "table_open":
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
    anchors: dict[str, str],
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
            kept.extend(_image(child, resolver, inside_link=not links or any(open_links)))
            continue
        elif child.type == "code_inline" and not any(open_links):
            child.meta = {"link": resolver.code(child.content)}
        kept.append(child)
    return kept


def _href(href: str, resolver: Resolver, anchors: dict[str, str], id_prefix: str) -> str | None:
    """The address a link may have, or None to leave only its label."""
    if _SCHEME.match(href):
        return href if _WEB.match(href) else None
    if href.startswith("#"):
        ident = id_prefix + unquote(href[1:])
        return anchors.get(ident)
    if href.startswith(("/", "\\")):
        return None
    return resolver.link(href)


def _image(token: Token, resolver: Resolver, inside_link: bool) -> list[Token]:
    """An image as its text, linked to its address when that is on the web.

    A relative one that the resolver copies into the site stays an image.
    """
    source = str(token.attrGet("src") or "")
    if source and not _SCHEME.match(source) and not source.startswith(("/", "\\", "#")):
        copy = resolver.image(source)
        if copy:
            token.attrs = {"src": copy, "alt": "", "loading": "lazy"}
            return [token]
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
