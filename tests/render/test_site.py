import json
import re
import unittest

from agents_atlas.model import Marketplace, Model, Plugin
from agents_atlas.render import build_site
from agents_atlas.render._options import OptionsError
from helpers import MARKETPLACE, PLUGIN, agent, manifest, marketplace, skill
from render.support import (
    AGENTS_ONLY_FILES,
    COMMANDS_ONLY_FILES,
    FULL_FILES,
    HOLLOW_FILES,
    LOOSE_FILES,
    MIXED_FILES,
    SKILLS_ONLY_FILES,
    SiteCase,
    broken_links,
    html_problems,
    iter_html,
    read_page,
    search_data,
)

HOSTILE = "<img src=x onerror=alert(1)>\"'{{ 7*7 }}</script>"
HOSTILE_BODY = f"""
# {HOSTILE}

{HOSTILE}

[js](javascript:alert(1)) ![x](https://evil.test/x.png) [up](../../../../etc/passwd)

`{HOSTILE}`

## 1. {HOSTILE}

Call the `worse` agent. {HOSTILE}

## content

## instructions

## Never

- never {HOSTILE}
"""
HOSTILE_FILES = {
    PLUGIN: manifest("evil", description=HOSTILE),
    "skills/bad/SKILL.md": skill("bad", json.dumps(HOSTILE), HOSTILE_BODY),
    "agents/worse.md": agent("worse", json.dumps(HOSTILE), HOSTILE_BODY),
    "evals/bad/prompt.md": f"---\ndescription: {json.dumps(HOSTILE)}\n---\n\n{HOSTILE}\n",
    "evals/bad/graders/judge.md": f"---\ntype: llm\n---\n\nPASS {HOSTILE}\n",
}


