import unittest

from helpers import MARKETPLACE, PLUGIN, agent, manifest, marketplace, skill
from render.support import (
    COMMAND_FILES,
    FULL_FILES,
    HOLLOW_FILES,
    LOOSE_FILES,
    MIXED_FILES,
    RICH_FILES,
    SKILLS_ONLY_FILES,
    SiteCase,
    read_page,
)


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


class UsesColumnTests(SiteCase):
    def headings(self, files: dict[str, str]) -> list[str]:
        files = {PLUGIN: manifest("solo"), **files}
        page = read_page(self.build(files), "plugins/solo.html")
        return [e.text for e in page.find("th")]

    def test_it_is_left_out_when_no_skill_uses_an_agent_or_a_script(self):
        headings = self.headings({"skills/a/SKILL.md": skill("a")})

        self.assertEqual(headings, ["Skill", "Last change"])

    def test_one_skill_that_calls_an_agent_brings_it_back_for_all(self):
        headings = self.headings(
            {
                "skills/a/SKILL.md": skill("a"),
                "skills/b/SKILL.md": skill("b", body="Call the `helper` agent.\n"),
                "agents/helper.md": agent("helper"),
            }
        )

        self.assertEqual(headings[:3], ["Skill", "Uses", "Last change"])

    def test_a_script_brings_it_back_too(self):
        headings = self.headings(
            {
                "agents-atlas.yml": "commands:\n  - {prefix: kit, repository: acme/kit}\n",
                "skills/a/SKILL.md": skill("a", body="Run `kit seal`.\n"),
            }
        )

        self.assertEqual(headings, ["Skill", "Uses", "Last change"])


class UncalledAgentTests(SiteCase):
    def said(self, files: dict[str, str]) -> list[str]:
        site = self.build({PLUGIN: manifest("solo"), "agents/a.md": agent("a"), **files})
        pages = [read_page(site, path).text() for path in ("index.html", "plugins/solo.html")]
        return [
            next(
                said
                for said in ("Nothing calls it", "No skill calls it", "No command calls it")
                if said in text
            )
            for text in pages
        ]

    def test_a_site_of_agents_only_names_no_skill(self):
        self.assertEqual(self.said({}), ["Nothing calls it"] * 2)

    def test_a_site_of_commands_and_agents_says_that_no_command_calls_it(self):
        self.assertEqual(self.said({"commands/go.md": skill("go")}), ["No command calls it"] * 2)

    def test_a_site_with_skills_says_that_no_skill_calls_it(self):
        self.assertEqual(self.said({"skills/s/SKILL.md": skill("s")}), ["No skill calls it"] * 2)


class SkillFolderPageTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(
            {
                **LOOSE_FILES,
                MARKETPLACE: marketplace({"name": "solo", "source": "./solo"}, name="shop"),
                "solo/.claude-plugin/plugin.json": manifest("solo"),
            }
        )
        self.page = read_page(self.site, "folders/Design-templates.html")

    def test_it_is_a_skill_folder_with_no_way_to_install_it(self):
        head = self.page.find("header", cls="head")[0]
        facts = self.page.find("dl", cls="facts")[0]

        self.assertEqual(self.page.find("p", cls="kind")[0].text, "Skill folder")
        self.assertIn("Where to start from.", head.text)
        self.assertEqual("".join(facts.text.split()), "Skills2")
        self.assertEqual(self.page.sections(), ["map", "skills"])
        self.assertNotIn("claude plugin", self.page.text())

    def test_the_legend_of_its_map_names_an_agent_only_when_one_is_drawn(self):
        def legend(root, files, path):
            self.root = self.tmp / root
            self.root.mkdir()
            return read_page(self.build(files), path).find("ul", cls="legend")[0].text

        calls = {
            **MIXED_FILES,
            "skills/brew/SKILL.md": skill("brew", body="Call the `grinder` agent.\n"),
            "templates/card-grid/SKILL.md": skill(
                "card-grid", body="subagent_type: cafe:grinder\n"
            ),
        }

        silent = legend("silent", MIXED_FILES, "folders/Design-templates.html")
        calling = legend("calling", calls, "folders/Design-templates.html")
        plugin = legend("plugin", calls, "plugins/cafe.html")

        self.assertIn("Skill", silent)
        self.assertNotIn("Agent", silent)
        self.assertIn("Agent", calling)
        self.assertIn("Agent", plugin)

    def test_the_legend_of_a_folder_of_commands_names_the_agent_of_a_plugin_it_draws(self):
        files = {
            PLUGIN: manifest("cafe"),
            "agents/grinder.md": agent("grinder", "Grinds."),
            "agents-atlas.yml": "slash_commands: [{path: run}]",
            "run/go.md": "Launch the `cafe:grinder` agent.\n",
        }
        self.root = self.tmp / "commands"
        self.root.mkdir()

        page = read_page(self.build(files), "folders/run.html")

        legend = page.find("ul", cls="legend")[0].text
        self.assertIn("Command", legend)
        self.assertIn("Agent", legend)

    def test_it_points_at_the_folder_on_github_and_at_no_manifest(self):
        hrefs = self.page.hrefs()

        self.assertIn("https://github.com/acme/tools/tree/HEAD/templates", hrefs)
        self.assertEqual([href for href in hrefs if ".claude-plugin" in href], [])


class MapLegendTests(SiteCase):
    def test_a_plugin_with_commands_has_them_in_the_legend_of_its_map(self):
        page = read_page(self.build(COMMAND_FILES), "plugins/cafe.html")

        self.assertIn("Command", page.find("ul", cls="legend")[0].text)

    def test_a_plugin_that_was_not_read_names_no_kind(self):
        page = read_page(self.build(HOLLOW_FILES), "plugins/far.html")

        self.assertIn("so its items are not listed.", page.text())

    def test_a_plugin_with_scripts_has_them_in_the_legend_of_its_map(self):
        page = read_page(self.build(RICH_FILES), "plugins/pack.html")

        self.assertIn("Script", page.find("ul", cls="legend")[0].text)


class PluginFactsTests(SiteCase):
    def facts(self, files, path):
        found = read_page(self.build(files), path).find("dl", cls="facts")
        return [" ".join(e.text.split()) for e in found]

    def test_a_kind_the_plugin_lacks_is_not_a_fact(self):
        facts = self.facts(SKILLS_ONLY_FILES, "plugins/solo.html")

        self.assertEqual(facts, ["Version1.0.0 Skills2"])

    def test_a_plugin_with_nothing_to_state_has_no_fact_list(self):
        files = {PLUGIN: '{"name": "hollow"}'}

        self.assertEqual(self.facts(files, "plugins/hollow.html"), [])


class CommandPluginPageTests(SiteCase):
    def test_commands_have_a_table_before_the_skills_and_a_fact(self):
        page = read_page(self.build(COMMAND_FILES), "plugins/cafe.html")

        self.assertEqual(page.sections()[:4], ["map", "commands", "skills", "agents"])
        table = page.find("section", id="commands")[0].text
        self.assertIn("CommandUses", table)
        self.assertIn("order", table)
        self.assertIn("Commands1", "".join(page.find("dl", cls="facts")[0].text.split()))

    def test_a_plugin_with_only_commands_is_not_said_to_be_empty(self):
        page = read_page(
            self.build({PLUGIN: manifest("cafe"), "commands/go.md": "x"}), "plugins/cafe.html"
        )

        self.assertNotIn("no skills or agents", page.text())
        self.assertEqual(page.sections(), ["map", "commands"])


if __name__ == "__main__":
    unittest.main()
