"""Helpers shared by the renderer tests: building sites, reading pages, checking links."""

import json
import tempfile
from collections.abc import Iterator
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from agents_atlas.model import Model
from agents_atlas.render import SiteOptions, build_site
from agents_atlas.render._context import SiteContext
from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill

_VOID = {"br", "hr", "img", "input", "link", "meta", "path", "circle", "rect", "use"}


class Element:
    """A parsed tag with its attributes and the text it contains."""

    def __init__(self, tag: str, attrs: dict[str, str | None]) -> None:
        self.tag = tag
        self.attrs = attrs
        self.text = ""

    @property
    def classes(self) -> set[str]:
        """The class names of the element."""
        return set((self.attrs.get("class") or "").split())


class Page(HTMLParser):
    """A generated HTML page, parsed for structure assertions."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.elements: list[Element] = []
        self._open: list[Element] = []
        self._ignore = 0
        self.visible_text: list[str] = []
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        element = Element(tag, dict(attrs))
        self.elements.append(element)
        if tag in ("script", "style"):
            self._ignore += 1
        if tag not in _VOID:
            self._open.append(element)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._ignore -= 1
        if tag in _VOID:
            return
        while self._open:
            if self._open.pop().tag == tag:
                break

    def handle_data(self, data: str) -> None:
        if self._ignore:
            return
        self.visible_text.append(data)
        for element in self._open:
            element.text += data

    def find(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> list[Element]:
        """Elements matching a tag, a class and attribute values (`data_x` matches `data-x`)."""
        wanted = {name.replace("_", "-"): value for name, value in attrs.items()}
        return [
            e
            for e in self.elements
            if (tag is None or e.tag == tag)
            and (cls is None or cls in e.classes)
            and all(e.attrs.get(name) == value for name, value in wanted.items())
        ]

    def sections(self) -> list[str]:
        """Ids of the `<section>` blocks, in order."""
        return [e.attrs.get("id") or "" for e in self.find("section")]

    def hrefs(self) -> list[str]:
        """Every link, stylesheet and script target."""
        return [
            e.attrs.get("href") or e.attrs.get("src") or ""
            for e in self.elements
            if (e.tag in ("a", "link") and e.attrs.get("href"))
            or (e.tag == "script" and e.attrs.get("src"))
        ]

    def ids(self) -> set[str]:
        """Every id on the page."""
        return {e.attrs["id"] for e in self.elements if e.attrs.get("id")}

    def text(self) -> str:
        """The visible text, whitespace collapsed."""
        return " ".join(" ".join(self.visible_text).split())


_HTML_VOID = {
    "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr",
}  # fmt: skip
_ID_REFERENCES = ("aria-controls", "aria-labelledby", "aria-describedby", "for")


class _Structure(HTMLParser):
    """Collects what a validator would flag: tags left open, badly nested, duplicate ids."""

    def __init__(self) -> None:
        super().__init__()
        self.problems: list[str] = []
        self._open: list[str] = []
        self._ids: set[str] = set()
        self._references: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._record(attrs)
        if tag not in _HTML_VOID:
            self._open.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._record(attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag not in self._open:
            self.problems.append(f"</{tag}> closes nothing")
            return
        while (open_tag := self._open.pop()) != tag:
            self.problems.append(f"<{open_tag}> is not closed before </{tag}>")

    def _record(self, attrs: list[tuple[str, str | None]]) -> None:
        names = [name for name, _ in attrs]
        for name in {n for n in names if names.count(n) > 1}:
            self.problems.append(f"attribute {name} given twice")
        for name, value in attrs:
            if name == "id" and value is not None:
                if value in self._ids:
                    self.problems.append(f"duplicate id {value!r}")
                self._ids.add(value)
            elif name in _ID_REFERENCES and value:
                self._references.extend(value.split())

    def finish(self) -> list[str]:
        self.close()
        self.problems += [f"<{tag}> is never closed" for tag in self._open]
        self.problems += [
            f"reference to missing id {ref!r}" for ref in self._references if ref not in self._ids
        ]
        return self.problems


def html_problems(text: str) -> list[str]:
    """Structural problems of an HTML document: unclosed or badly nested tags, id mistakes.

    Returns:
        One line per problem; empty when the document is well formed.
    """
    parser = _Structure()
    parser.feed(text)
    return parser.finish()


def read_page(site: Path, path: str) -> Page:
    """Parse one page of a built site."""
    return Page((site / path).read_text(encoding="utf-8"))


def broken_links(site: Path) -> list[str]:
    """Internal links of a built site that point to a missing file or a missing anchor.

    Args:
        site: Folder of the site.

    Returns:
        One line per broken link, `page -> target`; empty when every link resolves.
    """
    pages: dict[Path, Page] = {}

    def page_at(path: Path) -> Page:
        if path not in pages:
            pages[path] = Page(path.read_text(encoding="utf-8"))
        return pages[path]

    problems = []
    for html in sorted(site.rglob("*.html")):
        for target in page_at(html).hrefs():
            problem = _check(site, html, target, page_at)
            if problem:
                problems.append(f"{html.relative_to(site)} -> {target}: {problem}")
    return problems


def _check(site: Path, source: Path, target: str, page_at) -> str | None:
    parts = urlsplit(target)
    if parts.scheme or parts.netloc:
        return None
    destination = (
        (source.parent / unquote(parts.path)).resolve() if parts.path else source.resolve()
    )
    if not destination.is_relative_to(site.resolve()) or not destination.is_file():
        return "missing file"
    anchored = parts.fragment and destination.suffix == ".html"
    if anchored and unquote(parts.fragment) not in page_at(destination).ids():
        return "missing anchor"
    return None


def iter_html(site: Path) -> Iterator[Path]:
    """Every HTML file of a site."""
    yield from sorted(site.rglob("*.html"))


class SiteCase(RepoCase):
    """A test case that builds a site from throwaway repository files."""

    def build(
        self, files: dict[str, str], repository: str | None = "acme/tools", **options
    ) -> Path:
        """Read the files as a repository and build its site into a temp folder."""
        return self.build_model(self.read(files, repository=repository), **options)

    def build_model(self, model: Model, **options) -> Path:
        """Build the site of a model; `options` are the `SiteOptions` fields."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        site = Path(tmp.name)
        build_site(model, site, SiteOptions(**options), self.root.name)
        return site

    def context(
        self, files: dict[str, str], repository: str | None = "acme/tools", **options
    ) -> SiteContext:
        """Read the files as a repository and prepare the shared state of its page builders."""
        model = self.read(files, repository=repository)
        return SiteContext.create(model, SiteOptions(**options), self.root.name)

    def tree(self, site: Path) -> dict[str, bytes]:
        """Every file of the site with its bytes."""
        return {
            str(p.relative_to(site)): p.read_bytes() for p in sorted(site.rglob("*")) if p.is_file()
        }


