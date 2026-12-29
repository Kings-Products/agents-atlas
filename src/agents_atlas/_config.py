"""The `agents-atlas.yml` config of a repository."""

import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any

from ._unicode import clean
from ._yaml import ParseError, load_yaml

CONFIG_NAME = "agents-atlas.yml"

_REPOSITORY = re.compile(r"[A-Za-z0-9][\w-]*/(?!\.{1,2}$)[\w.-]+", re.ASCII)
_PREFIX = re.compile(r"[\w.-]+(?: [\w.-]+)*")
COMMAND_NAME = r"[a-z][\w-]*"
"""The word after a prefix that names a command."""
FOLDER_LISTS = ("skills", "agents", "slash_commands")
"""The keys that list folders outside plugins, each named as the items it holds."""
FILE_KEYS = (
    "automations",
    "commands",
    "exclude",
    "guides",
    "host",
    "icon",
    "llms",
    *FOLDER_LISTS,
)
"""The keys of the config file."""
RULE_KEYS = ("prefix", "repository", "folders", "ignore")
"""The keys of one rule of `commands`."""
GUIDES_KEYS = ("path", "home", "attach")
"""The keys of `guides`."""
AUTOMATIONS_KEYS = ("path", "groups")
"""The keys of `automations`."""
HOST_KEYS = ("group", "item", "current", "theme")
"""The keys of `host`."""
_HOST_PLACEHOLDERS = {"group": ("{items}",), "item": ("{href}", "{label}")}
FOLDER_KEYS = ("path", "name", "description")
"""The keys of one entry of `skills`, `agents` or `slash_commands`."""
HOME_GUIDES = 4
"""How many guides Home shows when `guides.home` is not given."""


class ConfigError(Exception):
    """A config file that cannot be used."""


@dataclass(frozen=True, slots=True)
class CommandRule:
    """Links the commands that start with `prefix` to the repository that holds them."""

    prefix: str
    repository: str
    folders: dict[str, str]
    """Command name (the word after the prefix) to its folder in that repository."""
    ignore: frozenset[str] = frozenset()
    """Command names that are not listed."""


@dataclass(frozen=True, slots=True)
class GuideSettings:
    """Where the hand-written guides are and how many of them Home shows."""

    path: str | None = None
    """Folder of Markdown, relative to the folder of the config file; None takes `--guides`."""
    home: bool | int = HOME_GUIDES
    """True for every guide, False for none, a number for the first ones."""
    attach: dict[str, tuple[str, ...]] = field(default_factory=dict)
    """Skill, agent or command to the pages that its own page shows.

    A key is `name`, `plugin/name` or `plugin/<skills|agents|commands>/name`.
    """


@dataclass(frozen=True, slots=True)
class ItemFolder:
    """A folder of skills, agents or slash commands that are outside any plugin."""

    path: str
    """Folder of the repository, relative to its root; empty for the root."""
    name: str | None = None
    """None takes the folder's name."""
    description: str | None = None


class HostTheme(StrEnum):
    """Which theme the pages inside a host site take."""

    AUTO = "auto"
    """Dark when the host marks dark on `html` or `body`, else light."""
    LIGHT = "light"
    DARK = "dark"


@dataclass(frozen=True, slots=True)
class HostConfig:
    """What `host:` holds: how the pages fit into an existing site."""

    group: str | None = None
    """Markup of a menu group, with `{items}`; None for a nested list."""
    item: str | None = None
    """Markup of a menu entry, with `{href}` and `{label}`."""
    current: str = "current"
    """Class that `{class}` becomes on the current entry and its group."""
    theme: HostTheme = HostTheme.AUTO


@dataclass(frozen=True, slots=True)
class Config:
    """The settings of a repository."""

    commands: tuple[CommandRule, ...] = ()
    exclude: tuple[str, ...] = ()
    guides: GuideSettings | None = None
    icon: str | None = None
    """Image that replaces the icon of the product, relative to the folder of the config file."""
    skills: tuple[ItemFolder, ...] = ()
    agents: tuple[ItemFolder, ...] = ()
    slash_commands: tuple[ItemFolder, ...] = ()
    llms: bool = True
    """Whether the site is also published as Markdown, with `llms.txt`."""
    automations: str | None = None
    """Folder of automation files, relative to the folder of the config file."""
    automation_groups: tuple[str, ...] = ()
    """The order the groups of automations are listed in."""
    host: HostConfig = HostConfig()
    """How the pages fit into an existing site, with `--host-page`."""

    @property
    def lists_folders(self) -> bool:
        """Whether the config says where items outside plugins are."""
        return any(getattr(self, key) for key in FOLDER_LISTS)


