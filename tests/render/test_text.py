import unittest

from agents_atlas.model import Command, ItemKind, ItemRef
from agents_atlas.render._text import Texts, source_of
from helpers import MARKETPLACE, manifest, marketplace, skill
from render.support import FULL_FILES, LOOSE_FILES, RICH_FILES, SiteCase

FILES = {
    MARKETPLACE: marketplace({"name": "a", "source": "./a"}, {"name": "b", "source": "./b"}),
    "a/.claude-plugin/plugin.json": manifest("a"),
    "a/skills/x/SKILL.md": skill("x", body="Text.\n"),
    "a/skills/x/notes.md": "n\n",
    "b/.claude-plugin/plugin.json": manifest("b"),
    "b/skills/z/SKILL.md": skill("z", body="## Instalação\n\n## Setup\n"),
}


class LinkTests(SiteCase):
    def texts(self, files=FILES, repository="acme/tools"):
        ctx = self.context(files, repository=repository)
        item = ctx.items[ItemRef("a", ItemKind.SKILL, "x")]
        return Texts(ctx, ctx.links("skills/x.html"), item.plugin, item)

    def link(self, texts, href: str) -> str:
        return str(texts.inline(f"[l]({href})"))

    def test_a_link_to_another_plugin_goes_to_its_page_with_or_without_a_remote(self):
        for repository in ("acme/tools", None):
            with self.subTest(repository=repository):
                html = self.link(self.texts(repository=repository), "../z/../../../b/skills/z")

                self.assertIn('href="z.html"', html)

    def test_a_heading_of_another_page_is_reached_whatever_its_letters(self):
        html = self.link(self.texts(), "../../../b/skills/z/SKILL.md#instalação")

        self.assertIn('href="z.html#text-instalação"', html)

    def test_a_heading_that_does_not_exist_leaves_the_page(self):
        html = self.link(self.texts(), "../../../b/skills/z/SKILL.md#nothing")

        self.assertIn('href="z.html"', html)

    def test_a_link_that_leaves_the_repository_is_dropped(self):
        self.assertEqual(self.link(self.texts(), "../../../../etc/passwd"), "l")

    def test_a_file_links_to_github_with_its_name_decoded_once(self):
        html = self.link(self.texts(), "my%20notes.md?raw=1#a%20b")

        self.assertIn("/a/skills/x/my%20notes.md#a%20b", html)

    def test_a_plugin_of_another_repository_does_not_reach_the_pages_of_this_one(self):
        ctx = self.context(FULL_FILES)
        texts = Texts(ctx, ctx.links("index.html"), ctx.model.plugins[2])

        html = str(texts.inline("[l](cafe/skills/taste)"))

        self.assertIn("https://github.com/acme/far/blob/HEAD/cafe/skills/taste", html)

    def test_the_item_of_the_page_is_not_linked_to_itself(self):
        self.assertEqual(str(self.texts().inline("`x`")), "<code>x</code>")

    def test_a_quoted_line_keeps_its_code_spans_whole(self):
        texts = self.texts()

        self.assertEqual(str(texts.excerpt("- Call `me")), "Call me…")
        self.assertEqual(str(texts.excerpt("| a | **b** |")), "a · b")
        self.assertEqual(str(texts.excerpt("See [x](https://ok.test).")), "See x.")


class CommandTests(SiteCase):
    def test_the_longest_command_wins(self):
        ctx = self.context(RICH_FILES)
        short = Command("kit", "acme/scripts", None, "https://github.com/acme/scripts", 1, "kit")
        # The shorter one first, so that the order of the names does not decide.
        found = dict(ctx.scripts)
        ctx.scripts.clear()
        ctx.scripts.update({"kit": [(None, short)], **found})
        texts = Texts(ctx, ctx.links("index.html"), ctx.model.plugins[0])

        self.assertEqual(texts._command("kit seal --now").command, "kit seal")


class SourceOfTests(SiteCase):
    def test_only_a_plugin_from_elsewhere_has_a_source(self):
        cafe, _, far = self.read(FULL_FILES, repository="acme/tools").plugins

        self.assertIsNone(source_of(cafe))
        self.assertEqual(source_of(far).repository, "acme/far")


class SkillFolderNameTests(SiteCase):
    def test_code_that_reads_as_a_folder_name_is_not_linked(self):
        ctx = self.context(LOOSE_FILES)
        item = ctx.items[ItemRef("Design templates", ItemKind.SKILL, "hero-banner")]
        texts = Texts(ctx, ctx.links("skills/hero-banner.html"), item.plugin, item)

        html = str(texts.inline("Not `kit`."))

        self.assertNotIn("<a", html)


if __name__ == "__main__":
    unittest.main()