def search_data(site: Path) -> list[dict]:
    """The entries of the search index of a built site."""
    text = (site / "assets" / "data.js").read_text(encoding="utf-8")
    return json.loads(text[text.index("=") + 1 :].strip().rstrip(";"))["find"]


BREW_BODY = """
# Brew

## Inputs

- `BEANS`: what to grind

## 1. Grind

Call the `grinder` agent. See [the notes](notes.md) and [the other](../taste/SKILL.md#cup).

## 2. Pour

| Cup | Size |
|---|---|
| small | 1 |

Never pour into a broken cup.
"""

FULL_FILES = {
    MARKETPLACE: marketplace(
        {"name": "cafe", "source": "./cafe", "description": "Coffee: all of it."},
        {"name": "bar", "source": "./bar"},
        {
            "name": "far",
            "source": {"source": "github", "repo": "acme/far"},
            "description": "Lives elsewhere.",
        },
        name="shop",
    ),
    "cafe/.claude-plugin/plugin.json": manifest("cafe"),
    "cafe/skills/brew/SKILL.md": skill(
        "brew", 'Brews coffee (slowly). Use when the user says "make coffee".', BREW_BODY
    ),
    "cafe/skills/brew/notes.md": "Notes.\n",
    "cafe/skills/taste/SKILL.md": skill("taste", "Tastes what was brewed.", "# Taste\n\n## Cup\n"),
    "cafe/agents/grinder.md": agent(
        "grinder", "Grinds the beans.", "You grind.\n", "model: haiku\ntools: Read, WebFetch\n"
    ),
    "cafe/evals/brew-grind/prompt.md": (
        "---\ndescription: It grinds first\ntags: [trigger]\n---\n\nMake me a coffee.\n"
    ),
    "cafe/evals/brew-grind/graders/ran.md": "---\ntype: tool_used\ntool: Skill\nmin: 1\n---\n",
    "cafe/evals/shop-wide/prompt.md": "---\ndescription: The whole shop\n---\n\nOpen up.\n",
    "bar/.claude-plugin/plugin.json": manifest("bar"),
    "bar/skills/brew/SKILL.md": skill("brew", "Brews beer."),
    "bar/agents/grinder.md": agent("grinder", "Grinds malt."),
}