class WholeSiteTests(SiteCase):
    def assert_sound(self, site):
        self.assertEqual(broken_links(site), [])
        for page in iter_html(site):
            self.assertEqual(html_problems(page.read_text(encoding="utf-8")), [], page.name)
        for entry in search_data(site):
            if entry["k"] != "script":
                self.assertTrue((site / entry["u"]).is_file(), entry["u"])

    def test_every_page_is_written_and_every_link_resolves(self):
        site = self.build(FULL_FILES)

        pages = {p.relative_to(site).as_posix() for p in iter_html(site)}
        self.assertLessEqual(
            {
                "index.html",
                "flow.html",
                "icons.html",
                "plugins/cafe.html",
                "plugins/bar.html",
                "plugins/far.html",
                "skills/cafe.brew.html",
                "skills/bar.brew.html",
                "skills/taste.html",
                "agents/cafe.grinder.html",
                "agents/bar.grinder.html",
            },
            pages,
        )
        self.assertTrue((site / ".nojekyll").is_file())
        self.assert_sound(site)

    def test_the_same_model_gives_the_same_bytes(self):
        model = self.read(FULL_FILES, repository="acme/tools")

        self.assertEqual(self.tree(self.build_model(model)), self.tree(self.build_model(model)))

    def test_no_page_loads_anything_from_the_network(self):
        site = self.build(FULL_FILES)

        for page in iter_html(site):
            parsed = read_page(site, page.relative_to(site).as_posix())
            loaded = [e.attrs.get("src") for e in parsed.elements if e.attrs.get("src")]
            loaded += [e.attrs["href"] for e in parsed.find("link")]
            self.assertFalse([url for url in loaded if "//" in url], page.name)

    def test_a_base_url_prefixes_links_and_assets(self):
        site = self.build(FULL_FILES, base_url="https://example.test/atlas")

        hrefs = read_page(site, "skills/taste.html").hrefs()

        self.assertIn("https://example.test/atlas/assets/site.css", hrefs)

    def test_hostile_text_adds_no_element_attribute_or_address(self):
        site = self.build(HOSTILE_FILES)

        self.assert_sound(site)
        for page in iter_html(site):
            parsed = read_page(site, page.relative_to(site).as_posix())
            self.assertEqual(parsed.find("img"), [], page.name)
            self.assertFalse([e for e in parsed.elements if "onerror" in e.attrs], page.name)
            draws = page.name == "flow.html" or page.parent.name == "plugins"
            # The script of the library is only on a page that has a drawing.
            drawn = bool(parsed.find("div", cls="yf-map"))
            self.assertEqual(len(parsed.find("script")), 3 + draws + drawn, page.name)
            self.assertFalse([h for h in parsed.hrefs() if h.startswith(("javascript:", "data:"))])
        self.assertNotIn("</script>", (site / "assets/data.js").read_text(encoding="utf-8"))

    def test_a_lone_plugin_without_a_remote_has_no_github_links_nor_install(self):
        site = self.build(
            {PLUGIN: manifest("solo"), "skills/brew/SKILL.md": skill()}, repository=None
        )

        self.assert_sound(site)
        home = read_page(site, "index.html")
        self.assertIn("solo", home.find("h1")[0].text)
        self.assertNotIn("github.com", (site / "skills/brew.html").read_text(encoding="utf-8"))
        self.assertEqual(home.find("div", cls="install"), [])

    def test_a_plugin_with_nothing_in_it_says_so(self):
        site = self.build({PLUGIN: manifest("empty")})

        self.assert_sound(site)
        self.assertIn("no skills or agents", read_page(site, "plugins/empty.html").text())

    def test_an_external_plugin_with_no_copy_shows_its_description_and_source(self):
        site = self.build(FULL_FILES)

        page = read_page(site, "plugins/far.html")

        self.assertIn("Lives elsewhere.", page.text())
        self.assertIn("https://github.com/acme/far", page.hrefs())

    def test_a_marketplace_with_no_plugins_still_builds(self):
        site = self.build({MARKETPLACE: marketplace(name="bare")})

        self.assert_sound(site)

    def test_long_names_and_names_of_any_characters_get_working_pages(self):
        long = "a-very-long-name-" * 20
        site = self.build(
            {
                PLUGIN: manifest("solo"),
                f"skills/{'x' * 200}/SKILL.md": skill(long),
                "agents/odd.md": agent('"an agent / with: symbols?"'),
            }
        )

        self.assert_sound(site)

    def test_a_model_without_dates_or_versions_builds(self):
        plugin = Plugin("p", "p", None, None, None, None, False, False, None, None, None)
        site = self.build_model(
            Model(None, None, Marketplace("m", None, None, None, None), [plugin])
        )

        self.assert_sound(site)

    def test_a_phrase_with_a_part_left_out_is_not_offered_to_copy(self):
        description = 'Mails. Say "send my CV to …", "it shows {x=...} here" or "mail it".'
        site = self.build(
            {PLUGIN: manifest("solo"), "skills/mail/SKILL.md": skill("mail", f"'{description}'")}
        )

        page = read_page(site, "skills/mail.html")

        self.assertEqual(
            [b.attrs["data-copy"] for b in page.find("button") if "data-copy" in b.attrs],
            ["mail it"],
        )
        self.assertIn("send my CV to …", page.text())


class PageContentTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(FULL_FILES)

    def test_the_long_sections_start_folded_with_their_totals(self):
        page = read_page(self.site, "skills/cafe.brew.html")

        self.assertEqual(page.find("details", cls="fold", open=""), [])
        self.assertTrue(page.find("section", id="files", **{"class": "folded"}))
        self.assertIn("Files 1", page.text())

    def test_a_skill_page_has_its_sections_and_the_instructions_apart_from_page_ids(self):
        page = read_page(self.site, "skills/cafe.brew.html")

        for ident in ("ask", "steps", "files", "instructions"):
            self.assertIn(ident, page.ids())
        self.assertIn("text-1-grind", page.ids())

    def test_relative_links_reach_the_page_of_an_item_or_the_file_on_github(self):
        hrefs = read_page(self.site, "skills/cafe.brew.html").hrefs()

        self.assertIn("taste.html#text-cup", hrefs)
        self.assertTrue([h for h in hrefs if h.endswith("/cafe/skills/brew/notes.md")])

    def test_the_evals_of_an_item_are_on_its_page_and_the_rest_on_the_plugin(self):
        skill_page = read_page(self.site, "skills/cafe.brew.html").text()
        plugin_page = read_page(self.site, "plugins/cafe.html").text()

        self.assertIn("It grinds first", skill_page)
        self.assertNotIn("The whole shop", skill_page)
        self.assertIn("The whole shop", plugin_page)
        self.assertNotIn("It grinds first", plugin_page)


