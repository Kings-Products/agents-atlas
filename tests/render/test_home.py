import json
import unittest

from agents_atlas.render._home import short_description
from helpers import MARKETPLACE, agent, marketplace, skill
from render.support import (
    AGENTS_ONLY_FILES,
    COMMAND_FILES,
    FULL_FILES,
    HOLLOW_FILES,
    LOOSE_FILES,
    MIXED_FILES,
    RICH_FILES,
    SKILLS_ONLY_FILES,
    SiteCase,
    read_page,
    search_data,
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


class HomeWithoutOneKindTests(SiteCase):
    def home(self, files):
        return read_page(self.build(files), "index.html")

    def picks(self, page):
        return [e.attrs["data-value"] for e in page.find("button", data_pick="kind")]

    def totals(self, files):
        return " ".join(self.home(files).find("ul", cls="totals")[0].text.split())

    def test_the_totals_of_a_site_without_agents_leave_them_out(self):
        self.assertEqual(self.totals(SKILLS_ONLY_FILES), "1 plugin 2 skills")

    def test_the_totals_of_a_site_without_skills_leave_them_out(self):
        self.assertEqual(self.totals(AGENTS_ONLY_FILES), "1 plugin 1 agent")

    def test_a_plugin_counts_only_what_it_has(self):
        counts = self.home(SKILLS_ONLY_FILES).find("span", cls="acc-count")[0]

        self.assertEqual(counts.text, "2 skills")

    def test_one_kind_has_no_type_filter(self):
        page = self.home(AGENTS_ONLY_FILES)

        self.assertEqual(self.picks(page), [])
        self.assertNotIn("On a skill", page.text())
        self.assertNotIn("hidden", page.find("button", cls="filter-toggle")[0].attrs)

    def test_a_filter_with_no_choice_is_hidden(self):
        page = self.home(SKILLS_ONLY_FILES)

        self.assertIn("hidden", page.find("button", cls="filter-toggle")[0].attrs)

    def type_groups(self, files):
        return self.home(files).find("div", role="group", aria_label="Type")

    def test_a_site_of_only_skills_has_no_type_group(self):
        self.assertEqual(self.type_groups(SKILLS_ONLY_FILES), [])

    def test_a_site_of_only_agents_has_no_type_group(self):
        self.assertEqual(self.type_groups(AGENTS_ONLY_FILES), [])

    def test_the_totals_count_the_scripts(self):
        self.assertTrue(self.totals(RICH_FILES).endswith(" 1 script"))

    def test_two_kinds_keep_the_type_filter(self):
        self.assertEqual(self.picks(self.home(RICH_FILES)), ["", "skill", "agent"])

    def test_an_empty_plugin_is_told_apart_from_one_not_read(self):
        counts = [e.text for e in self.home(HOLLOW_FILES).find("span", cls="acc-count")]

        self.assertEqual(counts, ["1 skill", "No skills or agents", ""])

    def test_a_marketplace_with_no_plugin_has_no_totals(self):
        page = self.home({MARKETPLACE: marketplace(name="bare")})

        self.assertEqual(page.find("ul", cls="totals"), [])

    def test_a_marketplace_with_no_plugin_says_so_and_offers_no_search(self):
        page = self.home({MARKETPLACE: marketplace(name="bare")})

        self.assertIn("This marketplace lists no plugins.", page.text())
        self.assertEqual(page.find("div", cls="finder"), [])

    def test_a_marketplace_with_plugins_does_not_say_it_has_none(self):
        page = self.home(SKILLS_ONLY_FILES)

        self.assertNotIn("lists no plugins", page.text())
        self.assertEqual(len(page.find("div", cls="finder")), 1)


class UnreadPluginHomeTests(SiteCase):
    def test_a_plugin_that_was_not_read_names_no_kind(self):
        page = read_page(self.build(HOLLOW_FILES), "index.html")

        self.assertIn("so its items are not listed.", page.text())


class CommandHomeTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.page = read_page(self.build(COMMAND_FILES), "index.html")

    def test_commands_have_their_total_chip_group_and_words(self):
        totals = [e.text for e in self.page.find("ul", cls="totals")]
        chips = self.page.find("button", data_pick="kind", data_value="command")

        self.assertIn("1 command", " ".join(totals[0].split()))
        self.assertEqual(" ".join(chips[0].text.split()), "Commands 1")
        self.assertIn("1 command 1 skill 2 agents", self.page.text())
        self.assertIn("Find a command, skill or agent", self.page.text())
        self.assertIn("No command or skill calls it", self.page.text())
        self.assertIn("Called by 1 command", self.page.text())
        self.assertEqual(len(self.page.find("li", data_kind="command")), 1)

    def test_a_site_without_commands_does_not_name_them(self):
        files = {k: v for k, v in COMMAND_FILES.items() if not k.startswith("commands/")}

        site = self.build_model(self.read_again(files))

        text = read_page(site, "index.html").text()
        self.assertNotIn("command", text.lower())
        self.assertIn("Find a skill or agent", text)

    def read_again(self, files):
        (self.root / "commands/order.md").unlink()
        return self.read(files)


class GroupHomeTests(SiteCase):
    def site(self):
        return self.build(
            {"agents/cashier.md": agent("cashier"), "agents/runner.md": agent("runner")}
        )

    def test_a_site_of_agents_names_no_other_kind(self):
        site = self.site()

        home = read_page(site, "index.html")
        main = home.find("div", cls="wide")[0].text
        self.assertIn("What each agent of this repository", main)
        self.assertNotIn("skill", main.lower())
        self.assertIn("Nothing calls it", main)
        self.assertIn('placeholder="Find an agent"', (site / "index.html").read_text("utf-8"))
        self.assertIn("1 folder", home.find("footer")[0].text)

    def test_the_other_pages_of_a_site_of_agents_name_no_other_kind(self):
        site = self.site()

        for path in ("flow.html", "icons.html", "folders/repo.html", "agents/cashier.html"):
            with self.subTest(path=path):
                text = read_page(site, path).find("main")[0].text.lower()
                self.assertNotIn("skill", text)
                self.assertNotIn("command", text)
        folder = read_page(site, "folders/repo.html").find("main")[0].text
        self.assertIn("Nothing calls it", folder)
        icons = read_page(site, "icons.html").find("main")[0].text
        self.assertIn("A separate worker that does one job.", icons)
        self.assertIn("Agents kept in a folder of the repository", " ".join(icons.split()))

    def test_groups_with_more_than_skills_are_called_folders_everywhere(self):
        site = self.build(
            {
                ".claude/skills/brew/SKILL.md": skill("brew"),
                ".claude/agents/grinder.md": agent("grinder"),
                ".claude/commands/serve.md": "Serve.\n",
                "skills/order/SKILL.md": skill("order"),
            }
        )

        for path in ("index.html", "flow.html", "icons.html", "folders/claude.html"):
            with self.subTest(path=path):
                html = (site / path).read_text("utf-8")
                self.assertNotIn("kill folder", html)
        flow = read_page(site, "flow.html")
        self.assertEqual(len(flow.find("div", aria_label="Folder")), 1)
        self.assertIn("2 folders", read_page(site, "index.html").find("footer")[0].text)
        icons = " ".join(read_page(site, "icons.html").find("main")[0].text.split())
        self.assertIn("Commands, skills and agents kept in folders of the repository", icons)
        said = [entry.get("p") for entry in search_data(site) if entry["k"] == "folder"]
        self.assertEqual(said, ["Folder", "Folder"])

    def test_the_map_of_a_group_names_the_kinds_it_holds(self):
        site = self.build(
            {
                ".claude/agents/grinder.md": agent("grinder", "Grinds.", "x\n"),
                ".claude/agents/taster.md": agent("taster", "T.", "Call the grinder agent.\n"),
                "skills/order/SKILL.md": skill("order", body="Uses `menu`.\n"),
                "skills/menu/SKILL.md": skill("menu"),
            }
        )

        legend = read_page(site, "folders/claude.html").find("ul", cls="legend")[0].text
        self.assertIn("Agent", legend)
        self.assertNotIn("Skill", legend)
        legend = read_page(site, "folders/repo.html").find("ul", cls="legend")[0].text
        self.assertNotIn("Agent", legend)


if __name__ == "__main__":
    unittest.main()