RICH_BODY = """
# Pack

## 1. Weigh

Call the `weigher` agent and see `label`.

## 2. Seal

Call the `sealer-agent` agent. Run `kit seal now`.

## Never

- Never pack **wet** beans.
"""
WEIGHER_BODY = """
You weigh for the `pack-it` skill, which calls you.

## Input

- `BEANS`: what to weigh
- `SCALE`: which one

## Output

One weight in grams.

## Never

- Never round up.
"""
RICH_FILES = {
    "agents-atlas.yml": (
        "commands:\n  - prefix: kit\n    repository: acme/scripts\n"
        "    folders: {seal: Scripts/Seal}\n"
    ),
    MARKETPLACE: marketplace(
        {"name": "pack", "source": "./pack", "description": "Packing — and more: all of it."},
        {"name": "Café", "source": "./cafe"},
        name="depot",
    ),
    "pack/.claude-plugin/plugin.json": manifest("pack"),
    "pack/skills/pack-it/SKILL.md": skill(
        "pack-it", 'Packs the beans. Use when the user says "pack it".', RICH_BODY
    ),
    "pack/skills/pack-it/guide.md": "Guide.\n",
    "pack/skills/label/SKILL.md": skill("label", "Labels a bag."),
    "pack/skills/ship/SKILL.md": skill("ship", "Ships.", "See `pack-it`.\n"),
    "pack/agents/weigher.md": agent(
        "weigher",
        "Weighs.",
        WEIGHER_BODY,
        "model: haiku\ntools: Read, mcp__claude_ai_Gmail__search_threads, WebFetch\n",
    ),
    "pack/agents/sealer-agent.md": agent(
        "sealer-agent", "Seals.", extra="model: inherit\ntools: mcp__claude_ai_Notion__fetch\n"
    ),
    "pack/agents/free.md": agent("free", "Does anything."),
    "pack/agents/idle.md": agent("idle", "Does nothing.", extra='tools: ""\n'),
    "pack/evals/pack-it-first/prompt.md": "---\ndescription: It weighs first\n---\n\nPack.\n",
    "pack/evals/pack-it-first/graders/seen.md": (
        "---\ntype: tool_used\ntool: Skill\nmin: 1\n---\n"
    ),
    "pack/evals/whole/prompt.md": "---\ndescription: The whole depot\n---\n\nOpen.\n",
    "cafe/.claude-plugin/plugin.json": manifest("Café"),
    "cafe/skills/brew/SKILL.md": skill("brew", "Brews a crème."),
}


SKILLS_ONLY_FILES = {
    PLUGIN: manifest("solo"),
    "skills/brew/SKILL.md": skill("brew", "Brews.", "See `taste`.\n"),
    "skills/taste/SKILL.md": skill("taste", "Tastes."),
}
AGENTS_ONLY_FILES = {
    PLUGIN: manifest("solo"),
    "agents/grinder.md": agent(
        "grinder", "Grinds.", extra="tools: mcp__claude_ai_Gmail__search_threads\n"
    ),
}
HOLLOW_FILES = {
    MARKETPLACE: marketplace(
        {"name": "solo", "source": "./solo"},
        {"name": "hollow", "source": "./hollow"},
        {"name": "far", "source": {"source": "github", "repo": "acme/far"}},
        name="shop",
    ),
    "solo/.claude-plugin/plugin.json": manifest("solo"),
    "solo/skills/brew/SKILL.md": skill("brew"),
    "hollow/.claude-plugin/plugin.json": manifest("hollow"),
}

LOOSE_FILES = {
    "agents-atlas.yml": (
        "skills:\n"
        "  - {path: templates, name: Design templates, description: Where to start from.}\n"
        "  - {path: extra/kit}\n"
    ),
    "templates/card-grid/SKILL.md": skill("card-grid", "Lays out cards.", "Use `hero-banner`.\n"),
    "templates/card-grid/example.html": "<p></p>\n",
    "templates/hero-banner/SKILL.md": skill("hero-banner", "Draws a banner.", "Not `kit`.\n"),
    "extra/kit/tone/SKILL.md": skill("tone", "Sets the tone."),
}
MIXED_FILES = {
    **LOOSE_FILES,
    PLUGIN: manifest("cafe"),
    "skills/brew/SKILL.md": skill("brew", "Brews coffee."),
    "agents/grinder.md": agent("grinder", "Grinds."),
}


FOLDER_COMMAND_FILES = {".claude/commands/db/migrate.md": "Migrates.\n"}
"""A command of a folder outside plugins, which has no plugin name before its own."""


COMMANDS_ONLY_FILES = {
    MARKETPLACE: marketplace(
        {"name": "solo", "source": "./solo"}, {"name": "hollow", "source": "./hollow"}, name="shop"
    ),
    "solo/.claude-plugin/plugin.json": manifest("solo"),
    "solo/commands/go.md": "Then run /solo:stop.\n",
    "solo/commands/stop.md": "Stops.\n",
    "hollow/.claude-plugin/plugin.json": manifest("hollow"),
}

COMMAND_FILES = {
    "agents-atlas.yml": "commands:\n  - prefix: kit\n    repository: acme/scripts\n",
    PLUGIN: manifest("cafe"),
    "commands/order.md": (
        "---\ndescription: Takes an order.\nargument-hint: [drink]\n"
        "allowed-tools: Bash(kit seal:*), Read\nmodel: haiku\n---\n\n"
        "Run the `grinder` agent, then /cafe:brew. Run `kit seal`.\n"
    ),
    "skills/brew/SKILL.md": skill("brew", "Brews coffee.", "Run the `grinder` agent.\n"),
    "agents/grinder.md": agent("grinder", "Grinds."),
    "agents/idle.md": agent("idle", "Does nothing."),
}
