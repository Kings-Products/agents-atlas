import unittest

from helpers import MARKETPLACE, PLUGIN, agent, manifest, marketplace
from render.support import FULL_FILES, RICH_FILES, SiteCase, read_page


class PluginPageTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(RICH_FILES)
        self.page = read_page(self.site, "plugins/pack.html")

    def section(self, ident: str) -> str:
        (found,) = self.page.find("section", id=ident)
        return " ".join(found.text.split())

    def test_the_sections_are_in_reading_order(self):
        self.assertEqual(
            self.page.sections(), ["install", "map", "skills", "agents", "permissions", "evals"]
        )

    def test_permissions_list_each_service_and_the_agents_with_every_tool(self):
        permissions = self.section("permissions")

        self.assertIn("EmailReads and writes emailweigher", permissions)
        self.assertIn("Every toolNo list of tools, so all of the sessionfree", permissions)
        self.assertNotIn("idle", permissions)
        self.assertLess(permissions.index("Email"), permissions.index("Web"))

    def test_only_the_evals_of_no_item_are_on_the_plugin(self):
        evals = self.section("evals")

        self.assertIn("The whole depot", evals)
        self.assertNotIn("It weighs first", evals)
        self.assertIn("Evals 1", evals)

    def test_a_plugin_with_no_way_to_install_shows_no_command(self):
        site = self.build(FULL_FILES, repository=None)

        self.assertNotIn("install", read_page(site, "plugins/cafe.html").sections())

    def test_a_plugin_that_was_not_read_says_so(self):
        site = self.build(FULL_FILES)

        self.assertIn("were not read", read_page(site, "plugins/far.html").text())

    def test_a_lone_plugin_without_agents_has_no_agent_table(self):
        site = self.build(
            {
                MARKETPLACE: marketplace({"name": "solo", "source": "./"}),
                PLUGIN: manifest("solo"),
                "agents/a.md": agent("a", extra="tools: Read\n"),
            }
        )

        self.assertNotIn("skills", read_page(site, "plugins/solo.html").sections())


if __name__ == "__main__":
    unittest.main()
