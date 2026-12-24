"""Finds which skills and agents refer to which, and which of those references are calls.

A relation goes from a skill or agent to another one. The one that refers is called the source and
the one referred to, the target.

A **mention** is the target's name in a line of the source's body:

- as a whole inline code span (`` `name` ``, `` `/name` ``), or qualified (`plugin:name`, `/name`);
- in prose outside code, when the name has a hyphen or a colon, or is followed by "skill" or
  "agent".

A name inside a longer word, path or command does not count. `plugin` is the name in the plugin's
manifest, and a target of another plugin is only recognised qualified, as `plugin:name`. The skills
of a skill folder have no qualified name: only one of the same folder can name them.

A relation is a **call** when any of these holds, and a mention otherwise:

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
   A verb also covers the names listed before the target in code spans ("launch `a` and `b`").

3. The target is an agent and the source gives its name as a `subagent_type`: `subagent_type: x`,
   `subagent_type="x"`, `"subagent_type": "x"` or a table row `| subagent_type | x |`, with single,
   double, back or no quotes. This counts anywhere in the body, code blocks and code spans included.
   The name is bare only in the same plugin, `plugin:name` otherwise, and in the same letter case,
   so that the built-in `Explore` or `Plan` is not an agent called `explore` or `plan`. Outside code
   blocks a negation applies as to a verb, read at the word `subagent_type`.

A verb inside a code span or double quotes is quoted text and hands nothing over. Neither does one
whose subject is "the user" or another skill ("the X skill calls ..."), nor one after a negation
("never", "not", "cannot", "nobody", "stop ...ing", "avoid", ...) in the same sentence. In a clause
that opens with a condition ("if", "when", "unless", "while", "once", "since", "until") or with
"instead of", "rather than" or "without", the negation ends at the next comma or ")". A negated
paragraph that ends with ":" also covers the list items under it.

Deliberately not covered: passive voice, a negation after the name, a heading such as "## Never"
over a list, single-quoted text and subjects other than the two above.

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
from itertools import accumulate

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
    r"\b(?:never|not|no|nobody|cannot|without|avoid|instead of|rather than|\w+n't)\b"
    r"|\bstop(?=\s+\w+ing\b)",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"[.;:!?](?=\s|$)|\|")
_PAUSE = re.compile(r"[,)]")
_OPENING = re.compile(r"[,(—]")
_CONDITION = re.compile(
    r"\W*(?:(?:and|or|but|so|then)\s+)?"
    r"(?:if|when|unless|while|once|since|until|instead of|rather than|without)\b",
    re.IGNORECASE,
)
# Backticks and quotes pair only around text, so that a stray one does not swallow what follows.
_CODE = re.compile(r"`(?=[^`\s])[^`]*(?<=\S)`")
_QUOTED = re.compile(r'"(?=[^"\s])[^"]*(?<=\S)"|“[^“”]*”')
_USER = re.compile(
    r"\bthe user\s+(?:(?:can|may|should|must|will|then|also|to|has to|needs to)\s+)*$",
    re.IGNORECASE,
)
_QUOTE_MARKS = re.compile(r"^\s*(?:>\s?)+")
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
# Every handing form opens with one of these, so a paragraph without any is skipped at once.
_HANDS = re.compile(
    r"\b(?:call|run|spawn|launch|start|invoke|dispatch|delegate|hand|with|through|via|us)",
    re.IGNORECASE,
)
_TYPE_KEY = r"""(?<![\w-])subagent_type["'`]?\s*[:=|]\s*["'`]?"""
_BLOCK_START = re.compile(r"\s*(?:[-*+]\s|\d+\.\s|\|)")
_LIST_ITEM = re.compile(r"(?:[-*+]|\d+\.)\s")


@dataclass(frozen=True, slots=True)
class _Block:
    """A paragraph, list item or table row, joined into one text."""

    text: str
    starts: tuple[int, ...]
    """Offset of each line in `text`."""
    lines: tuple[_markdown.Line, ...]
    boundaries: tuple[int, ...]
    negations: tuple[int, ...]
    reaches: tuple[int, ...]
    """For each negation, the furthest offset it or an earlier one applies to."""
    quotes: tuple[tuple[int, int], ...]
    """The code spans and quoted texts, sorted."""
    under_negation: bool
    """Whether it is a list item below a negated lead-in."""
    may_hand: bool

    def line_at(self, offset: int) -> _markdown.Line:
        return self.lines[bisect_right(self.starts, offset) - 1]

    def clause_start(self, offset: int) -> int:
        index = bisect_left(self.boundaries, offset)
        return self.boundaries[index - 1] + 1 if index else 0

    def quoted(self, offset: int) -> bool:
        """Whether `offset` is inside quotes: text to type or say, not an instruction."""
        index = bisect_left(self.quotes, (offset,))
        return bool(index) and offset < self.quotes[index - 1][1]

    def negated(self, offset: int) -> bool:
        """Whether a negation before `offset` applies to it."""
        index = bisect_left(self.negations, offset)
        return self.under_negation or (bool(index) and self.reaches[index - 1] >= offset)

    def negates_its_list(self) -> bool:
        """Whether it ends with ":" under a negation."""
        return self.text.endswith(":") and self.negated(len(self.text) - 1)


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
        blocks, negated_list = [], False
        for lines in _paragraphs(self.document.lines):
            item = bool(_LIST_ITEM.match(_unquoted(lines[0]).lstrip()))
            block = _block(lines, negated_list and item)
            negated_list = block.under_negation or block.negates_its_list()
            blocks.append(block)
        return blocks

    @cached_property
    def _patterns(self) -> dict[tuple[str, bool], list[re.Pattern[str]]]:
        return {}

    def mention_patterns(self, local: bool) -> list[re.Pattern[str]]:
        """The patterns that find this item in a line of another; compiled once."""
        key = "mention", local
        if key not in self._patterns:
            self._patterns[key] = _mention_patterns(self.ref.name, self.document.namespace, local)
        return self._patterns[key]

    def handing_patterns(self, local: bool) -> list[re.Pattern[str]]:
        """The patterns that find work handed to this agent; compiled once."""
        key = "handing", local
        if key not in self._patterns:
            self._patterns[key] = _handing_patterns(self.ref.name, self.document.namespace, local)
        return self._patterns[key]

    def typed_patterns(self, local: bool) -> list[re.Pattern[str]]:
        """The pattern that finds this agent given as a `subagent_type`; compiled once."""
        key = "typed", local
        if key not in self._patterns:
            self._patterns[key] = [_typed_pattern(self.ref.name, self.document.namespace, local)]
        return self._patterns[key]

    @cached_property
    def caller_name(self) -> re.Pattern[str]:
        """This item's name as another one's description writes it."""
        namespace = self.document.namespace
        qualified = f"(?:{re.escape(namespace)}:)?" if namespace else ""
        return re.compile(
            rf"(?<![\w:-]){qualified}"
            rf"{re.escape(self.ref.name)}(?![\w-]|:\w)"
        )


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
    namespace = target.document.namespace
    if not local and (namespace is None or f"{namespace}:{name}" not in source.text):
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
    span, prose, *anywhere = target.mention_patterns(local)
    for line, bare in zip(source.document.lines, source.bare_lines, strict=True):
        if target.ref.name not in line.text:
            continue
        if (
            span.search(line.text)
            or any(pattern.search(line.text) for pattern in anywhere)
            or (local and not line.fenced and prose.search(bare))
        ):
            yield line


def _mention_patterns(name: str, namespace: str | None, local: bool) -> list[re.Pattern[str]]:
    """The code span, the prose word (local only) and the forms that count anywhere."""
    distinctive = _distinctive(name)
    name = re.escape(name)
    # Without a namespace the target is always local: `_relation` lets no other one this far.
    plugin = re.escape(namespace) if namespace else None
    qualified = f"{plugin}:" if plugin else ""
    span = rf"`/?(?:{qualified})?{name}`" if local else rf"`/?{qualified}{name}`"
    word = rf"(?<![\w:/.-]){name}(?![\w/-]|[.:]\w)"
    if not distinctive:
        word += r"(?=\s+(?:skill|agent)\b)"
    patterns = [span, word]
    if plugin:
        patterns.append(rf"(?<![\w:/.-])/?{plugin}:{name}(?![\w-]|:\w)")
    if local:
        patterns.append(rf"(?<![\w:/.-])/{name}(?![\w/-]|:\w)")
    return [re.compile(pattern) for pattern in patterns]


def _distinctive(name: str) -> bool:
    """Whether a name cannot be read as an ordinary word."""
    return "-" in name or ":" in name


def _handing(source: _Source, target: _Source, local: bool) -> Iterator[_markdown.Line]:
    """Yield the lines where `source` hands work to the agent `target`."""
    if target.ref.kind is not ItemKind.AGENT or target.ref.name not in source.text:
        return
    patterns = target.handing_patterns(local)
    for block in source.blocks:
        if not block.may_hand or target.ref.name not in block.text:
            continue
        for pattern in patterns:
            for found in pattern.finditer(block.text):
                start = found.start()
                if (
                    block.quoted(start)
                    or block.negated(start)
                    or _by_another_subject(block, start, source.ref)
                ):
                    continue
                yield block.line_at(found.start("name"))
    yield from _typed(source, target, local)


def _typed(source: _Source, target: _Source, local: bool) -> Iterator[_markdown.Line]:
    """Yield the lines where `source` gives the agent `target` as a `subagent_type`.

    Neither quotes nor code make it quoted text: they are how the parameter is written.
    """
    (pattern,) = target.typed_patterns(local)
    for line in source.document.lines:
        if line.fenced and pattern.search(line.text):
            yield line
    for block in source.blocks:
        if target.ref.name not in block.text:
            continue
        for found in pattern.finditer(block.text):
            if not block.negated(found.start()):
                yield block.line_at(found.start("name"))


def _typed_pattern(name: str, namespace: str, local: bool) -> re.Pattern[str]:
    name, plugin = re.escape(name), re.escape(namespace)
    prefix = rf"(?:{plugin}:)?" if local else rf"{plugin}:"
    return re.compile(rf"{_TYPE_KEY}(?P<name>{prefix}{name})(?![\w/-]|[.:]\w)")


def _handing_patterns(name: str, namespace: str, local: bool) -> list[re.Pattern[str]]:
    # A bare single word, such as "reader", must be followed by "agent" to count.
    needs_agent = local and not _distinctive(name)
    name, plugin = re.escape(name), re.escape(namespace)
    prefix = rf"(?:{plugin}:)?" if local else rf"{plugin}:"
    code = rf"`/?{prefix}{name}`"
    word = rf"(?<![\w:/.`-]){prefix}{name}(?![\w/`-]|[.:]\w)"
    agent = r"(?=\s+(?:sub)?agents?\b)"
    if needs_agent:
        word += agent
    any_form = rf"(?P<name>{code}|{word})"
    joined = r"\b(?:with|through|via|using)\s+"
    listed = rf"(?:`[^`\s]+`(?:\s*,\s*|,?\s+(?:and|or)\s+){_DETERMINER}){{0,5}}"
    return [
        re.compile(pattern, re.IGNORECASE)
        for pattern in (
            _VERB + _DETERMINER + listed + any_form,
            rf"{joined}(?:a|an|one)\s+(?P<name>{code})",
            rf"{joined}the\s+(?P<name>{code}){agent}",
            rf"\buses?\s+(?:the\s+)?{any_form}{agent}",
        )
    ]


def _by_another_subject(block: _Block, start: int, source: ItemRef) -> bool:
    """Whether the words before a verb make the user or another skill its subject."""
    before = block.text[max(block.clause_start(start), start - 100) : start]
    if _USER.search(before):
        return True
    found = _OTHER_SKILL.search(before)
    return bool(found) and found[1].lower() not in (source.name.lower(), "this")


def _unquoted(line: _markdown.Line) -> str:
    """Return the text of a line without the marks of a block quote."""
    return _QUOTE_MARKS.sub("", line.text)


def _paragraphs(body: list[_markdown.Line]) -> Iterator[list[_markdown.Line]]:
    """Split the lines outside code blocks into paragraphs, list items, table rows and headings."""
    paragraph: list[_markdown.Line] = []
    for line in body:
        heading = _markdown.heading(line)
        text = _unquoted(line)
        ends = line.fenced or not text.strip()
        if paragraph and (ends or heading or _BLOCK_START.match(text)):
            yield paragraph
            paragraph = []
        if heading:
            yield [line]
        elif not ends:
            paragraph.append(line)
    if paragraph:
        yield paragraph


def _block(lines: list[_markdown.Line], under_negation: bool) -> _Block:
    texts = [_unquoted(line).strip().replace("**", "").replace(_APOSTROPHE, "'") for line in lines]
    starts, offset = [], 0
    for text in texts:
        starts.append(offset)
        offset += len(text) + 1
    joined = " ".join(texts)
    negations = [found.start() for found in _NEGATION.finditer(joined)]
    code = [found.span() for found in _CODE.finditer(joined)]
    outside_code = _CODE.sub(lambda found: "_" * len(found[0]), joined)
    quotes = sorted(code + [found.span() for found in _QUOTED.finditer(outside_code)])
    return _Block(
        joined,
        tuple(starts),
        tuple(lines),
        tuple(found.start() for found in _BOUNDARY.finditer(joined)),
        tuple(negations),
        tuple(accumulate(_reaches(joined, negations), max)),
        tuple(quotes),
        under_negation,
        bool(_HANDS.search(joined)),
    )


def _reaches(text: str, negations: list[int]) -> Iterator[int]:
    """Yield the offset where each negation stops applying."""
    ends = [found.start() for found in _SENTENCE_END.finditer(text)]
    pauses = [found.start() for found in _PAUSE.finditer(text)]
    openings = sorted(ends + [found.start() for found in _OPENING.finditer(text)])

    def following(marks: list[int], offset: int) -> int:
        index = bisect_left(marks, offset)
        return marks[index] if index < len(marks) else len(text)

    # A clause is tested once: the match rescans its leading white space every time.
    conditional: dict[int, bool] = {}
    for negation in negations:
        index = bisect_left(openings, negation)
        clause = openings[index - 1] + 1 if index else 0
        reach = following(ends, negation)
        if clause not in conditional:
            conditional[clause] = bool(_CONDITION.match(text, clause))
        if conditional[clause]:
            # Short of the closing mark, so that "when there is no cache:" negates no list.
            reach = min(reach - 1, following(pauses, negation))
        yield reach


def _declaration(source: _Source, target: _Source, mentioned: bool) -> str:
    """Return the clause of the target's description that names `source` as a caller, or ''."""
    text = target.description
    name = source.caller_name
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