def is_repository_name(text: str) -> bool:
    """Whether `text` has the `owner/name` form."""
    return bool(_REPOSITORY.fullmatch(text))


def load_config(path: Path) -> Config:
    """Read and validate a config file the user chose.

    Raises:
        ConfigError: It is unreadable, is not valid YAML or holds something unexpected.
    """
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path}: {error}") from error
    return parse_config(text, str(path))


def configured_path(root: Path, config: Path | None, path: str, key: str, remedy: str) -> Path:
    """Where a path written in a config points.

    A config the user chose may point anywhere. The one inside the repository may come from
    someone else, so it cannot publish files from outside the repository. Links are for the
    caller to refuse, when it reads what is there.

    Args:
        root: The repository folder.
        config: Config file chosen by the user; None for the one of the repository.
        path: The path, relative to the folder of the config file.
        key: Name of the setting in the error.
        remedy: What the error tells to do about a path outside the repository.

    Raises:
        ConfigError: The config of the repository names a path outside it.
    """
    if config:
        return config.parent / path
    inside = PurePosixPath(path)
    if inside.is_absolute() or ".." in inside.parts:
        raise ConfigError(f"{key}: {path!r} is outside the repository; {remedy}")
    return root.resolve() / inside


def parse_config(text: str, label: str) -> Config:
    """Validate the text of a config file.

    Args:
        text: The content.
        label: Name of the file in the errors.

    Raises:
        ConfigError: It is not valid YAML or holds something unexpected.
    """
    try:
        return _config(load_yaml(text))
    except (ConfigError, ParseError) as error:
        raise ConfigError(f"{label}: {error}") from error


def _config(data: Any) -> Config:
    if data is None:
        return Config()
    _check_keys(data, FILE_KEYS, "the file")
    rules = tuple(
        _rule(entry, f"commands[{index}]")
        for index, entry in enumerate(_list(data.get("commands"), "commands"))
    )
    exclude = tuple(_text(item, "exclude") for item in _list(data.get("exclude"), "exclude"))
    icon = data.get("icon")
    icon = None if icon is None else _text(icon, "icon")
    folders = (_item_folders(data.get(key), key) for key in FOLDER_LISTS)
    guides = _guides(data.get("guides"))
    llms = _switch(data.get("llms"), "llms")
    automations, groups = _automations(data.get("automations"))
    return Config(
        rules,
        exclude,
        guides,
        icon,
        *folders,
        llms=llms,
        automations=automations,
        automation_groups=groups,
        host=_host(data.get("host")),
    )


def _host(entry: Any) -> HostConfig:
    """The menu templates, the current class and the theme."""
    if entry is None:
        return HostConfig()
    _check_keys(entry, HOST_KEYS, "host")
    for key, value in entry.items():
        if value is not None and not isinstance(value, str):
            raise ConfigError(f"host.{key} must be a text")
        placeholders = _HOST_PLACEHOLDERS.get(key, ())
        if value is not None and any(name not in value for name in placeholders):
            raise ConfigError(f"host.{key} must hold {' and '.join(placeholders)}")
    try:
        theme = HostTheme(entry.get("theme") or HostTheme.AUTO)
    except ValueError:
        raise ConfigError(f"host.theme must be one of {', '.join(HostTheme)}") from None
    current = entry.get("current")
    current = "current" if current is None else current
    return HostConfig(entry.get("group"), entry.get("item"), current, theme)


def _automations(entry: Any) -> tuple[str | None, tuple[str, ...]]:
    """The folder of automations and the order of their groups."""
    if entry is None:
        return None, ()
    _check_keys(entry, AUTOMATIONS_KEYS, "automations")
    path = _text(entry.get("path"), "automations.path")
    listed = _list(entry.get("groups"), "automations.groups")
    groups = dict.fromkeys(_text(group, "automations.groups") for group in listed)
    return path, tuple(groups)


