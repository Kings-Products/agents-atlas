"""The images of the guides, copied into the site."""

from pathlib import Path, PurePosixPath, PureWindowsPath

from .._files import FileError, Tree, is_ignored
from ._links import GUIDES_DIR, safe_name

MAX_IMAGE_BYTES = 10_000_000
# No SVG: opened by its address, it can run scripts in the origin of the site.
_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif"})
_DIR = f"{GUIDES_DIR}/files"


def is_absolute(path: str) -> bool:
    """Whether a decoded link could start anywhere but where it is written, on any system."""
    return path.startswith("/") or "\\" in path or bool(PureWindowsPath(path).anchor)


class GuideImages:
    """Takes the images that guides show from their folder, and from nowhere else."""

    def __init__(self, tree: Tree) -> None:
        self._tree = tree
        self._paths: dict[str, str] = {}
        self._data: dict[str, bytes] = {}
        self._taken: set[str] = set()

    def add(self, path: str, guide: str) -> str | None:
        """Take the image at `path` of the guides folder.

        Args:
            path: The source written in the guide, decoded.
            guide: File that shows the image, named if it cannot be copied.

        Returns:
            The path of the copy from the root of the site, or None.
        """
        parts = PurePosixPath(path).parts
        if path in self._paths:
            return self._paths[path]
        if any(part != ".." and is_ignored(part) for part in parts):
            return self._refuse(guide, path, "hidden file")
        if is_absolute(path):
            return self._refuse(guide, path, "absolute path or backslash")
        if PurePosixPath(path).suffix.lower() not in _SUFFIXES:
            return self._refuse(guide, path, "not a PNG, JPEG, GIF, WebP or AVIF image")
        try:
            data = self._tree.data(path, MAX_IMAGE_BYTES)
        except FileError as error:
            return self._refuse(guide, path, str(error))
        target = self._claim(safe_name(parts[-1]))
        self._paths[path] = target
        self._data[target] = data
        return target

    def write(self, output: Path) -> None:
        """Write the images taken so far into the site folder."""
        for path, data in sorted(self._data.items()):
            target = output / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

    def _refuse(self, guide: str, path: str, reason: str) -> None:
        self._tree.report(guide, f"image {path!r} not copied: {reason}")

    def _claim(self, file: str) -> str:
        """A path no other image takes, also on a disk that ignores case.

        All copies share one folder, so no name is wanted both for a file and for a folder.
        """
        name = PurePosixPath(file)
        target, number = f"{_DIR}/{name}", 1
        while target.casefold() in self._taken:
            number += 1
            target = f"{_DIR}/{name.with_stem(f'{name.stem}-{number}')}"
        self._taken.add(target.casefold())
        return target
