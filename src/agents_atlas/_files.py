"""Reads the files of a repository without leaving it.

A repository may come from someone else. Symbolic links are never followed, a path that leaves the
repository is refused, and hidden and cache files are ignored.
"""

import os
import stat
from collections.abc import Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from ._unicode import clean
from .model import Problem

MAX_FILE_BYTES = 2_000_000
_IGNORED_NAMES = frozenset({"__pycache__", "node_modules", "Thumbs.db"})
_IGNORED_SUFFIXES = (".pyc", ".pyo")


class FileError(Exception):
    """A file that cannot be used; the message is the reason reported in `problems`."""


def is_ignored(name: str) -> bool:
    """Whether a file or folder name is hidden or a cache."""
    return name.startswith(".") or name in _IGNORED_NAMES or name.endswith(_IGNORED_SUFFIXES)


@dataclass(slots=True)
class Tree:
    """The files of one repository folder, with the problems met while reading them."""

    root: Path
    """Resolved folder that nothing is read outside of."""
    problems: list[Problem]
    plugin: str | None = None
    """Name put on the problems, for a tree of another repository."""
    exclude: Sequence[str] = field(default=())
    """Glob patterns of paths from the root; `*` also matches `/`."""
    _reported: set[tuple[str, str, str | None]] = field(default_factory=set, init=False, repr=False)
    """What this tree put in `problems`: looking it up there would get slower with each one."""

    def report(self, path: str, reason: str) -> None:
        """Record a problem of the file at `path`."""
        problem = Problem(clean(path), clean(reason), self.plugin)
        key = (problem.path, problem.reason, problem.plugin)
        if key not in self._reported:
            self._reported.add(key)
            self.problems.append(problem)

    def excluded(self, path: str) -> bool:
        """Whether an exclude pattern matches `path` or a folder above it."""
        parts = PurePosixPath(path).parts
        prefixes = ("/".join(parts[:end]) for end in range(1, len(parts) + 1))
        return any(fnmatchcase(prefix, glob) for prefix in prefixes for glob in self.exclude)

    def exists(self, path: str) -> bool:
        """Whether something, a broken link included, is at `path`."""
        return os.path.lexists(self.root / path)

    def info(self, path: str) -> os.stat_result | None:
        """Stat of `path`, or None when it is missing, leaves the root or goes through a link."""
        try:
            return self._stat(path)
        except (FileError, OSError, ValueError):
            return None

    def folder(self, path: str) -> bool:
        """Whether `path` is a real folder inside the root; a link or an escape is reported."""
        try:
            return stat.S_ISDIR(self._stat(path).st_mode)
        except FileNotFoundError:
            return False
        except OSError as error:
            # `str(error)` would put the local absolute path in the model.
            self.report(path, f"unreadable: {error.strerror or type(error).__name__}")
            return False
        except (FileError, ValueError) as error:
            self.report(path, str(error))
            return False

    def data(self, path: str, limit: int = MAX_FILE_BYTES) -> bytes:
        """Return the bytes of the file at `path`.

        Raises:
            FileError: It is missing, a link, not a regular file or larger than `limit`.
        """
        try:
            found = self._stat(path)
            if not stat.S_ISREG(found.st_mode):
                raise FileError("not a regular file")
            if found.st_size > limit:
                raise FileError(f"larger than {limit} bytes")
            return (self.root / path).read_bytes()
        except FileNotFoundError as error:
            raise FileError("file not found") from error
        except OSError as error:
            raise FileError(f"unreadable: {error.strerror or type(error).__name__}") from error
        except ValueError as error:
            raise FileError("not a usable file name") from error

    def text(self, path: str) -> str:
        """Return the UTF-8 text of the file at `path`, with Unix line ends and no BOM.

        Raises:
            FileError: It is missing, a link, not a regular file, too large or not UTF-8.
        """
        content = self.data(path)
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise FileError("not UTF-8 text") from error
        return text.replace("\r\n", "\n")

    def children(self, path: str) -> list[tuple[str, bool]]:
        """List `(name, is_folder)` of the usable entries of a folder, sorted by name.

        Hidden, cache and excluded entries are left out; links are reported and left out.
        """
        if path and not self.folder(path):
            return []
        try:
            with os.scandir(self.root / path) as found:
                entries = sorted(found, key=lambda entry: entry.name)
        except OSError as error:
            self.report(path or ".", f"unreadable: {error.strerror or type(error).__name__}")
            return []
        usable = []
        for entry in entries:
            child = f"{path}/{entry.name}" if path else entry.name
            if is_ignored(entry.name) or self.excluded(child):
                continue
            if entry.is_symlink():
                self.report(child, "symbolic link, not followed")
            else:
                usable.append((entry.name, entry.is_dir(follow_symlinks=False)))
        return usable

    def files_below(self, path: str) -> list[str]:
        """List every usable file below a folder, as paths relative to it."""
        found: list[str] = []
        pending = [""]
        while pending:
            below = pending.pop()
            here = "/".join(part for part in (path, below) if part)
            for name, is_folder in self.children(here):
                relative = f"{below}/{name}" if below else name
                (pending if is_folder else found).append(relative)
        return sorted(found)

    def _stat(self, path: str) -> os.stat_result:
        """Stat `path` without following a link anywhere below the root."""
        parts = PurePosixPath(path).parts
        if "\0" in path or PurePosixPath(path).is_absolute() or ".." in parts:
            raise FileError("path leaves the repository")
        current = self.root
        found = current.stat()
        for part in parts:
            current = current / part
            found = current.lstat()
            if stat.S_ISLNK(found.st_mode):
                raise FileError("symbolic link, not followed")
        return found
