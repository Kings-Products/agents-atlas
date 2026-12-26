"""The evals of an item or of a plugin, each rule said in words."""

import re
from dataclasses import dataclass
from enum import StrEnum

from markupsafe import Markup

from ..model import Eval, Grader
from ._links import github_url
from ._text import Texts

_ENTRY = re.compile(r"(?:(\d+)\.|[-*]) (.*)")
_VERDICT = re.compile(r"(PASS|FAIL)\b")
_CALLED_NAME = re.compile(r"\?(?:\(\?:([^()]+)\)|([\w-]+))\"$")
_CONTAINS = {"contains": "matches", "not_contains": "does not match"}
_CAPITALIZED_KINDS = ("trigger", "safety")


class GraderType(StrEnum):
    """The graders that are said in words; any other is shown with its settings."""

    LLM = "llm"
    REGEX = "regex"
    TOOL_USED = "tool_used"


@dataclass(frozen=True, slots=True)
class EvalRow:
    """One eval of a table."""

    name: str
    tests: str
    href: str | None
    kind: str | None
    rules: list[Markup]
    request: str


def eval_rows(texts: Texts, cases: list[Eval]) -> list[EvalRow]:
    """Build the rows of the table of evals."""
    return [_row(texts, case) for case in cases]


def _row(texts: Texts, case: Eval) -> EvalRow:
    kind = case.tags[0] if case.tags else None
    if kind in _CAPITALIZED_KINDS:
        kind = kind.capitalize()
    return EvalRow(
        name=case.name,
        tests=case.description or case.name,
        href=github_url(texts.plugin, case.path),
        kind=kind,
        rules=[_rule(texts, grader) for grader in case.graders],
        request=case.prompt.strip(),
    )


def _rule(texts: Texts, grader: Grader) -> Markup:
    """What makes a grader pass: its own words for a judged one, a sentence for a checked one."""
    if grader.type == GraderType.LLM and grader.text.strip():
        return _criterion(texts, grader.text)
    sentence = None
    if grader.type == GraderType.TOOL_USED:
        sentence = _tool_used(texts, grader)
    elif grader.type == GraderType.REGEX:
        sentence = _regex(texts, grader)
    if sentence:
        return sentence
    if grader.text.strip():
        return _criterion(texts, grader.text)
    return _settings(texts, grader)


def _tool_used(texts: Texts, grader: Grader) -> Markup | None:
    settings = grader.settings
    tool = settings.get("tool")
    if not isinstance(tool, str):
        return None
    pattern = settings.get("input_match")
    low, high = settings.get("min"), settings.get("max")
    never = high == 0
    once = low == 1 and high is None
    if not (never or once):
        return None
    if tool in ("Skill", "Agent"):
        kind = tool.lower()
        found = _CALLED_NAME.search(pattern) if isinstance(pattern, str) else None
        names = (found[1] or found[2]).split("|") if found else []
        if pattern is None or names:
            if never:
                target = _either(texts, names) if names else texts.phrase("any {}", kind)
                return texts.paragraph(texts.phrase("Claude does not call {}", target))
            target = texts.phrase("the {} {}", _either(texts, names), kind) if names else None
            called = target or f"a{_n(kind)} {kind}"
            return texts.paragraph(texts.phrase("Claude calls {}", called))
    verb = "does not call" if never else "calls"
    matching = texts.phrase("")
    if pattern is not None:
        matching = texts.phrase(" with an input that matches {}", texts.code(pattern))
    return texts.paragraph(texts.phrase("Claude {} {}{}", verb, texts.code(tool), matching))


def _n(word: str) -> str:
    return "n" if word.startswith("a") else ""


def _either(texts: Texts, names: list[str]) -> Markup:
    """`a, b or c`, each as code."""
    if not names:
        return texts.phrase("")
    *first, last = [texts.code(name) for name in names]
    if not first:
        return last
    return texts.phrase("{} or {}", texts.phrase(", ").join(first), last)


def _regex(texts: Texts, grader: Grader) -> Markup | None:
    settings = grader.settings
    pattern, match = settings.get("pattern"), settings.get("match", "contains")
    if not isinstance(pattern, str) or match not in _CONTAINS:
        return None
    if settings.get("target", "last_message") != "last_message":
        return None
    said = texts.phrase("The final message {} a pattern", _CONTAINS[match])
    return texts.paragraph(said) + texts.paragraph(texts.code(pattern))


def _settings(texts: Texts, grader: Grader) -> Markup:
    """A check with no sentence of its own, as it is written."""
    name = texts.code(grader.type or grader.name)
    head = texts.paragraph(texts.phrase("{} check", name))
    entries = [texts.code(f"{key}: {value}") for key, value in grader.settings.items()]
    return head + texts.entries(entries) if entries else head


def _criterion(texts: Texts, text: str) -> Markup:
    """The words of a judged grader: its lists stay lists, `PASS` and `FAIL` start a block."""
    html = texts.phrase("")
    entries: list[tuple[str | None, str]] = []
    for line in [*text.strip().split("\n"), ""]:
        entry = _ENTRY.match(line.strip())
        if entry:
            entries.append((entry[1], entry[2]))
            continue
        if entries:
            html += _list(texts, entries)
            entries = []
        if line.strip():
            html += _paragraph(texts, line.strip())
    return html


def _list(texts: Texts, entries: list[tuple[str | None, str]]) -> Markup:
    items = [texts.inline(text, icons=False, links=False) for _, text in entries]
    return texts.entries(items, ordered=bool(entries[0][0]))


def _paragraph(texts: Texts, line: str) -> Markup:
    verdict = _VERDICT.match(line)
    if not verdict:
        return texts.paragraph(texts.inline(line, icons=False, links=False))
    rest = texts.inline(line[verdict.end() :].lstrip(), icons=False, links=False)
    return texts.paragraph(rest, verdict[1])
