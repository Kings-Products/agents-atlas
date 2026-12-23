"""Finds which skills and agents refer to which, and which of those references are calls.

A relation goes from a skill or agent to another one. The one that refers is called the source and
the one referred to, the target.

A **mention** is the target's name in a line of the source's body:

- as a whole inline code span (`` `name` ``, `` `/name` ``), or qualified (`plugin:name`, `/name`);
- in prose outside code, when the name has a hyphen or a colon, or is followed by "skill" or
  "agent".

A name inside a longer word, path or command does not count. `plugin` is the name in the plugin's
manifest, and a target of another plugin is only recognised qualified, as `plugin:name`.

A relation is a **call** when either of these holds, and a mention otherwise:

1. The target's description declares the source as its caller: "Called by the X skill", "used by
   X and Y", "Called by every ... skill" (then every skill that mentions it), or, for an agent,
   "for the X skill". The names are read up to the end of that clause.
2. The target is an agent and a paragraph of the source, outside code blocks, hands work to it:

   - call, run, spawn, launch, start, invoke, dispatch, delegate to or hand (off) to, then
     optionally a determiner ("the", "a", "two", "each", "the plugin's"), then the name;
   - with, through, via or using, then "a", "an" or "one", then the name in a code span; "the"
     works too when "agent" or "subagent" follows the name;
   - "use the X agent".

   The name is in a code span, qualified, holds a hyphen or a colon, or is followed by "agent".

A verb inside a code span is quoted text and hands nothing over. Neither does one when a negation
("never", "not", "cannot", "avoid", "rather than", ...) comes before it in the same clause, commas
included, and a line that says another skill does the calling ("the X skill calls ...") is not a
call of this one.

Skills name each other to route, to compare and to say where they come from, so a verb in the body
never makes a skill the target of a call.

The evidence of a relation is one line: a handing line before others, and a line inside a numbered
step before others. Its step is the numbered `##` section that holds the line. A call known only
from the target's description points at that description and has no step.
"""

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property

from . import _markdown
from ._plugin import Document
from .model import ItemKind, ItemRef, Relation, RelationKind, Step

_EXCERPT = 200
_APOSTROPHE = "\u2019"
_DECLARED = re.compile(
    r"\b(?:called|used) (?:only )?by\s+(.+?)"
    r"(?=[.;—]|\s(?:after|before|once|when|with|to|for|on|in)\s|$)",
    re.IGNORECASE,
)
_DECLARED_FOR = re.compile(r"\bfor the\s+`?([\w:-]+)`?\s+skill\b", re.IGNORECASE)
_EVERY = re.compile(r"\b(?:every|any|all)\b", re.IGNORECASE)
_SKILL_WORD = re.compile(r"\bskills?\b", re.IGNORECASE)
_NEGATION = re.compile(
    r"\b(?:never|not|no|cannot|without|avoid|instead of|rather than|\w+n't)\b", re.IGNORECASE
)
_BOUNDARY = re.compile(r"[.;:!?](?=\s|$)|[,|()—]")
_SEGMENT = re.compile(r",|\bbut\b")
_OTHER_SKILL = re.compile(
    r"\bthe\s+`?(?:[\w-]+:)?([\w-]+)`?\s+skill\s+(?:(?:also|then|already)\s+)?$", re.IGNORECASE
)
_NUMBERS = "one|two|three|four|five|six|seven|eight|nine|ten|\\d+"
_DETERMINER = rf"(?:(?:the plugin's|plugin's|its|the|a|an|each|another|several|{_NUMBERS})\s+)?"
_VERB = (
    r"\b(?:calls?|runs?|spawns?|launch(?:es)?|starts?|invokes?|dispatch(?:es|ing)?|delegates? to|"
    r"hands?(?: (?:[^.;|]|\.(?=\S)){0,40}?)?(?: off| over)? to)\s+"
)
_BLOCK_START = re.compile(r"\s*(?:[-*+]\s|\d+\.\s|\|)")


