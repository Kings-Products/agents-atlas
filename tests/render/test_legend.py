import unittest

from agents_atlas.render._legend import build_icons_page
from helpers import MARKETPLACE, PLUGIN, agent, manifest, marketplace
from render.support import (
    AGENTS_ONLY_FILES,
    COMMAND_FILES,
    FOLDER_COMMAND_FILES,
    LOOSE_FILES,
    MIXED_FILES,
    RICH_FILES,
    SKILLS_ONLY_FILES,
    SiteCase,
    read_page,
)


class IconsPageTests(SiteCase):
    def icons(self, files):
        ctx = self.context(files)
        return build_icons_page(ctx, ctx.links("icons.html"))

    def test_models_are_counted_by_maker_and_inherited_ones_listed(self):
        files = {PLUGIN: manifest("solo")}
        for name, model in (("a", "haiku"), ("b", "haiku"), ("c", "gpt-5"), ("d", "inherit")):
            files[f"agents/{name}.md"] = agent(name, extra=f"model: {model}\n")
        files["agents/e.md"] = agent("e", extra="model: local-llama\n")

        page = self.icons(files)

        self.assertEqual(
            [(row.name, row.models) for row in page.makers],
            [("Claude", [("haiku", 2)]), ("OpenAI", [("gpt-5", 1)])],
        )
        self.assertEqual([ref.name for ref in page.inherit], ["d"])

    def test_scripts_are_explained_only_when_there_are_some(self):
        with_scripts = self.icons(RICH_FILES)

        self.assertEqual(with_scripts.types[-1].icon, "script")
        self.assertEqual(with_scripts.script.command, "kit seal")


class IconsWithoutScriptsTests(SiteCase):
    def test_there_is_no_script_type(self):
        ctx = self.context({**SKILLS_ONLY_FILES, **AGENTS_ONLY_FILES})

        page = build_icons_page(ctx, ctx.links("icons.html"))

        self.assertEqual([row.icon for row in page.types], ["plugin", "skill", "agent"])

    def test_a_skill_folder_is_explained_beside_the_plugin(self):
        ctx = self.context(MIXED_FILES)

        page = build_icons_page(ctx, ctx.links("icons.html"))

        self.assertEqual([row.icon for row in page.types], ["plugin", "folder", "skill", "agent"])
        self.assertEqual(page.types[0].example.name, "cafe")

    def test_without_a_plugin_only_the_folder_is_explained(self):
        ctx = self.context(LOOSE_FILES)

        page = build_icons_page(ctx, ctx.links("icons.html"))

        self.assertEqual([row.icon for row in page.types], ["folder", "skill"])


class IconsOfOneKindTests(SiteCase):
    def types(self, files):
        ctx = self.context(files)
        return [row.icon for row in build_icons_page(ctx, ctx.links("icons.html")).types]

    def test_a_site_without_agents_does_not_explain_them(self):
        self.assertEqual(self.types(SKILLS_ONLY_FILES), ["plugin", "skill"])

    def test_a_site_without_skills_does_not_explain_them(self):
        self.assertEqual(self.types(AGENTS_ONLY_FILES), ["plugin", "agent"])

    def test_a_site_with_no_plugin_at_all_explains_no_type(self):
        self.assertEqual(self.types({MARKETPLACE: marketplace(name="bare")}), [])

    def test_the_page_with_no_type_says_so_instead_of_an_empty_list(self):
        site = self.build({MARKETPLACE: marketplace(name="bare")})

        page = read_page(site, "icons.html")

        self.assertEqual(page.sections(), [])
        self.assertIn("This marketplace lists nothing to explain yet.", page.text())


class CommandFormTests(SiteCase):
    def form(self, files):
        page = read_page(self.build(files), "icons.html")
        rows = [" ".join(e.text.split()) for e in page.find("li", cls="legend-row")]
        return next(row for row in rows if "run by name" in row)

    def test_the_commands_of_a_folder_are_run_by_their_name_alone(self):
        self.assertIn("run by name as /name.", self.form(FOLDER_COMMAND_FILES))

    def test_a_site_with_both_shows_both_ways(self):
        files = {
            **COMMAND_FILES,
            "agents-atlas.yml": "slash_commands: [{path: .claude/commands, name: team}]",
            **FOLDER_COMMAND_FILES,
        }

        self.assertIn("run by name as /plugin:name or /name.", self.form(files))

    def test_a_plugin_without_commands_does_not_show_its_way(self):
        files = {
            **SKILLS_ONLY_FILES,
            "agents-atlas.yml": "slash_commands: [{path: .claude/commands, name: team}]",
            **FOLDER_COMMAND_FILES,
        }

        self.assertIn("run by name as /name.", self.form(files))


class CommandLegendTests(SiteCase):
    def test_commands_have_their_row_with_an_example(self):
        page = read_page(self.build(COMMAND_FILES), "icons.html")

        rows = [e.text for e in page.find("li", cls="legend-row")]
        self.assertIn("run by name", rows[1])
        self.assertIn("order", rows[1])
        self.assertIn("A package of commands, skills and agents", rows[0])
        self.assertIn("that a command or skill calls", " ".join(rows))


if __name__ == "__main__":
    unittest.main()
