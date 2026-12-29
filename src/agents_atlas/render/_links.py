"""Page paths, the links between pages and the links to GitHub."""

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import quote

from .._discovery import MARKETPLACE_FILE
from ..model import ItemRef, Plugin, PluginKind

INDEX_PATH = "index.html"
ICONS_PATH = "icons.html"
FLOW_PATH = "flow.html"
GUIDES_PATH = "guides/index.html"
GUIDES_DIR = "guides"
AUTOMATIONS_PATH = "automations/index.html"
AUTOMATIONS_DIR = "automations"
ASSETS_DIR = "assets"
LLMS_PATH = "llms.txt"
LLMS_FULL_PATH = "llms-full.txt"
_PLUGINS_DIR = "plugins"
_FOLDERS_DIR = "folders"
_UNSAFE = re.compile(r"[^\w.-]+")
# Names that some file systems keep for devices, whatever the extension.
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)
_MAX_NAME_BYTES = 80
TEXT_ROOT = "\x00"
"""Stands for the way to the root of the site in the links of a Markdown page, which also goes,
with another way there, into the file of all pages. No text of a repository holds it."""


class PageIndex:
    """Gives every plugin, skill folder, skill, agent and guide its own page path.

    An item is `commands/<name>.html`, `skills/<name>.html` or `agents/<name>.html`. When two
    names would be the same file, also on a disk that ignores case, both take the plugin's name in
    front, and a number is added until the path is free.
    """

    def __init__(
        self,
        plugins: Sequence[Plugin],
        items: Sequence[ItemRef],
        guides: Sequence[str] = (),
        automations: Sequence[str] = (),
    ) -> None:
        self._taken: set[str] = {_folded(GUIDES_PATH), _folded(AUTOMATIONS_PATH)}
        self._automations = {
            name: self._claim(AUTOMATIONS_DIR, _slug(name)) for name in automations
        }
        self._guides = {name: self._claim(GUIDES_DIR, _slug(name)) for name in guides}
        self._plugins = {
            plugin.name: self._claim(
                _FOLDERS_DIR if plugin.kind is PluginKind.FOLDER else _PLUGINS_DIR,
                _slug(plugin.name),
            )
            for plugin in plugins
        }
        shared = Counter((ref.kind, _folded(_slug(ref.name))) for ref in items)
        self._items: dict[ItemRef, str] = {}
        for ref in sorted(items, key=lambda ref: (ref.kind, ref.name, ref.plugin)):
            stem = _slug(ref.name)
            if shared[ref.kind, _folded(stem)] > 1:
                stem = f"{_slug(ref.plugin)}.{stem}"
            self._items[ref] = self._claim(f"{ref.kind}s", stem)

    def plugin(self, name: str) -> str:
        """Path of the page of a plugin or skill folder."""
        return self._plugins[name]

    def item(self, ref: ItemRef) -> str:
        """Path of the page of an item."""
        return self._items[ref]

    def guide(self, name: str) -> str:
        """Path of the page of a guide."""
        return self._guides[name]

    def automation(self, ident: str) -> str:
        """Path of the page of an automation."""
        return self._automations[ident]

    def _claim(self, folder: str, stem: str) -> str:
        path, number = f"{folder}/{stem}.html", 1
        while _folded(path) in self._taken:
            number += 1
            path = f"{folder}/{stem}-{number}.html"
        self._taken.add(_folded(path))
        return path


def markdown_path(path: str) -> str:
    """The path of the Markdown copy of a page; any other path is kept."""
    return f"{path.removesuffix('.html')}.md" if path.endswith(".html") else path


def safe_name(name: str) -> str:
    """A file name that every file system takes, extension kept."""
    stem, dot, extension = name.rpartition(".")
    return f"{_slug(stem)}{dot}{_slug(extension)}" if dot else _slug(name)


def _slug(name: str) -> str:
    """A file name that every file system takes, made from a name of any characters."""
    text = _UNSAFE.sub("-", unicodedata.normalize("NFC", name)).strip(".-")
    while len(text.encode("utf-8")) > _MAX_NAME_BYTES:
        text = text[:-1]
    if _RESERVED.fullmatch(text):
        text = f"_{text}"
    return text or "item"


def _folded(path: str) -> str:
    return unicodedata.normalize("NFC", path).casefold()


@dataclass(frozen=True, slots=True)
class PageLinks:
    """Builds links as seen from one page.

    Links are relative to the page, so the site works from a folder, `file://` or any sub-path;
    with a base URL they are absolute instead. Those of a Markdown page point at the Markdown
    copies and start with `TEXT_ROOT`, to be replaced when the page is written.
    """

    pages: PageIndex
    here: str
    base_url: str | None = None
    markdown: bool = False

    @property
    def root(self) -> str:
        """What goes before a site path to make a link from this page."""
        if self.markdown:
            return TEXT_ROOT
        if self.base_url is not None:
            return f"{self.base_url.rstrip('/')}/"
        return "../" * self.here.count("/")

    def to(self, path: str) -> str:
        """Link to a path inside the site."""
        if self.markdown:
            return TEXT_ROOT + quote(markdown_path(path))
        if self.base_url is not None:
            return self.root + quote(path)
        return quote(_relative(path, self.here))

    def plugin(self, name: str) -> str:
        """Link to the page of a plugin or skill folder."""
        return self.to(self.pages.plugin(name))

    def item(self, ref: ItemRef) -> str:
        """Link to the page of an item."""
        return self.to(self.pages.item(ref))

    def guide(self, name: str) -> str:
        """Link to the page of a guide."""
        return self.to(self.pages.guide(name))

    def automation(self, ident: str) -> str:
        """Link to the page of an automation."""
        return self.to(self.pages.automation(ident))

    def asset(self, name: str) -> str:
        """Link to a file of the assets folder."""
        return self.to(f"{ASSETS_DIR}/{name}")


def _relative(path: str, here: str) -> str:
    """The way from the page `here` to `path`, both plain paths from the root of the site.

    `posixpath.relpath` gives the same, but asks the system for the working folder twice.
    """
    start = here.split("/")[:-1]
    parts = path.split("/")
    common = 0
    while common < min(len(start), len(parts) - 1) and start[common] == parts[common]:
        common += 1
    return "/".join([".."] * (len(start) - common) + parts[common:])


def github_url(
    plugin: Plugin, path: str, line: int | None = None, folder: bool = False
) -> str | None:
    """The address of a file or folder of a plugin's repository, or None when it is not known.

    Args:
        plugin: The plugin whose repository holds it.
        path: Path from the root of that repository; empty for the root.
        line: A line of the file to point at.
        folder: Whether `path` is a folder.
    """
    # What a marketplace entry says of a plugin of another repository is not a file of it.
    if not plugin.repository or (plugin.external and path == MARKETPLACE_FILE):
        return None
    url = f"https://github.com/{quote(plugin.repository)}"
    if not path and not line:
        return url
    view = "tree" if folder else "blob"
    url += f"/{view}/{quote(plugin.ref or 'HEAD')}/{quote(path)}"
    if line:
        # GitHub renders Markdown unless asked for the source, where a line can be linked.
        url += ("?plain=1" if path.endswith(".md") else "") + f"#L{line}"
    return url
