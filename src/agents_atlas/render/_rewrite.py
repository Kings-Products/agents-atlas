"""Markdown of a repository written again as Markdown that is safe inside another page.

The text is parsed by the rules of the HTML pages and written out from what was parsed, so it
keeps the links those pages have, its headings stay below the ones of the page around it, a fence
left open is closed, and nothing in it is read as HTML.
"""

import re

from markdown_it.token import Token
from markdown_it.tree import SyntaxTreeNode

from . import _markdown
from ._markdown import Resolver

_SPECIAL = re.compile(r"[\\`*\[\]<]|(?<![^\W_])_|_(?![^\W_])|&(?=#?\w+;)")
_BLOCK_START = re.compile(r"^([#>+\-=|~])", re.MULTILINE)
_NUMBER_START = re.compile(r"^(\d{1,9})([.)])", re.MULTILINE)
_CLOSING_HASHES = re.compile(r"(?<= )(#+)$")
_BACKTICKS = re.compile(r"`+")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_NOTE = re.compile(r"^\\\[!(\w+)\\\]\s*")
_TASK = re.compile(r"^\\\[([ xX])\\\] ")


def blocks(text: str, resolver: Resolver, top_level: int = 3) -> str:
    """A text of several blocks.

    Args:
        text: The Markdown.
        resolver: Where its links and code spans go.
        top_level: The level of the highest heading of the text.
    """
    tokens = _markdown.parse(text, resolver.wiki)
    for token in tokens:
        if token.type == "inline":
            # Written here, as a flat list: as a tree, deep emphasis would exhaust the stack.
            token.content = _spans(_markdown.resolve_inline(token.children or [], resolver))
            token.children = None
    levels = [int(token.tag[1]) for token in tokens if token.type == "heading_open"]
    shift = top_level - min(levels) if levels else 0
    return _joined(SyntaxTreeNode(tokens).children, shift, "\n\n")


def inline(text: str, resolver: Resolver | None = None, links: bool = True) -> str:
    """One line or paragraph, written in one line.

    Args:
        text: The Markdown.
        resolver: Where its links and code spans go.
        links: Off where every link is left as its label.
    """
    resolver = resolver if resolver and links else Resolver()
    tokens = _markdown.parse_inline(text, resolver.wiki)
    written = _spans(_markdown.resolve_inline(tokens[0].children or [], resolver, links))
    return _line_start(written.replace("\\\n", " ").replace("\n", " ").strip())


def plain(text: str) -> str:
    """A text that is not Markdown, in one line that reads as written."""
    return _escape(" ".join(_CONTROL.sub("", text).split()))


def paragraph(text: str) -> str:
    """A text that is not Markdown, as a paragraph of its own."""
    return _line_start(plain(text))


def code(text: str) -> str:
    """A code span, fenced by more backticks than the text holds."""
    text = _CONTROL.sub("", text).replace("\n", " ")
    ticks = "`" * (_longest_run(text) + 1)
    spaced = text.startswith(" ") and text.endswith(" ") and text.strip()
    pad = " " if text.startswith("`") or text.endswith("`") or spaced else ""
    return f"{ticks}{pad}{text}{pad}{ticks}"


def fence(text: str, language: str = "") -> str:
    """A code block whose fence the text cannot close."""
    text = _CONTROL.sub("", text).removesuffix("\n")
    ticks = "`" * max(3, _longest_run(text) + 1)
    return f"{ticks}{language.replace('`', '')}\n{text}\n{ticks}"


def destination(href: str) -> str:
    """An address as written between the parentheses of a link."""
    return href.replace(" ", "%20").replace("(", "%28").replace(")", "%29")


def item(marker: str, text: str) -> str:
    """A list entry; the lines after the first one stay inside it."""
    indent = " " * len(marker)
    rows = text.split("\n")
    rest = [f"{indent}{row}" if row else "" for row in rows[1:]]
    return "\n".join([f"{marker}{rows[0]}".rstrip(), *rest])


def table(head: list[str], rows: list[list[str]]) -> str:
    """A table of cells already written as Markdown."""

    def line(cells: list[str]) -> str:
        escaped = (cell.replace("\\\n", " ").replace("\n", " ") for cell in cells)
        return "| " + " | ".join(cell.replace("|", "\\|") for cell in escaped) + " |"

    return "\n".join([line(head), "|" + "---|" * len(head), *(line(row) for row in rows)])


