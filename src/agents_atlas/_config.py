"""The `agents-atlas.yml` config of a repository."""

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from ._yaml import ParseError, load_yaml

CONFIG_NAME = "agents-atlas.yml"

_REPOSITORY = re.compile(r"[A-Za-z0-9][\w-]*/(?!\.{1,2}$)[\w.-]+", re.ASCII)
_PREFIX = re.compile(r"[\w.-]+(?: [\w.-]+)*")


class ConfigError(Exception):
    """A config file that cannot be used."""


@dataclass(frozen=True, slots=True)
class CommandRule:
    """Links the commands that start with `prefix` to the repository that holds them."""

    prefix: str
    repository: str
    folders: dict[str, str]
    """Command name (the word after the prefix) to its folder in that repository."""


@dataclass(frozen=True, slots=True)
class Config:
    """The settings of a repository."""

    commands: tuple[CommandRule, ...] = ()
    exclude: tuple[str, ...] = ()


def is_repository_name(text: str) -> bool:
    """Whether `text` has the `owner/name` form."""
    return bool(_REPOSITORY.fullmatch(text))


def find_config(root: Path) -> Path | None:
    """Return the config file at the repository root, if any.

    Raises:
        ConfigError: It is a symbolic link or not a file.
    """
    path = root / CONFIG_NAME
    if not path.is_symlink() and not path.exists():
        return None
    if path.is_symlink() or not path.is_file():
        raise ConfigError(f"{CONFIG_NAME}: not a regular file")
    return path


def load_config(path: Path | None) -> Config:
    """Read and validate a config file; no file gives the defaults.

    Raises:
        ConfigError: It is unreadable, is not valid YAML or holds something unexpected.
    """
    if path is None:
        return Config()
    try:
        data = load_yaml(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, ParseError) as error:
        raise ConfigError(f"{path}: {error}") from error
    try:
        return _config(data)
    except ConfigError as error:
        raise ConfigError(f"{path}: {error}") from error


def _config(data: Any) -> Config:
    if data is None:
        return Config()
    _check_keys(data, {"commands", "exclude"}, "the file")
    rules = tuple(
        _rule(entry, f"commands[{index}]")
        for index, entry in enumerate(_list(data.get("commands"), "commands"))
    )
    exclude = tuple(_text(item, "exclude") for item in _list(data.get("exclude"), "exclude"))
    return Config(rules, exclude)


def _rule(entry: Any, where: str) -> CommandRule:
    _check_keys(entry, {"prefix", "repository", "folders"}, where)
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
    )


def _folder(value: Any, where: str) -> str:
    folder = PurePosixPath(_text(value, where))
    if folder.is_absolute() or ".." in folder.parts:
        raise ConfigError(f"{where}: {value!r} is not a folder inside the repository")
    return folder.as_posix()


def _check_keys(data: Any, allowed: set[str], where: str) -> None:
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
    return value.strip()
