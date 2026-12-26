"""Options of a site build."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ._icon import Icon
from ._wiki import Guides

PRODUCT_NAME = "Agents Atlas"
"""The generator, named in the title of Home. Its icon is in `static/favicon.svg`,
unless the options bring another one."""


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
        site_name: Title of the site; the name of the marketplace, plugin or folder when None.
        base_url: Prefix for every internal link and asset, for hosts serving the site elsewhere.
        guides: Hand-written pages that become part of the site.
        icon: Image that replaces the icon of the product.
        llms: Whether every page is also published as Markdown, with `llms.txt`.
    """

    style: str | Path = Style.DEFAULT
    site_name: str | None = None
    base_url: str | None = None
    guides: Guides | None = None
    icon: Icon | None = None
    llms: bool = True
