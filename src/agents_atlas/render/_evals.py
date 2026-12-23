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
        sentence = _tool_used(grader)
    elif grader.type == GraderType.REGEX:
        sentence = _regex(grader)
    if sentence:
        return sentence
    if grader.text.strip():
        return _criterion(texts, grader.text)
    return _settings(grader)


def _tool_used(grader: Grader) -> Markup | None:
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
                target = _either(names) if names else Markup("any {}").format(kind)
                return Markup("<p>Claude does not call {}</p>").format(target)
            target = Markup("the {} {}").format(_either(names), kind) if names else None
            return Markup("<p>Claude calls {}</p>").format(target or f"a{_n(kind)} {kind}")
    verb = "does not call" if never else "calls"
    matching = Markup("")
    if pattern is not None:
        matching = Markup(" with an input that matches <code>{}</code>").format(pattern)
    return Markup("<p>Claude {} <code>{}</code>{}</p>").format(verb, tool, matching)


def _n(word: str) -> str:
    return "n" if word.startswith("a") else ""


def _either(names: list[str]) -> Markup:
    """`a, b or c`, each as code."""
    if not names:
        return Markup("")
    *first, last = [Markup("<code>{}</code>").format(name) for name in names]
    return Markup("{} or {}").format(Markup(", ").join(first), last) if first else last


def _regex(grader: Grader) -> Markup | None:
    settings = grader.settings
    pattern, match = settings.get("pattern"), settings.get("match", "contains")
    if not isinstance(pattern, str) or match not in _CONTAINS:
        return None
    if settings.get("target", "last_message") != "last_message":
        return None
    return Markup("<p>The final message {} a pattern</p><p><code>{}</code></p>").format(
        _CONTAINS[match], pattern
    )


def _settings(grader: Grader) -> Markup:
    """A check with no sentence of its own, as it is written."""
    head = Markup("<p><code>{}</code> check</p>").format(grader.type or grader.name)
    entries = Markup("").join(
        Markup("<li><code>{}: {}</code></li>").format(str(key), str(value))
        for key, value in grader.settings.items()
    )
    return head + Markup("<ul>{}</ul>").format(entries) if entries else head


def _criterion(texts: Texts, text: str) -> Markup:
    """The words of a judged grader: its lists stay lists, `PASS` and `FAIL` start a block."""
    html = Markup("")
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
    items = Markup("").join(
        Markup("<li>{}</li>").format(texts.inline(text, icons=False, links=False))
        for _, text in entries
    )
    wrapper = "<ol>{}</ol>" if entries[0][0] else "<ul>{}</ul>"
    return Markup(wrapper).format(items)


def _paragraph(texts: Texts, line: str) -> Markup:
    verdict = _VERDICT.match(line)
    if not verdict:
        return Markup("<p>{}</p>").format(texts.inline(line, icons=False, links=False))
    rest = texts.inline(line[verdict.end() :].lstrip(), icons=False, links=False)
    return Markup('<p class="{}"><strong>{}</strong> {}</p>').format(
        verdict[1].lower(), verdict[1], rest
    )
