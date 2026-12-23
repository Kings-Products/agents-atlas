"""Reads what the pages need from the Markdown of skills and agents."""

import re
from dataclasses import dataclass

from .model import Step

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*)$")
_STEP = re.compile(r"^(\d+[a-z]?)\.[ \t]+(.+)$")
_BULLET = re.compile(r"^(?:[-*+]|\d+\.)[ \t]+(.*)$")
# Neither quote may hold its own opening mark, so a run of openers is scanned once.
_PHRASE = re.compile(r'"([^"]+)"|“([^“”]+)”')
_LINK = re.compile(r"\[([^\[\]]*)\]\((?:[^()]|\([^()]*\))*\)")
_ABBREVIATIONS = ("e.g.", "i.e.", "etc.", "vs.", "cf.")
_INPUT = re.compile(r"\binputs?\b", re.IGNORECASE)
_OUTPUT = re.compile(r"\b(outputs?|report|returns?)\b", re.IGNORECASE)
_LIMITS = re.compile(r"\b(never|fixed rules|avoid|limits)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Line:
    """One line of a body."""

    number: int
    """Line of the file, counted from 1."""
    text: str
    fenced: bool
    """Whether it is a fence or inside a fenced code block."""


def lines(body: str, first: int = 1) -> list[Line]:
    """Split a body into lines numbered from `first`, marking the fenced code blocks."""
    result = []
    fence = ""
    for number, text in enumerate(body.split("\n"), start=first):
        found = _FENCE.match(text)
        fenced = bool(fence) or bool(found)
        if not fence and found:
            fence = found[1]
        elif fence and found and found[1].startswith(fence) and not text[found.end() :].strip():
            fence = ""
        result.append(Line(number, text, fenced))
    return result


def heading(line: Line) -> tuple[int, str] | None:
    """Return the level and title of a heading line outside code blocks."""
    found = None if line.fenced else _HEADING.match(line.text)
    return (len(found[1]), found[2].rstrip(" \t#")) if found else None


def steps(body_lines: list[Line]) -> list[Step]:
    """List the numbered `##` headings, such as `## 2b. Title`."""
    found = []
    for line in body_lines:
        level, title = heading(line) or (0, "")
        numbered = _STEP.match(title) if level == 2 else None
        if numbered:
            found.append(Step(numbered[1], numbered[2].replace("`", ""), line.number))
    return found


def steps_by_line(body_lines: list[Line]) -> dict[int, Step | None]:
    """Map each line number to the numbered step whose section holds it."""
    by_heading = {step.line: step for step in steps(body_lines)}
    result: dict[int, Step | None] = {}
    current = None
    for line in body_lines:
        level, _ = heading(line) or (0, "")
        if level in (1, 2):
            current = by_heading.get(line.number)
        result[line.number] = current
    return result


def section(body_lines: list[Line], title: re.Pattern[str], steps_too: bool = True) -> list[Line]:
    """Return the lines below the first `##` heading whose title matches, up to the next one.

    Args:
        body_lines: The body.
        title: What the heading must hold.
        steps_too: Whether a numbered step can be the section.
    """
    found: list[Line] = []
    inside = False
    for line in body_lines:
        level, text = heading(line) or (0, "")
        if level in (1, 2):
            if inside:
                break
            wanted = steps_too or not _STEP.match(text)
            inside = level == 2 and wanted and bool(title.search(text))
        elif inside:
            found.append(line)
    return found


def input_section(body_lines: list[Line]) -> list[Line]:
    """Return the section of what an agent receives."""
    return section(body_lines, _INPUT)


def output_section(body_lines: list[Line]) -> list[Line]:
    """Return the section of what an agent gives back."""
    return section(body_lines, _OUTPUT)


def limits_section(body_lines: list[Line]) -> list[Line]:
    """Return the section of what an item never does; a numbered step is not one."""
    return section(body_lines, _LIMITS, steps_too=False)


def section_text(section_lines: list[Line]) -> str:
    """Return a section as written, without the blank lines around it."""
    return "\n".join(line.text for line in section_lines).strip()


def items(section_lines: list[Line]) -> list[str]:
    """List the entries of a section as plain text.

    Bullets when it has any, else the rows of its table (cells joined), else its paragraphs.
    """
    text = [line.text for line in section_lines if not line.fenced]
    return _bullets(text) or _rows(text) or _paragraphs(text)


def phrases(description: str) -> list[str]:
    """List the quoted phrases of a description, once each, in order."""
    joined = " ".join(description.split())
    found = (straight or curly for straight, curly in _PHRASE.findall(joined))
    return list(dict.fromkeys(phrase.strip() for phrase in found if phrase.strip()))


def summary(description: str) -> str:
    """Return the first sentence; a period inside quotes or parentheses does not end it."""
    text = " ".join(description.split())
    depth, quoted = 0, False
    for index, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif char in "(“":
            depth += 1
        elif char in ")”":
            depth -= 1
        elif char in ".!?" and depth <= 0 and not quoted and _ends_sentence(text, index):
            return text[: index + 1]
    return text


def plain(text: str) -> str:
    """Drop bold, code and link markup and join the white space."""
    text = _LINK.sub(r"\1", text)
    return " ".join(re.sub(r"\*\*|`", "", text).split())


def _ends_sentence(text: str, index: int) -> bool:
    """Whether the mark at `index` of a single-spaced text ends a sentence.

    Only looks around the mark, so that a long text is scanned once.
    """
    after = text[index + 1 : index + 3]
    if after and (after[0] != " " or after[1:].islower()):
        return False
    return not text.endswith(_ABBREVIATIONS, 0, index + 1)


def _bullets(text: list[str]) -> list[str]:
    """Read the top-level bullets, each with its indented continuation."""
    found: list[list[str]] = []
    open_bullet = False
    for line in text:
        bullet = _BULLET.match(line)
        if bullet:
            found.append([bullet[1]])
            open_bullet = True
        elif open_bullet and line.startswith((" ", "\t")):
            found[-1].append(line)
        else:
            open_bullet = False
    return [plain(" ".join(parts)) for parts in found]


def _rows(text: list[str]) -> list[str]:
    rows = [line.strip().strip("|") for line in text if line.lstrip().startswith("|")]
    cells = ([cell.strip() for cell in row.split("|")] for row in rows)
    body = [row for row in cells if not all(set(cell) <= set("-: ") for cell in row)]
    return [plain(" — ".join(row)) for row in body[1:]]


def _paragraphs(text: list[str]) -> list[str]:
    blocks = "\n".join(line for line in text if not line.startswith("#")).split("\n\n")
    return [plain(block) for block in blocks if block.strip()]
