"""Finds which skills and agents refer to which, and which of those references are calls.

A relation goes from a skill or agent to another one. The one that refers is called the source and
the one referred to, the target.

A **mention** is the target's name in the body of the source:

- as a whole inline code span (`` `name` ``, `` `/name` ``), or qualified (`plugin:name`, `/name`);
- in prose outside code, when the name has a hyphen, or is followed by "skill" or "agent".

A name inside a longer word, path or command does not count. A target of another plugin is only
recognised qualified, as `plugin:name`.

A relation is a **call** when either of these holds, and a mention otherwise:

1. The target's description declares the source as its caller: "Called by the X skill", "used by
   X and Y", "Called by every ... skill" (then every skill that mentions it), or, for an agent,
   "for the X skill". The names are read up to the end of that clause.
2. The target is an agent and a line of the source hands work to it: call, run, spawn, launch,
   start, invoke, delegate to or hand (off) to, directly followed by the agent's name, with no
   negation earlier in the sentence.

Skills name each other to route, to compare and to say where they come from, so a verb in the body
never makes a skill the target of a call.

The evidence of a relation is one line: a handing line before others, and a line inside a numbered
step before others. Its step is the numbered `##` section that holds the line. A call known only
from the target's description points at that description and has no step.
"""

import re
from collections.abc import Iterator

from . import _markdown
from ._plugin import Document
from .model import ItemKind, ItemRef, Relation, RelationKind

_EXCERPT = 200
_DECLARED = re.compile(
    r"\b(?:called|used) (?:only )?by\s+(.+?)"
    r"(?=[.;—]|\s(?:after|before|once|when|with|to|for|on|in)\s|$)",
    re.IGNORECASE,
)
_DECLARED_FOR = re.compile(r"\bfor the\s+`?([\w:-]+)`?\s+skill\b", re.IGNORECASE)
_EVERY = re.compile(r"\b(?:every|any|all)\b.*\bskills?\b", re.IGNORECASE)
_NEGATION = re.compile(r"\b(?:never|not|no|don't|doesn't|without)\b", re.IGNORECASE)
_VERB = (
    r"\b(?:calls?|runs?|spawns?|launch(?:es)?|starts?|invokes?|delegates? to|"
    r"hands?(?: [^.;|]{0,40}?)?(?: off| over)? to)\s+(?:(?:the|a|an|one)\s+)?"
)


def find_relations(documents: list[Document]) -> list[Relation]:
    """List the relations among the documents, sorted by source, target."""
    relations = []
    for source in documents:
        for target in documents:
            if source.ref == target.ref:
                continue
            relation = _relation(source, target)
            if relation:
                relations.append(relation)
    return sorted(relations, key=lambda item: (_key(item.source), _key(item.target)))


def _key(ref: ItemRef) -> tuple[str, str, str]:
    return ref.plugin, ref.name, ref.kind


def _relation(source: Document, target: Document) -> Relation | None:
    qualified = f"{target.ref.plugin}:{target.ref.name}"
    local = source.ref.plugin == target.ref.plugin
    text = _text(source)
    # Cheap tests first: most pairs share no name, and the patterns cost much more.
    if not local and qualified not in text:
        return None
    if target.ref.name not in text and source.ref.name not in target.description:
        return None
    mentions = list(_mentions(source, target, local))
    handing = [line for line in mentions if _hands_over(line, target.ref)]
    clause = _declaration(source.ref, target, bool(mentions))
    if not mentions and not clause:
        return None
    kind = RelationKind.CALLS if handing or clause else RelationKind.MENTIONS
    if not mentions:
        return Relation(
            source.ref,
            target.ref,
            kind,
            target.path,
            target.description_line,
            clause[:_EXCERPT],
        )
    line = min(
        handing or mentions,
        key=lambda item: (_markdown.step_at(source.lines, item.number) is None, item.number),
    )
    return Relation(
        source.ref,
        target.ref,
        kind,
        source.path,
        line.number,
        line.text.strip()[:_EXCERPT],
        _markdown.step_at(source.lines, line.number),
    )


def _text(document: Document) -> str:
    return "\n".join([document.description, *(line.text for line in document.lines)])


def _mentions(source: Document, target: Document, local: bool) -> Iterator[_markdown.Line]:
    """Yield the body lines of `source` that mention `target`."""
    name = re.escape(target.ref.name)
    plugin = re.escape(target.ref.plugin)
    qualified = rf"(?<![\w:/.-])/?{plugin}:{name}(?![\w-])"
    span = re.compile(rf"`/?(?:{plugin}:)?{name}`" if local else rf"`/?{plugin}:{name}`")
    patterns = [re.compile(qualified)]
    prose = []
    if local:
        patterns.append(re.compile(rf"(?<![\w:/.-])/{name}(?![\w/-])"))
        word = rf"(?<![\w:/.-]){name}(?![\w/-]|\.\w)"
        if "-" not in target.ref.name:
            word += r"(?=\s+(?:skill|agent)\b)"
        prose.append(re.compile(word))
    for line in source.lines:
        bare = re.sub(r"`[^`]*`", " ", line.text)
        if (
            span.search(line.text)
            or any(pattern.search(line.text) for pattern in patterns)
            or (not line.fenced and any(pattern.search(bare) for pattern in prose))
        ):
            yield line


def _hands_over(line: _markdown.Line, target: ItemRef) -> bool:
    """Whether the line hands work to the agent `target`."""
    if target.kind is not ItemKind.AGENT or line.fenced:
        return False
    name = rf"`?(?:{re.escape(target.plugin)}:)?{re.escape(target.name)}(?![\w-])"
    for found in re.finditer(_VERB + name, line.text, re.IGNORECASE):
        sentence = re.split(r"[.;|]\s", line.text[: found.start()])[-1]
        if not _NEGATION.search(sentence):
            return True
    return False


def _declaration(source: ItemRef, target: Document, mentioned: bool) -> str:
    """Return the clause of the target's description that names `source` as a caller, or ''."""
    name = re.compile(
        rf"(?<![\w:-])(?:{re.escape(source.plugin)}:)?{re.escape(source.name)}(?![\w-])"
    )
    for found in _DECLARED.finditer(target.description):
        clause = found[1]
        if name.search(clause):
            return found[0]
        if mentioned and source.kind is ItemKind.SKILL and _EVERY.search(clause):
            return found[0]
    if target.ref.kind is ItemKind.AGENT and source.kind is ItemKind.SKILL:
        for found in _DECLARED_FOR.finditer(target.description):
            if name.fullmatch(found[1]):
                return found[0]
    return ""