class SkillFolderSiteTests(SiteCase):
    def test_a_site_with_folders_is_sound(self):
        for files in (LOOSE_FILES, MIXED_FILES):
            with self.subTest(files=len(files)):
                site = self.build(files)

                self.assertEqual(broken_links(site), [])
                for page in iter_html(site):
                    self.assertEqual(html_problems(page.read_text(encoding="utf-8")), [], page.name)
                for entry in search_data(site):
                    self.assertTrue((site / entry["u"]).is_file(), entry["u"])

    def test_an_empty_list_of_folders_changes_nothing(self):
        files = {PLUGIN: manifest(), "skills/brew/SKILL.md": skill()}

        before = self.tree(self.build(files))
        after = self.tree(self.build({"agents-atlas.yml": "skills: []"}))

        self.assertEqual(before, after)


class ZeroCountTests(SiteCase):
    _ZERO = re.compile(
        r"(?<![\w.])0 ?(plugin|skill|agent|script|file)|(Skills|Agents|Plugins) ?0(?![\w.])"
    )

    def assert_no_zero(self, files):
        site = self.build(files)
        for page in iter_html(site):
            with self.subTest(page=page.name):
                text = read_page(page.parent, page.name).text()

                self.assertIsNone(self._ZERO.search(text))

    def test_a_site_without_agents_shows_no_zero(self):
        self.assert_no_zero(SKILLS_ONLY_FILES)

    def test_a_site_without_skills_shows_no_zero(self):
        self.assert_no_zero(AGENTS_ONLY_FILES)

    def test_a_site_with_empty_plugins_shows_no_zero(self):
        self.assert_no_zero(HOLLOW_FILES)


class CommandOutputTests(SiteCase):
    def test_an_output_that_holds_a_command_file_is_refused(self):
        model = self.read({PLUGIN: manifest("cafe"), "commands/go.md": "x"})

        with self.assertRaisesRegex(OptionsError, "which this build reads"):
            build_site(model, self.root / "commands", source_roots=[self.root])


class CommandsOnlyTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(COMMANDS_ONLY_FILES)

    def page(self, path):
        return read_page(self.site, path)

    def text(self, path, tag, cls):
        return " ".join(" ".join(e.text for e in self.page(path).find(tag, cls=cls)).split())

    def test_home_counts_and_names_only_commands(self):
        page = self.page("index.html")

        self.assertEqual(self.text("index.html", "ul", "totals"), "2 plugins 2 commands")
        self.assertEqual(page.find("button", data_pick="kind"), [])
        self.assertIn("What each command of the shop marketplace does", page.text())
        self.assertIn("Find a command", page.text())
        self.assertNotIn("skill", self.text("index.html", "div", "home").lower())
        self.assertNotIn("agent", self.text("index.html", "div", "home").lower())

    def test_a_plugin_with_only_commands_is_not_empty_and_states_no_zero(self):
        page = self.page("plugins/solo.html")

        facts = "".join(self.text("plugins/solo.html", "dl", "facts").split())
        self.assertEqual(facts, "Version1.0.0Commands2Marketplaceshop")
        self.assertNotIn("has no", page.text())
        self.assertEqual(page.sections(), ["install", "map", "commands"])

    def test_an_empty_plugin_names_the_kinds_of_the_site(self):
        self.assertIn("This plugin has no commands.", self.page("plugins/hollow.html").text())
        self.assertIn("No commands", self.text("index.html", "span", "acc-count"))

    def test_the_legends_and_icons_name_only_commands(self):
        for path in ("flow.html", "plugins/solo.html"):
            with self.subTest(path=path):
                legend = self.text(path, "ul", "legend")
                self.assertIn("Command", legend)
                self.assertNotIn("Skill", legend)
                self.assertNotIn("Agent", legend)
        rows = [e.text for e in self.page("icons.html").find("li", cls="legend-row")]
        self.assertEqual(len(rows), 2)
        self.assertIn("A package of commands that is installed at once.", rows[0])

    def test_flow_counts_only_the_commands(self):
        self.assertIn("2 commands", self.text("flow.html", "header", "fhead"))
        self.assertNotIn("skill", self.text("flow.html", "header", "fhead"))


if __name__ == "__main__":
    unittest.main()
