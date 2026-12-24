"""Small texts shown on several pages: counts, dates, models and services."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import TypeVar

from ..model import ItemKind, Model, Plugin, PluginKind, Step

ENTRY_TITLES = {PluginKind.PLUGIN: "Plugin", PluginKind.FOLDER: "Skill folder"}
"""What a page calls each kind of entry of the model."""

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_LOGOS = (
    ("claude", re.compile(r"claude|haiku|sonnet|opus|fable", re.IGNORECASE)),
    ("openai", re.compile(r"gpt|\bo\d\b|openai", re.IGNORECASE)),
    ("gemini", re.compile(r"gemini", re.IGNORECASE)),
)
_SERVICE_USES = {
    "Browser": "Opens and reads pages in a browser",
    "Email": "Reads and writes email",
    "Terminal": "Runs commands through Bash",
    "Web": "Fetches pages and searches without the browser",
    "Files": "Reads local files; with Write or Edit, changes them",
    "Other": "Loads skills, starts agents and other tools of the session",
}
LOCAL_SERVICES = frozenset({"Files", "Terminal", "Web", "Other"})
"""Services of the machine the session runs on: the others are access to somewhere else."""
_ASIDE = re.compile(r"\s+\([^()]*\)")
_SHORTEST = 20
_Counted = TypeVar("_Counted")


@dataclass(frozen=True, slots=True)
class Day:
    """A date as data and as text."""

    iso: str
    label: str


def relative_to_plugin(plugin: Plugin, path: str) -> str:
    """A path of the repository as seen from the plugin's folder."""
    folder = f"{plugin.folder}/" if plugin.folder else ""
    return path.removeprefix(folder)


def subject(model: Model) -> str:
    """What the site documents, as named inside a sentence."""
    # Skill folders belong to the repository, not to its marketplace or plugin.
    if model.marketplace and not skill_folders(model.plugins):
        return f"the {model.marketplace.name} marketplace"
    plugins = model.plugins
    if len(plugins) == 1 and plugins[0].kind is PluginKind.PLUGIN:
        return f"the {plugins[0].name} plugin"
    return "this repository"


def installable(entries: Sequence[Plugin]) -> list[Plugin]:
    """The entries that are plugins."""
    return [entry for entry in entries if entry.kind is PluginKind.PLUGIN]


def skill_folders(entries: Sequence[Plugin]) -> list[Plugin]:
    """The entries that are folders of skills outside plugins."""
    return [entry for entry in entries if entry.kind is PluginKind.FOLDER]


def contents(entries: Sequence[Plugin]) -> str:
    """How many plugins and skill folders there are: `2 plugins, 1 skill folder`."""
    plugins, folders = len(installable(entries)), len(skill_folders(entries))
    return ", ".join(counted([(plugins, "plugin"), (folders, "skill folder")]))


def nonzero(counts: Iterable[tuple[int, _Counted]]) -> list[tuple[int, _Counted]]:
    """The (number, what) pairs a page may show: the site never shows a count of zero."""
    return [(number, what) for number, what in counts if number]


def counted(counts: Iterable[tuple[int, str]]) -> list[str]:
    """`2 skills`, `1 agent`, from (number, word) pairs; a count of zero is left out."""
    return [plural(number, word) for number, word in nonzero(counts)]


def named_kinds(present: Sequence[ItemKind], *kinds: str, joiner: str = "or") -> str:
    """The kinds of item as a sentence names them: `command, skill or agent`.

    Args:
        present: The kinds the site has.
        kinds: The other kinds the sentence names. On a site with slash commands, only those it
            has are kept, after the commands.
        joiner: The word before the last one.
    """
    found = list(kinds)
    if ItemKind.COMMAND in present:
        found = [ItemKind.COMMAND.value, *(kind for kind in kinds if kind in present)]
    if len(found) == 1:
        return found[0]
    return f"{', '.join(found[:-1])} {joiner} {found[-1]}"


def at_line(path: str, line: int) -> str:
    """`path:line`, or the path alone for a line that cannot be told, which is 0."""
    return f"{path}:{line}" if line else path


def uncalled(present: Sequence[ItemKind]) -> str:
    """What the site says of an agent that nothing calls, with the kinds it has."""
    if ItemKind.SKILL not in present and ItemKind.COMMAND not in present:
        return "Nothing calls it"
    return f"No {named_kinds(present, 'skill')} calls it"


def plural_kinds(named: str) -> str:
    """`command, skill or agent` in the plural: `commands, skills or agents`."""
    return re.sub(r"(command|skill|agent)", r"\1s", named)


def plural(number: int, word: str) -> str:
    """`1 skill`, `2 skills`."""
    return f"{number} {word}{'' if number == 1 else 's'}"


def day(iso: str | None) -> Day | None:
    """A date of the model, or None when it has none or it is not a date."""
    if not iso:
        return None
    try:
        parsed = date.fromisoformat(iso)
    except ValueError:
        return None
    return Day(iso, f"{_MONTHS[parsed.month - 1]} {parsed.day}, {parsed.year}")


def model_name(model: str | None) -> str | None:
    """The model an agent declares, or None when it takes the session's."""
    return None if not model or model.strip().lower() == "inherit" else model.strip()


def model_logo(model: str) -> str | None:
    """The icon of the maker of a model, when it is one that is drawn."""
    return next((logo for logo, pattern in _LOGOS if pattern.search(model)), None)


def service_use(service: str) -> str:
    """What the tools of a service are for."""
    return _SERVICE_USES.get(service) or f"Uses the tools of the {service} server"


def step_label(step: Step | None) -> str | None:
    """How a numbered step is named beside a call: its number and the start of its title."""
    if not step:
        return None
    title = step.title.split(" \u2014 ")[0]
    return f"step {step.number}, {title}"


def headline(summary: str) -> str:
    """The short form of a summary for headers and lists: no asides, nothing after a dash.

    The full description is always on the item's page. The summary is kept whole when
    shortening it would leave too little or cut a code span in half.
    """

    def aside(match: re.Match[str]) -> str:
        return match.group() if match.string.count("`", 0, match.start()) % 2 else ""

    short = _ASIDE.sub(aside, summary).split(" \u2014 ", 1)[0].rstrip(" ,;:")
    if short.count("`") % 2 or len(short) < _SHORTEST:
        return summary
    return short if short.endswith((".", "!", "?", "\u2026")) else f"{short}."