def _escape(text: str) -> str:
    return _SPECIAL.sub(lambda found: f"\\{found[0]}", text)


def _line_start(text: str) -> str:
    """Keep a line of a paragraph from opening a heading, a list, a quote or a rule."""
    return _NUMBER_START.sub(r"\1\\\2", _BLOCK_START.sub(r"\\\1", text))


def _longest_run(text: str) -> int:
    return max(map(len, _BACKTICKS.findall(text)), default=0)


def _joined(nodes: list[SyntaxTreeNode], shift: int, separator: str) -> str:
    return separator.join(filter(None, (_block(node, shift) for node in nodes)))


def _block(node: SyntaxTreeNode, shift: int) -> str:
    match node.type:
        case "paragraph":
            return _line_start(node.children[0].content)
        case "heading":
            level = max(1, min(6, int(node.tag[1]) + shift))
            title = node.children[0].content
            title = title.replace("\\\n", " ").replace("\n", " ")
            title = _CLOSING_HASHES.sub(r"\\\1", title)
            return f"{'#' * level} {title}"
        case "fence" | "code_block":
            words = node.info.split()
            return fence(node.content, words[0] if words else "")
        case "blockquote":
            return _quote(_joined(node.children, shift, "\n\n"))
        case "bullet_list" | "ordered_list":
            return _list(node, shift)
        case "table":
            return _table(node)
        case "hr":
            # `---` under a line of text would make it a heading.
            return "***"
    return ""


def _quote(text: str) -> str:
    text = _NOTE.sub(lambda found: f"**{found[1].capitalize()}** ", text)
    return "\n".join(f"> {row}".rstrip() for row in text.split("\n"))


def _list(node: SyntaxTreeNode, shift: int) -> str:
    ordered = node.type == "ordered_list"
    start = int(node.attrs.get("start", 1))
    tight = all(
        child.hidden
        for entry in node.children
        for child in entry.children
        if child.type == "paragraph"
    )
    separator = "\n" if tight else "\n\n"
    found = []
    for number, entry in enumerate(node.children, start):
        text = _entry(entry, shift, tight)
        text = _TASK.sub(lambda box: f"[{box[1]}] ", text)
        found.append(item(f"{number}. " if ordered else "- ", text))
    return separator.join(found)


def _entry(node: SyntaxTreeNode, shift: int, tight: bool) -> str:
    """The blocks of one entry of a list."""
    text = ""
    for child in node.children:
        written = _block(child, shift)
        if not written:
            continue
        if text:
            # Only a list whose first line has words and counts from 1 can follow a line of text
            # with no blank line; anything else would be read as more of that text.
            first = written.split("\n", 1)[0]
            follows = tight and child.type.endswith("_list") and first.startswith(("- ", "1. "))
            text += "\n" if follows else "\n\n"
        text += written
    return text


def _table(node: SyntaxTreeNode) -> str:
    rows = [
        [cell.children[0].content if cell.children else "" for cell in row]
        for part in node.children
        for row in (child.children for child in part.children)
    ]
    return table(rows[0], rows[1:])


def _spans(tokens: list[Token]) -> str:
    """The inline tokens of one block, written out."""
    parts: list[str] = []
    hrefs: list[str] = []
    for token in tokens:
        match token.type:
            case "text" | "text_special":
                parts.append(_escape(token.content))
            case "softbreak":
                parts.append("\n")
            case "hardbreak":
                parts.append("\\\n")
            case "code_inline":
                span = code(token.content)
                link = token.meta.get("link")
                parts.append(f"[{span}]({destination(link.href)})" if link else span)
            case "em_open" | "em_close":
                parts.append("*")
            case "strong_open" | "strong_close":
                parts.append("**")
            case "link_open":
                hrefs.append(destination(str(token.attrGet("href"))))
                parts.append("[")
            case "link_close":
                parts.append(f"]({hrefs.pop()})")
            case "image":
                source = destination(str(token.attrGet("src")))
                parts.append(f"![{_escape(token.content)}]({source})")
    return "".join(parts)