def _switch(value: Any, where: str) -> bool:
    """A feature that is on unless the config turns it off."""
    if value is None:
        return True
    if not isinstance(value, bool):
        raise ConfigError(f"{where} must be true or false")
    return value


def _item_folders(value: Any, key: str) -> tuple[ItemFolder, ...]:
    folders: dict[str, ItemFolder] = {}
    for index, entry in enumerate(_list(value, key)):
        folder = _item_folder(entry, f"{key}[{index}]")
        if folder.path in folders:
            raise ConfigError(f"{key}[{index}].path: {entry['path']!r} is listed twice")
        folders[folder.path] = folder
    return tuple(folders.values())


def _item_folder(entry: Any, where: str) -> ItemFolder:
    _check_keys(entry, FOLDER_KEYS, where)
    path = _folder(entry.get("path"), f"{where}.path")
    name, description = (
        None if entry.get(key) is None else _text(entry[key], f"{where}.{key}")
        for key in ("name", "description")
    )
    return ItemFolder("" if path == "." else path, name, description)


def _guides(entry: Any) -> GuideSettings | None:
    if entry is None:
        return None
    _check_keys(entry, GUIDES_KEYS, "guides")
    # An empty mapping says nothing, so it is taken as a missing path.
    path = _text(entry.get("path"), "guides.path") if "path" in entry or not entry else None
    home = entry.get("home")
    home = HOME_GUIDES if home is None else home
    # `bool` is a subclass of `int`: it is told apart before the range is checked.
    if not isinstance(home, bool) and not (isinstance(home, int) and home > 0):
        raise ConfigError("guides.home must be true, false or a number from 1")
    return GuideSettings(path, home, _attach(entry.get("attach")))


def _attach(value: Any) -> dict[str, tuple[str, ...]]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError("guides.attach must be a mapping of item name to page or pages")
    found = {}
    for key, pages in value.items():
        name = _text(key, "a key of guides.attach")
        pages = pages if isinstance(pages, list) else [pages]
        found[name] = tuple(_text(page, f"guides.attach.{name}") for page in pages)
    return found


def _rule(entry: Any, where: str) -> CommandRule:
    _check_keys(entry, RULE_KEYS, where)
    prefix = _text(entry.get("prefix"), f"{where}.prefix")
    if not _PREFIX.fullmatch(prefix):
        raise ConfigError(f"{where}.prefix must be plain words")
    repository = _text(entry.get("repository"), f"{where}.repository")
    if not is_repository_name(repository):
        raise ConfigError(f"{where}.repository must be in the form owner/name")
    folders = entry.get("folders")
    folders = {} if folders is None else folders
    if not isinstance(folders, dict):
        raise ConfigError(f"{where}.folders must be a mapping of command to folder")
    return CommandRule(
        prefix,
        repository,
        {
            _text(name, f"{where}.folders"): _folder(folder, f"{where}.folders")
            for name, folder in folders.items()
        },
        frozenset(
            _command_name(item, f"{where}.ignore")
            for item in _list(entry.get("ignore"), f"{where}.ignore")
        ),
    )


def _command_name(value: Any, where: str) -> str:
    name = _text(value, where)
    if not re.fullmatch(COMMAND_NAME, name):
        raise ConfigError(f"{where}: {value!r} is not a command name (the word after the prefix)")
    return name


def _folder(value: Any, where: str) -> str:
    folder = PurePosixPath(_text(value, where))
    if folder.is_absolute() or ".." in folder.parts:
        raise ConfigError(f"{where}: {value!r} is not a folder inside the repository")
    return folder.as_posix()


def _check_keys(data: Any, allowed: tuple[str, ...], where: str) -> None:
    if not isinstance(data, dict):
        raise ConfigError(f"{where} must be a mapping")
    unknown = sorted(str(key) for key in data if key not in allowed)
    if unknown:
        raise ConfigError(f"{where} has unknown keys: {', '.join(unknown)}")


def _list(value: Any, where: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigError(f"{where} must be a list")
    return value


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where} must be a non-empty text")
    return clean(value.strip())
