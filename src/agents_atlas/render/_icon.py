"""The image of the user that takes the place of the icon of the product."""

import os
from base64 import b64encode
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

from .._config import ConfigError, configured_path
from .._files import FileError, Tree
from ..reader import read_config

MAX_ICON_BYTES = 50_000
"""The icon is repeated in every page of the site."""

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_SVG_ROOT = "{http://www.w3.org/2000/svg}svg"
_MEDIA_TYPES = {".svg": "image/svg+xml", ".png": "image/png"}


@dataclass(frozen=True, slots=True)
class Icon:
    """An image embedded in the pages.

    It is never a file of the site: an SVG opened by its address can run scripts in the origin of
    the site, while the same SVG as a favicon or inside `<img>` cannot.
    """

    media_type: str
    uri: str
    """The image as a `data:` URI."""


def load_icon(root: Path, config: Path | None) -> Icon | None:
    """The icon a build asks for, or None when it asks for none.

    Args:
        root: The repository folder.
        config: Config file chosen by the user; None for the one of the repository.

    Raises:
        ConfigError: The config is invalid, or the file is missing, not allowed or not an image
            that can be an icon.
    """
    path = read_config(root, config).icon
    if path is None:
        return None
    label = f"{config}: icon" if config else "icon"
    media_type = _MEDIA_TYPES.get(PurePosixPath(path).suffix.lower())
    if not media_type:
        raise ConfigError(f"{label}: {path!r} is not an SVG or PNG file")
    data = _read(root, config, path, label)
    if not data:
        raise ConfigError(f"{label}: {path!r}: empty file")
    if not _is_image(data, media_type):
        kind = "SVG" if media_type == "image/svg+xml" else "PNG"
        raise ConfigError(f"{label}: {path!r}: the content is not a valid {kind}")
    return Icon(media_type, f"data:{media_type};base64,{b64encode(data).decode('ascii')}")


def _read(root: Path, config: Path | None, path: str, label: str) -> bytes:
    """The bytes of the icon; links are followed only for a config the user chose."""
    remedy = "name it in a file given with --config"
    file = configured_path(root, config, path, "icon", remedy)
    if config:
        # Unlike Path.is_file, it never raises, whatever the Python version.
        if not os.path.isfile(file):  # noqa: PTH113
            raise ConfigError(f"{label}: {file} is not a file")
        file = file.resolve()
        folder = file.parent
    else:
        folder = root.resolve()
    try:
        return Tree(folder, []).data(file.relative_to(folder).as_posix(), MAX_ICON_BYTES)
    except FileError as error:
        raise ConfigError(f"{label}: {path!r}: {error}") from error


def _is_image(data: bytes, media_type: str) -> bool:
    if media_type == "image/png":
        return data.startswith(_PNG_SIGNATURE)
    try:
        return ElementTree.fromstring(data).tag == _SVG_ROOT
    except (ElementTree.ParseError, LookupError, ValueError):
        return False
