import json
import unittest

from agents_atlas.render._home import short_description
from helpers import MARKETPLACE, marketplace
from render.support import (
    FULL_FILES,
    LOOSE_FILES,
    MIXED_FILES,
    RICH_FILES,
    SiteCase,
    read_page,
)


class HomeTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.page = read_page(self.build(RICH_FILES), "index.html")

    def row(self, path: str):
        return self.page.find("li", data_row=path)[0]

    def test_each_row_carries_the_services_it_reaches(self):
        access = json.loads(self.row("skills/pack-it.html").attrs["data-access"])

        self.assertEqual(sorted(access), ["Email", "Notion"])

    def test_an_agent_says_who_calls_it(self):
        self.assertIn("Called by 1 skill", self.row("agents/weigher.html").text)
        self.assertIn("No skill calls it", self.row("agents/free.html").text)

    def test_a_skill_counts_what_it_uses(self):
        self.assertIn("2 agents1 file1 script", self.row("skills/pack-it.html").text)
        self.assertIn("Instructions only", self.row("skills/label.html").text)

    def test_a_plugin_from_elsewhere_names_its_repository(self):
        page = read_page(self.build(FULL_FILES), "index.html")

        self.assertIn("https://github.com/acme/far", page.hrefs())
        self.assertIn("acme/far", page.text())

    def test_the_opening_of_a_description_stops_at_its_first_break(self):
        for description in ("Packs: all.", "Packs — all.", "Packs. All.", "Packs"):
            with self.subTest(description=description):
                self.assertEqual(short_description(description), "Packs.")
        self.assertEqual(short_description(None), "")

    def test_a_marketplace_without_a_remote_offers_no_command(self):
        site = self.build({MARKETPLACE: marketplace(name="bare")}, repository=None)

        self.assertEqual(read_page(site, "index.html").find("div", cls="install"), [])


class SkillFolderHomeTests(SiteCase):
    def test_folders_are_counted_apart_and_listed_as_folders(self):
        page = read_page(self.build(MIXED_FILES), "index.html")

        totals = page.find("ul", cls="totals")[0].text.split()
        self.assertEqual(totals[:5], ["1", "plugin", "2", "skill", "folders"])
        self.assertEqual(len(page.find("span", cls="folder")), 2)
        self.assertIn("Open the folder page", page.text())
        self.assertIn("Design templates 2 skills", page.text())
        self.assertNotIn("0 agents", page.text())

    def test_a_site_of_only_folders_says_nothing_of_plugins(self):
        page = read_page(self.build(LOOSE_FILES), "index.html")

        self.assertNotIn("plugin", page.find("div", cls="wide")[0].text.lower())
        self.assertNotIn("plugin", page.find("div", cls="side-body")[0].text.lower())
        self.assertEqual(page.find("div", cls="install"), [])
        self.assertIn("2 skill folders", page.find("footer")[0].text)


if __name__ == "__main__":
    unittest.main()
