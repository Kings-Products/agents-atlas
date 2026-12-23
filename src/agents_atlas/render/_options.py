"""Options of a site build."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

PRODUCT_NAME = "Agents Atlas"
"""The generator. The sidebar shows it as text, in `templates/partials/brand.html`."""


class Style(StrEnum):
    """Built-in style sheets."""

    DEFAULT = "default"


class OptionsError(ValueError):
    """An option points to something that cannot be used."""


@dataclass(frozen=True, slots=True)
class SiteOptions:
    """Everything that shapes the generated site besides the model itself.

    Attributes:
        style: A built-in style name, or a CSS file loaded after the default sheet.
        site_name: Title of the site; the marketplace or plugin name when None.
        base_url: Prefix for every internal link and asset, for hosts serving the site elsewhere.
    """

    style: str | Path = Style.DEFAULT
    site_name: str | None = None
    base_url: str | None = None
