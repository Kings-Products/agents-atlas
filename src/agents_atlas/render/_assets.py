"""The static files of the site: scripts, icon, sheets, fonts and licences of what is shipped."""

from importlib.resources import files
from pathlib import Path

from ._links import ASSETS_DIR
from ._options import OptionsError, Style

SITE_CSS = "site.css"
GUIDES_CSS = "guides.css"
LLMS_CSS = "llms.css"
SITE_JS = "site.js"
FLOW_JS = "flow.js"
FAVICON = "favicon.svg"
STYLE_CSS = "style.css"
FONTS_DIR = "fonts"
LICENSES_DIR = "licenses"


def resolve_style(style: str | Path) -> Path | None:
    """The custom CSS file a style option names, or None for the built-in default.

    Raises:
        OptionsError: The value is neither a built-in style nor an existing file.
    """
    if style == Style.DEFAULT:
        return None
    path = Path(style)
    if not path.is_file():
        built_in = ", ".join(Style)
        raise OptionsError(
            f"style {str(style)!r} is neither a built-in style ({built_in}) nor a file"
        )
    return path


def write_assets(
    output: Path, custom_style: Path | None, guides: bool = False, llms: bool = False
) -> list[str]:
    """Write the assets folder.

    Args:
        output: Site folder.
        custom_style: CSS file copied next to `site.css`, or None.
        guides: Whether the site has guides, which bring their own sheet.
        llms: Whether the pages point at their Markdown, which brings its own sheet.

    Returns:
        The names of the stylesheets to load, in order.
    """
    target = output / ASSETS_DIR
    target.mkdir(parents=True, exist_ok=True)
    package = files(__package__)
    static = package.joinpath("static")
    extra = (*((GUIDES_CSS,) if guides else ()), *((LLMS_CSS,) if llms else ()))
    for name in (SITE_CSS, *extra, SITE_JS, FLOW_JS, FAVICON):
        (target / name).write_bytes(static.joinpath(name).read_bytes())
    for folder, source in (
        (FONTS_DIR, static.joinpath(FONTS_DIR)),
        (LICENSES_DIR, package.joinpath(LICENSES_DIR)),
    ):
        (target / folder).mkdir(exist_ok=True)
        for item in sorted(source.iterdir(), key=lambda entry: entry.name):
            (target / folder / item.name).write_bytes(item.read_bytes())
    sheets = [SITE_CSS, *extra]
    if custom_style is not None:
        (target / STYLE_CSS).write_bytes(custom_style.read_bytes())
        sheets.append(STYLE_CSS)
    return sheets
