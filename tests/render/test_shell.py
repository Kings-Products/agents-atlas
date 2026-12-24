import re
import unittest
from unittest import mock

from agents_atlas.render import _shell
from helpers import MARKETPLACE, PLUGIN, manifest, marketplace, skill
from render.support import (
    COMMAND_FILES,
    FULL_FILES,
    LOOSE_FILES,
    MIXED_FILES,
    SiteCase,
    read_page,
)


class ShellTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(FULL_FILES)

    def test_the_tree_holds_the_items_of_the_open_plugin_only(self):
        page = read_page(self.site, "skills/cafe.brew.html")

        lists = [e.text for e in page.find("li", cls="tree-plugin")]
        self.assertIn("taste", lists[0])
        self.assertNotIn("grinder", lists[1])

    def test_the_current_page_is_marked_once(self):
        current = [
            e.attrs["href"]
            for e in read_page(self.site, "skills/taste.html").find("a", aria_current="page")
        ]

        self.assertEqual(current, ["taste.html"])

    def test_a_plugin_page_is_marked_in_the_tree(self):
        current = read_page(self.site, "plugins/cafe.html").find("a", aria_current="page")

        self.assertEqual([e.attrs["href"] for e in current], ["cafe.html"])

    def test_every_page_of_the_tree_marks_its_own_link_and_no_other(self):
        for path in sorted(p for p in self.site.rglob("*.html") if p.parent != self.site):
            with self.subTest(page=path.name):
                page = read_page(self.site, str(path.relative_to(self.site)))

                current = page.find("a", aria_current="page")

                self.assertEqual([e.attrs["href"] for e in current], [path.name])

    def test_the_current_page_is_marked_under_a_base_url_that_html_escapes(self):
        site = self.build(FULL_FILES, base_url="https://example.com/a&b")

        current = read_page(site, "skills/taste.html").find("a", aria_current="page")

        self.assertEqual(
            [e.attrs["href"] for e in current], ["https://example.com/a&b/skills/taste.html"]
        )

    def test_the_title_and_footer_name_the_site_and_its_repository(self):
        home = read_page(self.site, "index.html")
        page = read_page(self.site, "skills/taste.html")

        self.assertEqual(home.find("title")[0].text, "shop · Agents Atlas")
        self.assertEqual(page.find("title")[0].text, "taste · shop")
        self.assertIn("https://github.com/acme/tools", home.hrefs())

    def test_the_sidebar_names_the_site_beside_the_icon_of_the_product(self):
        brand = read_page(self.site, "skills/taste.html").find("a", cls="brand")[0]
        favicon = (self.site / "assets/favicon.svg").read_text(encoding="utf-8")

        html = (self.site / "skills/taste.html").read_text(encoding="utf-8")
        drawn = html.split('class="brand"', 1)[1].split("</svg>", 1)[0]
        self.assertEqual(brand.text.strip(), "shop")
        self.assertEqual(re.findall(r' d="([^"]+)"', drawn), re.findall(r' d="([^"]+)"', favicon))

    def test_every_page_links_the_icon_of_the_product(self):
        links = read_page(self.site, "skills/taste.html").find("link", rel="icon")

        self.assertEqual([link.attrs["href"] for link in links], ["../assets/favicon.svg"])


class TreeCacheTests(SiteCase):
    def test_the_tree_is_drawn_once_for_the_pages_of_one_folder_and_plugin(self):
        files = {PLUGIN: manifest("cafe")}
        files |= {f"skills/s{n}/SKILL.md": skill(f"s{n}") for n in range(5)}

        with mock.patch.object(_shell, "_tree_plugin", wraps=_shell._tree_plugin) as drawn:
            self.build(files)

        # The pages of the root, the plugin's page and the pages of its five skills.
        self.assertEqual(drawn.call_count, 3)


class SkillFolderShellTests(SiteCase):
    def test_the_tree_shows_a_folder_with_its_icon_and_skills(self):
        site = self.build(LOOSE_FILES)
        page = read_page(site, "skills/card-grid.html")

        first = page.find("li", cls="tree-plugin")[0]
        self.assertIn("hero-banner", first.text)
        self.assertEqual(page.find("nav", aria_label="Skill folders")[0].tag, "nav")
        self.assertIn('<symbol id="i-folder"', (site / "index.html").read_text(encoding="utf-8"))

    def test_the_tree_of_plugins_and_folders_names_both(self):
        page = read_page(self.build(MIXED_FILES), "index.html")

        self.assertEqual(len(page.find("nav", aria_label="Plugins and skill folders")), 1)

    def test_the_pages_of_a_folder_skill_name_the_folder(self):
        page = read_page(self.build(MIXED_FILES), "skills/tone.html")

        facts = page.find("dl", cls="facts")[0]
        self.assertIn("Skill folderkit", " ".join(facts.text.split()))
        self.assertIn("../folders/kit.html", page.hrefs())

    def test_a_site_without_folders_has_no_folder_icon(self):
        site = self.build(FULL_FILES)

        self.assertNotIn("i-folder", (site / "index.html").read_text(encoding="utf-8"))


class EmptyMarketplaceShellTests(SiteCase):
    def test_the_footer_of_an_empty_marketplace_counts_nothing(self):
        site = self.build({MARKETPLACE: marketplace(name="bare")})

        footer = read_page(site, "index.html").find("footer")[0]

        self.assertTrue(footer.text.startswith("bare"))
        self.assertNotIn("bare,", footer.text)
        self.assertNotIn("plugin", footer.text)

    def test_the_sidebar_of_an_empty_marketplace_has_no_tree_nor_its_label(self):
        site = self.build({MARKETPLACE: marketplace(name="bare")})

        page = read_page(site, "index.html")

        self.assertEqual(page.find("ul", cls="tree"), [])
        self.assertEqual(page.find("nav", aria_label="Plugins"), [])


class CommandShellTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(COMMAND_FILES)

    def text(self, path):
        return (self.site / path).read_text(encoding="utf-8")

    def test_the_tree_of_a_page_lists_its_commands(self):
        page = read_page(self.site, "commands/order.html")

        self.assertIn("Commands 1", " ".join(page.find("li", cls="tree-plugin")[0].text.split()))

    def test_only_a_site_with_commands_has_their_icon(self):
        self.assertIn('<symbol id="i-command"', self.text("index.html"))

        (self.root / "commands/order.md").unlink()
        files = {k: v for k, v in COMMAND_FILES.items() if not k.startswith("commands/")}
        self.site = self.build(files)

        self.assertNotIn('id="i-command"', self.text("index.html"))


if __name__ == "__main__":
    unittest.main()
