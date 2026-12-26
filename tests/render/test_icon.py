import base64
import unittest
from pathlib import Path

from agents_atlas import ConfigError
from agents_atlas.render._icon import MAX_ICON_BYTES, load_icon
from helpers import PLUGIN, manifest, skill
from render.chrome import corner_colour, find_chrome, needs_chrome
from render.support import SiteCase, read_page

CHROME = find_chrome()
SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><style>rect{fill:#ff0000}'
    "@media (prefers-color-scheme:dark){rect{fill:#0000ff}}</style>"
    '<rect width="16" height="16"/></svg>'
)
PNG = b"\x89PNG\r\n\x1a\nrest"
FILES = {PLUGIN: manifest(), "skills/brew/SKILL.md": skill()}


def data_uri(media_type: str, data: bytes) -> str:
    return f"data:{media_type};base64,{base64.b64encode(data).decode()}"


class IconCase(SiteCase):
    def configure(self, path: str, data: bytes | None = None, config: Path | None = None):
        """Write a config that names `path` and, when given, the image next to the config."""
        target = config or self.root / "agents-atlas.yml"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"icon: '{path}'\n", encoding="utf-8")
        if data is not None:
            (target.parent / path).parent.mkdir(parents=True, exist_ok=True)
            (target.parent / path).write_bytes(data)


class LoadIconTests(IconCase):
    def test_no_config_or_no_key_gives_no_icon(self):
        self.assertIsNone(load_icon(self.root, None))

        self.write({"agents-atlas.yml": "exclude: []\n"})

        self.assertIsNone(load_icon(self.root, None))

    def test_an_svg_or_png_becomes_a_data_uri(self):
        for name, data, media_type in (
            ("docs/a.svg", SVG.encode(), "image/svg+xml"),
            ("a.PNG", PNG, "image/png"),
        ):
            with self.subTest(name=name):
                self.configure(name, data)

                icon = load_icon(self.root, None)

                self.assertEqual(
                    (icon.media_type, icon.uri), (media_type, data_uri(media_type, data))
                )

    def test_a_file_of_the_maximum_size_is_accepted(self):
        self.configure("a.png", PNG.ljust(MAX_ICON_BYTES, b"."))

        self.assertIsNotNone(load_icon(self.root, None))

    def test_bad_files_are_refused(self):
        for name, data, message in (
            ("a.jpg", PNG, "is not an SVG or PNG file"),
            ("icon", PNG, "is not an SVG or PNG file"),
            ("missing.png", None, "file not found"),
            ("empty.png", b"", "empty file"),
            ("text.png", SVG.encode(), "not a valid PNG"),
            ("image.svg", PNG, "not a valid SVG"),
            ("html.svg", b"<html/>", "not a valid SVG"),
            ("bare.svg", b"<svg/>", "not a valid SVG"),
            ("unknown.svg", b'<?xml version="1.0" encoding="nope"?><svg/>', "not a valid SVG"),
            ("multi.svg", b'<?xml version="1.0" encoding="shift_jis"?><svg/>', "not a valid SVG"),
            ("big.png", PNG.ljust(MAX_ICON_BYTES + 1, b"."), f"larger than {MAX_ICON_BYTES} bytes"),
        ):
            with self.subTest(name=name):
                self.configure(name, data)

                with self.assertRaisesRegex(ConfigError, f"icon: .*{message}"):
                    load_icon(self.root, None)

    def test_the_repository_config_cannot_name_a_file_outside_it(self):
        (self.tmp / "out.png").write_bytes(PNG)
        (self.root / "link.png").symlink_to(self.tmp / "out.png")
        (self.root / "folder").symlink_to(self.tmp)
        for name, message in (
            ("../out.png", "outside the repository"),
            (str(self.tmp / "out.png"), "outside the repository"),
            ("link.png", "symbolic link"),
            ("folder/out.png", "symbolic link"),
        ):
            with self.subTest(name=name):
                self.configure(name)

                with self.assertRaisesRegex(ConfigError, message):
                    load_icon(self.root, None)

    def test_a_chosen_config_can_name_any_file(self):
        (self.tmp / "out.png").write_bytes(PNG)
        config = self.tmp / "settings" / "atlas.yml"
        config.parent.mkdir()
        (config.parent / "link.png").symlink_to(self.tmp / "out.png")
        for name in ("../out.png", str(self.tmp / "out.png"), "link.png"):
            with self.subTest(name=name):
                self.configure(name, config=config)

                self.assertEqual(load_icon(self.root, config).uri, data_uri("image/png", PNG))

    def test_a_chosen_config_reports_a_missing_file_by_its_name(self):
        config = self.tmp / "atlas.yml"
        self.configure("nowhere.png", config=config)

        with self.assertRaisesRegex(ConfigError, "atlas.yml: icon: .*nowhere.png is not a file"):
            load_icon(self.root, config)

    def test_a_chosen_config_reports_a_name_the_system_refuses(self):
        config = self.tmp / "atlas.yml"
        self.configure(f"{'a' * 300}.png", config=config)

        with self.assertRaisesRegex(ConfigError, "is not a file"):
            load_icon(self.root, config)


class IconSiteTests(IconCase):
    def build_with_icon(self) -> Path:
        self.configure("docs/icon.svg", SVG.encode())
        model = self.read(FILES, repository="acme/tools")
        return self.build_model(model, icon=load_icon(self.root, None))

    def test_every_page_shows_the_icon_in_the_tab_and_the_sidebar(self):
        site = self.build_with_icon()

        uri = data_uri("image/svg+xml", SVG.encode())
        for path in ("index.html", "flow.html", "icons.html"):
            with self.subTest(path=path):
                page = read_page(site, path)

                [link] = page.find("link", rel="icon")
                self.assertEqual((link.attrs["type"], link.attrs["href"]), ("image/svg+xml", uri))
                [image] = page.find("img")
                self.assertEqual((image.attrs["src"], image.attrs["alt"]), (uri, ""))
                self.assertEqual((image.attrs["width"], image.attrs["height"]), ("20", "20"))

    def test_the_icon_is_not_a_file_of_the_site_and_the_sheets_do_not_change(self):
        plain = self.tree(self.build(FILES))

        with_icon = self.tree(self.build_with_icon())

        self.assertEqual(set(with_icon), set(plain))
        for path in plain:
            if not path.endswith(".html"):
                self.assertEqual(with_icon[path], plain[path], path)


@needs_chrome
class IconBrowserTests(IconCase):
    def test_an_svg_follows_the_theme_picked_on_the_site(self):
        self.configure("icon.svg", SVG.encode())
        model = self.read(FILES)
        site = self.build_model(model, icon=load_icon(self.root, None))
        # The image is moved over the corner that is read.
        cover = (
            "document.head.insertAdjacentHTML('beforeend', '<style>.brand img"
            "{position:fixed;left:0;top:0;width:40px!important;height:40px;z-index:99}</style>');"
        )
        for theme, colour in (("light", (255, 0, 0)), ("dark", (0, 0, 255))):
            with self.subTest(theme=theme):
                script = f"localStorage.setItem('agents-atlas-theme', '{theme}');{cover}"

                found = corner_colour(CHROME, site / "index.html", script)

                self.assertEqual(found, colour)


if __name__ == "__main__":
    unittest.main()
