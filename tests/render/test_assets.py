import re
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path

from agents_atlas._config import HostTheme
from agents_atlas.render._assets import resolve_style, write_assets
from agents_atlas.render._options import OptionsError, Style


def _css(name: str = "site.css") -> str:
    return files("agents_atlas.render").joinpath("static", name).read_text(encoding="utf-8")


def _tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9A-Fa-f]{6})", block))


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first: str, second: str) -> float:
    high, low = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class ContrastTests(unittest.TestCase):
    BACKGROUNDS = ("--bg", "--panel", "--raised", "--hover", "--code", "--picked")
    TEXTS = (
        "--text",
        "--soft",
        "--muted",
        "--skill",
        "--agent",
        "--plugin",
        "--script",
        "--command",
        "--hook",
    )

    def setUp(self):
        css = _css()
        light = _tokens(css[css.index(":root") : css.index('[data-theme="dark"]')])
        dark = _tokens(css[css.index('[data-theme="dark"]') : css.index("/* ---------- 2.")])
        self.themes = {"light": light, "dark": {**light, **dark}}

    def test_every_text_color_reaches_4_5_on_every_background_in_both_themes(self):
        for theme, tokens in self.themes.items():
            for color in self.TEXTS:
                for background in self.BACKGROUNDS:
                    with self.subTest(theme=theme, color=color, background=background):
                        self.assertGreaterEqual(contrast(tokens[color], tokens[background]), 4.5)

    def test_the_border_of_controls_reaches_3_where_controls_sit_in_both_themes(self):
        for theme, tokens in self.themes.items():
            for background in ("--bg", "--panel", "--raised", "--hover", "--code"):
                with self.subTest(theme=theme, background=background):
                    self.assertGreaterEqual(contrast(tokens["--strong"], tokens[background]), 3.0)

    def test_the_lines_of_a_drawing_reach_3_where_drawings_sit_in_both_themes(self):
        for theme, tokens in self.themes.items():
            for background in ("--bg", "--panel"):
                with self.subTest(theme=theme, background=background):
                    self.assertGreaterEqual(contrast(tokens["--wire"], tokens[background]), 3.0)

    def test_the_colour_of_commands_is_none_of_the_other_types(self):
        for theme, tokens in self.themes.items():
            with self.subTest(theme=theme):
                types = ("--skill", "--agent", "--plugin", "--script", "--command", "--hook")
                self.assertEqual(len({tokens[name] for name in types}), len(types))

    def test_a_focused_line_is_drawn_apart_from_the_others(self):
        # The library outlines a focused line with this colour.
        self.assertIn("--yf-focus: var(--accent)", _css("maps.css"))

    def test_the_contrast_formula_matches_the_known_extremes(self):
        self.assertAlmostEqual(contrast("#000000", "#FFFFFF"), 21.0)


class ResolveStyleTests(unittest.TestCase):
    def test_the_default_style_needs_no_extra_file(self):
        self.assertIsNone(resolve_style(Style.DEFAULT))

    def test_a_name_that_is_not_a_style_or_a_file_is_refused(self):
        with self.assertRaisesRegex(OptionsError, "nope"):
            resolve_style("nope")


class WriteAssetsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name) / "site"

    def test_the_sheet_script_fonts_and_licences_are_written(self):
        sheets = write_assets(self.output, None)

        assets = self.output / "assets"
        self.assertEqual((sheets.every, sheets.drawing), (["site.css"], ["site.css"]))
        self.assertEqual(list(assets.glob("cardgraph.*")), [])
        self.assertTrue((assets / "site.js").is_file())
        self.assertTrue((assets / "flow.js").is_file())
        self.assertTrue((assets / "favicon.svg").is_file())
        self.assertEqual(len(list((assets / "fonts").glob("*.woff2"))), 3)
        self.assertEqual(
            sorted(p.name for p in (assets / "licenses").iterdir()),
            [
                "OFL-jetbrains-mono.txt",
                "OFL-public-sans.txt",
                "lobehub-icons.txt",
                "lucide.txt",
            ],
        )

    def test_every_font_the_sheet_names_is_shipped(self):
        write_assets(self.output, None)

        for name in re.findall(r"url\((fonts/[^)]+)\)", _css()):
            self.assertTrue((self.output / "assets" / name).is_file(), name)

    def test_the_sheet_loads_nothing_from_the_network(self):
        self.assertNotRegex(_css(), r"url\(\s*['\"]?(https?:)?//|@import")

    def test_a_custom_sheet_is_copied_and_listed_after_the_default_one(self):
        custom = self.output.parent / "mine.css"
        custom.write_text(":root { --accent: red; }", encoding="utf-8")

        sheets = write_assets(self.output, custom)

        self.assertEqual(sheets.every, ["site.css", "style.css"])
        self.assertEqual((self.output / "assets/style.css").read_text(), custom.read_text())

    def test_the_sheets_of_a_drawing_go_between_those_of_every_page_and_the_custom_one(self):
        custom = self.output.parent / "mine.css"
        custom.write_text("", encoding="utf-8")

        sheets = write_assets(self.output, custom, drawings=True)

        self.assertEqual(sheets.drawing, ["site.css", "cardgraph.css", "maps.css", "style.css"])
        self.assertEqual(sheets.every, ["site.css", "style.css"])
        self.assertTrue((self.output / "assets/cardgraph.js").is_file())


class AutomationAssetsTests(unittest.TestCase):
    def test_the_cards_of_the_automations_keep_their_sheet_without_guides(self):
        with tempfile.TemporaryDirectory() as tmp:
            sheets = write_assets(Path(tmp) / "site", None, automations=True)

        self.assertIn("guides.css", sheets.every)


class HostedAssetsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name) / "site"

    def write(self, **options) -> list[str]:
        sheets = write_assets(self.output, None, hosted=HostTheme.AUTO, **options)
        return list(dict.fromkeys([*sheets.every, *sheets.drawing]))

    def read(self, name: str) -> str:
        return (self.output / "assets" / name).read_text(encoding="utf-8")

    def test_no_sheet_measures_the_window(self):
        sheets = self.write(guides=True, llms=True, diagrams=True, automations=True, drawings=True)

        for name in sheets:
            self.assertNotRegex(self.read(name), r"@media \((max|min)-width", name)
        self.assertIn("@container agents-atlas (max-width: 599px)", self.read("site.css"))

    def test_a_stacked_drawing_with_nothing_below_keeps_its_space_only_in_a_host_page(self):
        self.write(automations=True)

        self.assertRegex(
            self.read("automations.css"),
            r"@container agents-atlas \(max-width: 559px\) \{\s*"
            r"\.agents-atlas \.automation-page > #graph:has\(\+ #cards\) \{ margin-bottom:",
        )

    def test_every_script_receives_the_document_of_the_container(self):
        self.write(diagrams=True, automations=True)

        for name in ("site.js", "flow.js", "cardgraph.js", "diagrams.js"):
            self.assertIn("((document, history) => {", self.read(name), name)
        self.assertIn("window.agentsAtlas =", self.read("site.js"))


if __name__ == "__main__":
    unittest.main()