@dataclass(frozen=True, slots=True)
class _Block:
    """A paragraph, list item or table row, joined into one text."""

    text: str
    starts: tuple[int, ...]
    """Offset of each line in `text`."""
    lines: tuple[_markdown.Line, ...]
    boundaries: tuple[int, ...]
    negations: tuple[int, ...]
    ticks: tuple[int, ...]
    """Offsets of the backticks."""

    def line_at(self, offset: int) -> _markdown.Line:
        return self.lines[bisect_right(self.starts, offset) - 1]

    def clause_start(self, offset: int) -> int:
        index = bisect_left(self.boundaries, offset)
        return self.boundaries[index - 1] + 1 if index else 0

    def quoted(self, offset: int) -> bool:
        """Whether `offset` is inside a code span: text to type or say, not an instruction."""
        return bisect_left(self.ticks, offset) % 2 == 1

    def negated(self, offset: int) -> bool:
        """Whether a negation comes before `offset` in its clause."""
        index = bisect_left(self.negations, self.clause_start(offset))
        return index < len(self.negations) and self.negations[index] < offset


class _Source:
    """What the search reads of one document, worked out once."""

    def __init__(self, document: Document) -> None:
        self.document = document
        self.ref = document.ref
        self.description = " ".join(document.description.split()).replace(_APOSTROPHE, "'")

    @cached_property
    def text(self) -> str:
        return "\n".join([self.description, *(line.text for line in self.document.lines)])

    @cached_property
    def bare_lines(self) -> list[str]:
        """Each line without its code spans."""
        return [re.sub(r"`[^`]*`", " ", line.text) for line in self.document.lines]

    @cached_property
    def steps(self) -> dict[int, Step | None]:
        return _markdown.steps_by_line(self.document.lines)

    @cached_property
    def blocks(self) -> list[_Block]:
        return [_block(lines) for lines in _paragraphs(self.document.lines)]


def find_relations(documents: list[Document]) -> list[Relation]:
    """List the relations among the documents, sorted by source, target."""
    sources = [_Source(document) for document in documents]
    relations = []
    for source in sources:
        for target in sources:
            if source.ref == target.ref:
                continue
            relation = _relation(source, target)
            if relation:
                relations.append(relation)
    return sorted(relations, key=lambda item: (_key(item.source), _key(item.target)))


def _key(ref: ItemRef) -> tuple[str, str, str]:
    return ref.plugin, ref.name, ref.kind


def _relation(source: _Source, target: _Source) -> Relation | None:
    local = source.ref.plugin == target.ref.plugin
    name = target.ref.name
    # Cheap tests first: most pairs share no name, and the patterns cost much more.
    if not local and f"{target.document.namespace}:{name}" not in source.text:
        return None
    if name not in source.text and source.ref.name not in target.description:
        return None
    mentions = list(_mentions(source, target, local))
    handing = list(_handing(source, target, local))
    clause = _declaration(source, target, bool(mentions))
    if not (mentions or handing or clause):
        return None
    kind = RelationKind.CALLS if handing or clause else RelationKind.MENTIONS
    if not (mentions or handing):
        return Relation(
            source.ref,
            target.ref,
            kind,
            target.document.path,
            target.document.description_line,
            clause[:_EXCERPT],
        )
    line = min(
        handing or mentions,
        key=lambda item: (source.steps[item.number] is None, item.number),
    )
    return Relation(
        source.ref,
        target.ref,
        kind,
        source.document.path,
        line.number,
        line.text.strip()[:_EXCERPT],
        source.steps[line.number],
    )


def _mentions(source: _Source, target: _Source, local: bool) -> Iterator[_markdown.Line]:
    """Yield the body lines of `source` that mention `target`."""
    name = re.escape(target.ref.name)
    plugin = re.escape(target.document.namespace)
    span = re.compile(rf"`/?(?:{plugin}:)?{name}`" if local else rf"`/?{plugin}:{name}`")
    patterns = [re.compile(rf"(?<![\w:/.-])/?{plugin}:{name}(?![\w-])")]
    prose = None
    if local:
        patterns.append(re.compile(rf"(?<![\w:/.-])/{name}(?![\w/-])"))
        word = rf"(?<![\w:/.-]){name}(?![\w/-]|\.\w)"
        if not _distinctive(target.ref.name):
            word += r"(?=\s+(?:skill|agent)\b)"
        prose = re.compile(word)
    for line, bare in zip(source.document.lines, source.bare_lines, strict=True):
        if target.ref.name not in line.text:
            continue
        if (
            span.search(line.text)
            or any(pattern.search(line.text) for pattern in patterns)
            or (prose and not line.fenced and prose.search(bare))
        ):
            yield line


def _distinctive(name: str) -> bool:
    """Whether a name cannot be read as an ordinary word."""
    return "-" in name or ":" in name


