"""The hand-written guides of a folder of Markdown, such as a clone of a GitHub wiki.

`_Sidebar.md` says which files are guides, their names, order and sections. Without one, every
Markdown file of the folder is a guide. Files that start with `_` never are. A file that the config
attaches to a skill, agent or command is part of that page instead of a guide.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from .._config import CONFIG_NAME, HOME_GUIDES, ConfigError, configured_path
from .._files import FileError, Tree
from .._markdown import lines
from .._unicode import clean
from .._yaml import split_front_matter
from ..model import ItemRef, Plugin, Problem
from ..reader import read_config
from ._markdown import heading_text, plain_text, split_title

SIDEBAR = "_Sidebar.md"
_SUFFIX = ".md"
_BOLD = re.compile(r"^(?:[-*+][ \t]+)?(\*\*|__)(.+)\1:?$")
# A label may hold one level of brackets, as the image of a badge does.
_LINK = re.compile(
    r"\[\[(?P<first>[^\[\]|]+)(?:\|(?P<second>[^\[\]]+))?\]\]"
    r"|(?<!!)\[(?P<label>(?:[^\[\]]|\[[^\[\]]*\])*)\]"
    r"\([ \t]*(?P<address><[^<>]*>|(?:[^()\s]|\([^()\s]*\))+)(?:[ \t]+\"[^\"]*\")?[ \t]*\)"
)
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]*:|//", re.IGNORECASE)
_WEB = re.compile(r"[a-z][a-z0-9+.-]*://|mailto:", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Guide:
    """One page of the folder."""

    name: str
    """File name without `.md`."""
    title: str
    body: str
    """The Markdown without the title that opens the file."""
    heading: str = ""
    """That title; empty when the file opens with none."""

    @property
    def source(self) -> str:
        """File of the guide, in the guides folder."""
        return f"{self.name}{_SUFFIX}"


@dataclass(frozen=True, slots=True)
class GuideSection:
    """The guides below one title of the sidebar; `title` is empty above the first one."""

    title: str
    guides: tuple[Guide, ...]


@dataclass(frozen=True, slots=True)
class Guides:
    """The guides of a folder, as the site shows them."""

    tree: Tree
    """The guides folder: nothing outside it is read. Its problems are those of the guides."""
    sections: tuple[GuideSection, ...]
    home: bool | int = HOME_GUIDES
    """True for every guide on Home, False for none, a number for the first ones."""
    repository_root: Path | None = None
    """The repository that was read, when it holds the folder; links to its files reach GitHub."""
    attached: dict[ItemRef, tuple[Guide, ...]] = field(default_factory=dict)
    """The pages shown on the page of an item, in the order of the config; none is a guide."""

    @property
    def pages(self) -> list[Guide]:
        """Every guide, in order."""
        return [guide for section in self.sections for guide in section.guides]

    @property
    def attachments(self) -> list[Guide]:
        """Every attached page once, in the order of the config."""
        return list(dict.fromkeys(guide for found in self.attached.values() for guide in found))

    @property
    def problems(self) -> list[Problem]:
        """What could not be used, with paths from the guides folder."""
        return self.tree.problems

    @property
    def on_home(self) -> list[Guide]:
        """The guides that Home shows."""
        if isinstance(self.home, bool):
            return self.pages if self.home else []
        return self.pages[: self.home]


def page_key(name: str) -> str:
    """What makes two names the same wiki page: case, spaces and the `.md` do not count."""
    text = name.strip().removeprefix("./")
    if text.lower().endswith(_SUFFIX):
        text = text[: -len(_SUFFIX)]
    return unicodedata.normalize("NFC", text).casefold().replace(" ", "-")


def load_guides(
    root: Path, config: Path | None, folder: Path | None, plugins: Sequence[Plugin] = ()
) -> Guides | None:
    """The guides a build asks for, or None when it asks for none.

    Args:
        root: The repository folder.
        config: Config file chosen by the user; None for the one of the repository.
        folder: Guides folder chosen by the user; wins over the one of the config.
        plugins: Those of the repository, whose items `guides.attach` names.

    Raises:
        ConfigError: The config is invalid, or the folder is missing or not allowed.
    """
    settings = read_config(root, config).guides
    if folder is None:
        if settings is None:
            return None
        if settings.path is None:
            label = config or CONFIG_NAME
            raise ConfigError(f"{label}: guides has no path; set guides.path or pass --guides")
        folder = _configured_folder(root, config, settings.path)
    elif not folder.is_dir():
        raise ConfigError(f"--guides: {folder} is not a folder")
    home = settings.home if settings else HOME_GUIDES
    attach = settings.attach if settings else {}
    label = config.name if config else CONFIG_NAME
    return read_guides(folder, home, root, attach, plugins, label)


def read_guides(
    folder: Path,
    home: bool | int = HOME_GUIDES,
    root: Path | None = None,
    attach: dict[str, tuple[str, ...]] | None = None,
    plugins: Sequence[Plugin] = (),
    config_name: str = CONFIG_NAME,
) -> Guides:
    """Read the guides of a folder. A file that cannot be used is listed in its problems.

    Args:
        folder: The guides folder.
        home: Which guides Home shows, as `guides.home` of the config.
        root: The repository folder, if the guides may belong to it.
        attach: Which pages belong to which item, as `guides.attach` of the config.
        plugins: Those whose items `attach` names.
        config_name: File named by the problems of `attach`.
    """
    tree = Tree(folder.resolve(), [])
    files = _page_files(tree)
    owners = _owners(tree, attach or {}, plugins, files, config_name)
    taken = dict.fromkeys(name for names in owners.values() for name in names)
    if tree.exists(SIDEBAR):
        sections = _listed_sections(tree, files, taken)
    else:
        sections = [("", [(name, None) for name in files.values()])]
    labels = {name: label for _, entries in sections for name, label in entries}
    loaded = {name: _guide(tree, name, labels.get(name)) for name in taken}
    attached = {
        ref: tuple(guide for name in names if (guide := loaded[name]))
        for ref, names in owners.items()
    }
    built = []
    for title, entries in sections:
        guides = [
            guide
            for name, label in entries
            if name not in taken and (guide := _guide(tree, name, label))
        ]
        if guides:
            built.append(GuideSection(title, tuple(guides)))
    if not built and not any(attached.values()):
        tree.report(".", "no guide to publish")
    return Guides(tree, tuple(built), home, _repository_of(tree.root, root), attached)


def _owners(
    tree: Tree,
    attach: dict[str, tuple[str, ...]],
    plugins: Sequence[Plugin],
    files: dict[str, str],
    config_name: str,
) -> dict[ItemRef, dict[str, None]]:
    """The file names of the pages of each item; what matches nothing is reported and left out."""
    items = dict.fromkeys(
        ItemRef(plugin.name, kind, data.name)
        for plugin in plugins
        for kind, entries in plugin.by_kind()
        for data in entries
    )
    found: dict[ItemRef, dict[str, None]] = {}
    for key, pages in attach.items():
        names = []
        for page in pages:
            name = files.get(page_key(page))
            if name is None:
                reason = f"{key!r} lists {page!r}, which is not a page of the folder"
                tree.report(config_name, f"guides.attach: {reason}")
            else:
                names.append(name)
        if not pages:
            tree.report(config_name, f"guides.attach: {key!r} lists no page; not attached")
        ref = _item_named(tree, key, items, config_name)
        if ref and names:
            found.setdefault(ref, {}).update(dict.fromkeys(names))
    return found


def _item_named(tree: Tree, key: str, items: Sequence[ItemRef], config_name: str) -> ItemRef | None:
    """The only item a key of `guides.attach` names, in any of the forms of `_keys`."""
    found = _matching(key, items)
    if len(found) == 1:
        return found[0]
    if not found:
        reason = "names no skill, agent or command; not attached, "
        reason += "use name, plugin/name or plugin/skills|agents|commands/name"
    else:
        unique = [next((k for k in _keys(r) if _matching(k, items) == [r]), None) for r in found]
        remedy = [f"write one of: {', '.join(filter(None, unique))}"] if any(unique) else []
        if None in unique:
            remedy.append("rename what differs only by case or spaces")
        reason = f"names {len(found)} items; not attached, {' or '.join(remedy)}"
    tree.report(config_name, f"guides.attach: {key!r} {reason}")
    return None


def _keys(ref: ItemRef) -> tuple[str, str, str]:
    """The ways to write an item in `guides.attach`, the shortest first."""
    return ref.name, f"{ref.plugin}/{ref.name}", f"{ref.plugin}/{ref.kind}s/{ref.name}"


def _matching(key: str, items: Sequence[ItemRef]) -> list[ItemRef]:
    wanted = page_key(key)
    return [ref for ref in items if wanted in map(page_key, _keys(ref))]


def _configured_folder(root: Path, config: Path | None, path: str) -> Path:
    """The folder of `guides.path`."""
    remedy = "pass the folder with --guides"
    folder = configured_path(root, config, path, "guides.path", remedy)
    if config:
        if not folder.is_dir():
            raise ConfigError(f"{config}: guides.path: {folder} is not a folder")
        return folder
    tree = Tree(root.resolve(), [])
    if not tree.folder(PurePosixPath(path).as_posix()):
        reason = tree.problems[0].reason if tree.problems else "not a folder"
        raise ConfigError(f"guides.path: {path!r}: {reason}")
    return folder


def _repository_of(folder: Path, root: Path | None) -> Path | None:
    """The repository that holds the folder; a clone inside it, such as a wiki, is not part."""
    if root is None:
        return None
    root = root.resolve()
    if not folder.is_relative_to(root) or (folder != root and (folder / ".git").exists()):
        return None
    return root


def _page_files(tree: Tree) -> dict[str, str]:
    """The files that can be guides: their names without `.md` by page key, in order."""
    found: dict[str, str] = {}
    names = (
        name
        for name, is_folder in tree.children("")
        if not is_folder and name.lower().endswith(_SUFFIX) and not name.startswith("_")
    )
    for name in sorted(names, key=lambda name: (name.casefold(), name)):
        stem = name[: -len(_SUFFIX)]
        if page_key(stem) in found:
            tree.report(name, f"same page name as {found[page_key(stem)]}{_SUFFIX}, not published")
        else:
            found[page_key(stem)] = stem
    return found


def _listed_sections(
    tree: Tree, files: dict[str, str], attached: dict[str, None]
) -> list[tuple[str, list[tuple[str, str]]]]:
    """The sections of the sidebar, each with the file name and label of its pages."""
    try:
        text = tree.text(SIDEBAR)
    except FileError as error:
        tree.report(SIDEBAR, str(error))
        return []
    sections: list[tuple[str, list[tuple[str, str]]]] = [("", [])]
    listed: set[str] = set()
    for line in lines(_without_comments(text)):
        if line.fenced:
            continue
        links = list(_LINK.finditer(line.text))
        if not links:
            title = _section_title(line.text.strip())
            if title:
                sections.append((title, []))
            continue
        for link in links:
            target, label = _target(link)
            if target is None:
                continue
            name = files.get(page_key(target))
            if name is None:
                tree.report(SIDEBAR, f"lists {target!r}, which is not a page of the folder")
            elif name not in listed:
                listed.add(name)
                sections[-1][1].append((name, label))
    for name in files.values():
        if name not in listed and name not in attached:
            tree.report(f"{name}{_SUFFIX}", f"not listed in {SIDEBAR}, not published")
    return sections


def _without_comments(text: str) -> str:
    """The text without its HTML comments, scanned once however many are left open."""
    first, *rest = text.split("<!--")
    return first + "".join(part.partition("-->")[2] for part in rest)


def _section_title(line: str) -> str:
    """The title a line of the sidebar gives, as a heading or in bold; empty for any other."""
    bold = _BOLD.match(line)
    return plain_text(bold[2]) if bold else heading_text(line)


def _target(link: re.Match[str]) -> tuple[str | None, str]:
    """The page a link of the sidebar names, None for one that leaves the wiki, and its label."""
    if link["first"] is not None:
        label = link["first"]
        address = (link["second"] or label).strip()
        external = _WEB.match(address)
    else:
        label = link["label"]
        address = link["address"].strip("<>")
        external = _SCHEME.match(address)
    path = unquote(address.partition("#")[0])
    if external or not path:
        return None, ""
    return path, plain_text(label)


def _guide(tree: Tree, name: str, label: str | None) -> Guide | None:
    try:
        text = tree.text(f"{name}{_SUFFIX}")
    except FileError as error:
        tree.report(f"{name}{_SUFFIX}", str(error))
        return None
    heading, body = split_title(_without_front_matter(text))
    # A file name that is not UTF-8 carries characters that no page can be written with.
    title = clean(label or heading or name.replace("-", " "))
    return Guide(name, title, body, heading)


def _without_front_matter(text: str) -> str:
    """The text without the YAML block that opens it; two rules around prose are not one."""
    found = split_front_matter(text)
    if found.data is None or (found.error and not found.data):
        return text
    return found.body
