import unittest

from agents_atlas.render._legend import build_icons_page
from helpers import PLUGIN, agent, manifest
from render.support import LOOSE_FILES, MIXED_FILES, RICH_FILES, SiteCase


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
        ctx = self.context({PLUGIN: manifest("solo")})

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

        self.assertEqual([row.icon for row in page.types], ["folder", "skill", "agent"])


if __name__ == "__main__":
    unittest.main()
