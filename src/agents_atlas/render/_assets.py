"""The static files of the site: scripts, icon, sheets, fonts and licences of what is shipped."""

import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from yaml2flow import script as graph_script
from yaml2flow import stylesheet as graph_stylesheet

from .._config import HostTheme
from ._links import ASSETS_DIR
from ._options import OptionsError, Style
from ._scope import CONTAINER, scope_css

SITE_CSS = "site.css"
GUIDES_CSS = "guides.css"
LLMS_CSS = "llms.css"
SITE_JS = "site.js"
FLOW_JS = "flow.js"
FAVICON = "favicon.svg"
DIAGRAMS_CSS = "diagrams.css"
DIAGRAMS_JS = "diagrams.js"
MERMAID_JS = "mermaid.min.js"
MERMAID_LICENSES = "mermaid"
"""How the names of the licence texts of Mermaid and of what its file holds start."""
STYLE_CSS = "style.css"
AUTOMATIONS_CSS = "automations.css"
MAPS_CSS = "maps.css"
CARDGRAPH_CSS = "cardgraph.css"
CARDGRAPH_JS = "cardgraph.js"
FONTS_DIR = "fonts"
LICENSES_DIR = "licenses"
_HOST_RESET_CSS = "host-reset.css"
_HOST_CSS = "host.css"
_HOST_JS = "host.js"

# The tokens a host page may lend its own value to.
_HOST_TOKENS = re.compile(
    r"--(font|mono|text|bg|panel|raised|hover|code|accent|accent-2|on-accent):\s*([^;]+);"
)
# A content column is narrower than its window, which the sheets of a site of its own measure.
_WIDTH_QUERY = re.compile(r"@media (\((?:max|min)-width: \d+px\))")
_HOSTED_WIDTHS = {
    "(max-width: 1100px)": "(max-width: 899px)",
    "(max-width: 860px)": "(max-width: 599px)",
    "(min-width: 861px)": "(min-width: 600px)",
    "(max-width: 720px)": "(max-width: 559px)",
    "(max-width: 640px)": "(max-width: 559px)",
    "(max-width: 600px)": "(max-width: 559px)",
}
# A drawing scrolls sideways in a column, so only a phone trades it for its list.
_DRAWING_QUERY = "@media (max-width: 1100px) {\n  .yf-map-scroll,"
_HOSTED_DRAWING_QUERY = "@container agents-atlas (max-width: 599px) {\n  .yf-map-scroll,"
# What the browser draws itself, scrollbars and form fields, follows the theme of the container.
_COLOR_SCHEME = ':root { color-scheme: light; }\n[data-theme="dark"] { color-scheme: dark; }\n'


