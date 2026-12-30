"""What every drawing of boxes and lines shares.

The library `yaml2flow` places and draws them; here
it gets the icons of the site and leaves out its own list and legend, which the pages have.
"""

import re
from dataclasses import replace
from functools import cache
from importlib.resources import files

from markupsafe import Markup
from yaml2flow import Map, MapOptions, render_map

_ICONS = ("command", "skill", "agent", "script", "hook", "out", "chevron")
_SYMBOL = re.compile(r'<symbol id="i-(\w+)"[^>]*>(.*?)</symbol>', re.DOTALL)


def draw(map_: Map, prefix: str, show_weak: bool = False) -> Markup:
    """The drawing of a map.

    Args:
        map_: What to draw, without icons.
        prefix: Unlike that of any other drawing on the page, and of the ids of its list.
        show_weak: Whether the lines that only mention start shown.
    """
    options = MapOptions(show_weak=show_weak, listing=False, legend=False)
    return render_map(
        replace(map_, icons=_icons()), prefix=f"draw-{prefix}", options=options
    ).drawing


@cache
def _icons() -> dict[str, str]:
    """The icons of the sprite of the pages, for the sprite of a drawing."""
    sprite = files(__package__).joinpath("templates/partials/sprite.html")
    return {
        name: f'<g stroke-width="2">{content}</g>'
        for name, content in _SYMBOL.findall(sprite.read_text(encoding="utf-8"))
        if name in _ICONS
    }