def _handing(source: _Source, target: _Source, local: bool) -> Iterator[_markdown.Line]:
    """Yield the lines where `source` hands work to the agent `target`."""
    if target.ref.kind is not ItemKind.AGENT or target.ref.name not in source.text:
        return
    patterns = _handing_patterns(target.ref.name, target.document.namespace, local)
    for block in source.blocks:
        if target.ref.name not in block.text:
            continue
        for pattern in patterns:
            for found in pattern.finditer(block.text):
                start = found.start()
                if (
                    block.quoted(start)
                    or block.negated(start)
                    or _by_another_skill(block, start, source.ref)
                ):
                    continue
                yield block.line_at(found.start("name"))


def _handing_patterns(name: str, namespace: str, local: bool) -> list[re.Pattern[str]]:
    # A bare single word, such as "reader", must be followed by "agent" to count.
    needs_agent = local and not _distinctive(name)
    name, plugin = re.escape(name), re.escape(namespace)
    prefix = rf"(?:{plugin}:)?" if local else rf"{plugin}:"
    code = rf"`/?{prefix}{name}`"
    word = rf"(?<![\w:/.`-]){prefix}{name}(?![\w/`-]|\.\w)"
    agent = r"(?=\s+(?:sub)?agents?\b)"
    if needs_agent:
        word += agent
    any_form = rf"(?P<name>{code}|{word})"
    joined = r"\b(?:with|through|via|using)\s+"
    return [
        re.compile(pattern, re.IGNORECASE)
        for pattern in (
            _VERB + _DETERMINER + any_form,
            rf"{joined}(?:a|an|one)\s+(?P<name>{code})",
            rf"{joined}the\s+(?P<name>{code}){agent}",
            rf"\buses?\s+(?:the\s+)?{any_form}{agent}",
        )
    ]


def _by_another_skill(block: _Block, start: int, source: ItemRef) -> bool:
    """Whether the words before a verb make another skill its subject."""
    before = block.text[max(block.clause_start(start), start - 100) : start]
    found = _OTHER_SKILL.search(before)
    return bool(found) and found[1].lower() not in (source.name.lower(), "this")


def _paragraphs(body: list[_markdown.Line]) -> Iterator[list[_markdown.Line]]:
    """Split the lines outside code blocks into paragraphs, list items, table rows and headings."""
    paragraph: list[_markdown.Line] = []
    for line in body:
        heading = _markdown.heading(line)
        ends = line.fenced or not line.text.strip()
        if paragraph and (ends or heading or _BLOCK_START.match(line.text)):
            yield paragraph
            paragraph = []
        if heading:
            yield [line]
        elif not ends:
            paragraph.append(line)
    if paragraph:
        yield paragraph


def _block(lines: list[_markdown.Line]) -> _Block:
    texts = [line.text.strip().replace("**", "").replace(_APOSTROPHE, "'") for line in lines]
    starts, offset = [], 0
    for text in texts:
        starts.append(offset)
        offset += len(text) + 1
    joined = " ".join(texts)
    return _Block(
        joined,
        tuple(starts),
        tuple(lines),
        tuple(found.start() for found in _BOUNDARY.finditer(joined)),
        tuple(found.start() for found in _NEGATION.finditer(joined)),
        tuple(found.start() for found in re.finditer("`", joined)),
    )


def _declaration(source: _Source, target: _Source, mentioned: bool) -> str:
    """Return the clause of the target's description that names `source` as a caller, or ''."""
    text = target.description
    name = re.compile(
        rf"(?<![\w:-])(?:{re.escape(source.document.namespace)}:)?"
        rf"{re.escape(source.ref.name)}(?![\w-])"
    )
    boundaries = [found.start() for found in _BOUNDARY.finditer(text)]

    def negated_before(offset: int) -> bool:
        index = bisect_left(boundaries, offset)
        start = boundaries[index - 1] + 1 if index else 0
        return bool(_NEGATION.search(text, start, offset))

    for found in _DECLARED.finditer(text):
        if negated_before(found.start()):
            continue
        for segment in _SEGMENT.split(found[1]):
            named = name.search(segment)
            if named and not _NEGATION.search(segment, 0, named.start()):
                return found[0]
        every = _EVERY.search(found[1])
        if (
            mentioned
            and source.ref.kind is ItemKind.SKILL
            and every
            and _SKILL_WORD.search(found[1], every.end())
        ):
            return found[0]
    if target.ref.kind is ItemKind.AGENT and source.ref.kind is ItemKind.SKILL:
        for found in _DECLARED_FOR.finditer(text):
            if name.fullmatch(found[1]) and not negated_before(found.start()):
                return found[0]
    return ""