@dataclass(frozen=True, slots=True)
class Sheets:
    """The names of the stylesheets to load, in order."""

    every: list[str]
    """Of every page."""
    drawing: list[str]
    """Of a page with a drawing of boxes and lines."""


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
    output: Path,
    custom_style: Path | None,
    guides: bool = False,
    llms: bool = False,
    diagrams: bool = False,
    automations: bool = False,
    drawings: bool = False,
    hosted: HostTheme | None = None,
    layered: bool = True,
) -> Sheets:
    """Write the assets folder.

    Args:
        output: Site folder.
        custom_style: CSS file copied next to `site.css`, or None.
        guides: Whether the site has guides, which bring their own sheet.
        llms: Whether the pages point at their Markdown, which brings its own sheet.
        diagrams: Whether some page has a diagram: only then is Mermaid part of the site.
        automations: Whether the site has automations, with their graph of cards.
        drawings: Whether some page draws boxes and lines of who calls whom.
        hosted: The theme setting when the pages go inside a host page, else None.
        layered: Whether the host's sheets are loaded in a cascade layer.

    Returns:
        The stylesheets to load.

    Raises:
        OptionsError: The custom sheet of a hosted site is not UTF-8 text.
    """
    target = output / ASSETS_DIR
    target.mkdir(parents=True, exist_ok=True)
    package = files(__package__)
    static = package.joinpath("static")
    extra = (
        # The index of the automations is drawn with the cards of this sheet.
        *((GUIDES_CSS,) if guides or automations else ()),
        *((LLMS_CSS,) if llms else ()),
        *((DIAGRAMS_CSS,) if diagrams else ()),
        *((CARDGRAPH_CSS, AUTOMATIONS_CSS) if automations else ()),
    )
    # The graph of cards and the drawings are yaml2flow's, which brings its own sheet and script.
    library = (
        {CARDGRAPH_CSS: graph_stylesheet(), CARDGRAPH_JS: graph_script()}
        if automations or drawings
        else {}
    )
    for name, text in library.items():
        _write_text(target / name, text)
    theme = (MAPS_CSS,) if drawings else ()
    for name in (SITE_CSS, *extra, *theme, SITE_JS, FLOW_JS, FAVICON):
        if name not in library:
            (target / name).write_bytes(static.joinpath(name).read_bytes())
    if diagrams:
        (target / DIAGRAMS_JS).write_bytes(static.joinpath(DIAGRAMS_JS).read_bytes())
        (target / MERMAID_JS).write_bytes(static.joinpath("vendor", MERMAID_JS).read_bytes())
    for folder, source in (
        (FONTS_DIR, static.joinpath(FONTS_DIR)),
        (LICENSES_DIR, package.joinpath(LICENSES_DIR)),
    ):
        (target / folder).mkdir(exist_ok=True)
        for item in sorted(source.iterdir(), key=lambda entry: entry.name):
            if item.name.startswith(MERMAID_LICENSES) and not diagrams:
                continue
            (target / folder / item.name).write_bytes(item.read_bytes())
    every = [SITE_CSS, *extra]
    drawing = [*every]
    if drawings:
        # With automations the library's sheet is already there; it goes before its theme.
        drawing += [*(() if automations else (CARDGRAPH_CSS,)), MAPS_CSS]
    if custom_style is not None:
        (target / STYLE_CSS).write_bytes(custom_style.read_bytes())
        every.append(STYLE_CSS)
        drawing.append(STYLE_CSS)
    if hosted is not None:
        _adapt_to_host(target, list(dict.fromkeys([*every, *drawing])), hosted, layered)
    return Sheets(every, drawing)


def _adapt_to_host(target: Path, sheets: list[str], theme: HostTheme, layered: bool) -> None:
    """Replace the sheets and the scripts of `target` with their forms for a host page.

    The sheets apply only inside the container, and the scripts see only the container.
    """
    static = files(__package__).joinpath("static")
    # What a host page needs goes after the sheets of every page and before the user's own.
    last = [name for name in sheets if name not in (STYLE_CSS, CARDGRAPH_CSS, MAPS_CSS)][-1]
    for name in sheets:
        try:
            sheet = (target / name).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as error:
            raise OptionsError(f"the style sheet {name} is not UTF-8 text: {error}") from error
        if name != STYLE_CSS:
            sheet = _hosted_widths(sheet)
        if name == SITE_CSS:
            sheet = _HOST_TOKENS.sub(r"--\1: var(--aa-\1, \2);", sheet)
        scoped = scope_css(sheet, theme)
        if name == SITE_CSS:
            scoped = static.joinpath(_HOST_RESET_CSS).read_text(encoding="utf-8") + scoped
        if name == last:
            scoped += static.joinpath(_HOST_CSS).read_text(encoding="utf-8")
            # Scoped like the sheets, so that the configured theme decides it too.
            scoped += scope_css(_COLOR_SCHEME, theme)
            if layered:
                # A host with a sticky header gives a target its own margin, in its layer.
                scoped += f"{CONTAINER} [id]:target {{ scroll-margin-top: revert-layer; }}\n"
        _write_text(target / name, scoped)
    wrapper = "((document, history) => {{\n{}}})(agentsAtlas.document, agentsAtlas.history);\n"
    for name in (SITE_JS, FLOW_JS, CARDGRAPH_JS, DIAGRAMS_JS):
        if not (target / name).is_file():
            continue
        script = wrapper.format((target / name).read_text(encoding="utf-8"))
        if name == SITE_JS:
            script = static.joinpath(_HOST_JS).read_text(encoding="utf-8") + script
        _write_text(target / name, script)


def _hosted_widths(sheet: str) -> str:
    """The sheet with its queries on the width of the window made queries on the content column."""
    sheet = sheet.replace(_DRAWING_QUERY, _HOSTED_DRAWING_QUERY)
    return _WIDTH_QUERY.sub(lambda m: f"@container agents-atlas {_HOSTED_WIDTHS[m[1]]}", sheet)


def _write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")
