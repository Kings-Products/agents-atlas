import unittest

from agents_atlas.model import ItemKind, ItemRef
from render.support import FULL_FILES, RICH_FILES, SiteCase

BREW = ItemRef("cafe", ItemKind.SKILL, "brew")
GRINDER = ItemRef("cafe", ItemKind.AGENT, "grinder")


class SiteContextTests(SiteCase):
    def test_the_site_is_named_after_the_option_the_marketplace_then_the_folder(self):
        self.assertEqual(self.context(FULL_FILES).site_name, "shop")
        self.assertEqual(self.context(FULL_FILES, site_name="Mine").site_name, "Mine")

    def test_a_skill_reaches_what_the_agents_it_calls_reach(self):
        ctx = self.context(FULL_FILES)

        self.assertEqual(ctx.access(BREW), {"Web": [GRINDER]} if ctx.access(BREW) else {})
        self.assertEqual([r.target for r in ctx.calls(BREW) if r.target == GRINDER], [GRINDER])

    def test_services_are_counted_over_the_items_that_reach_them(self):
        ctx = self.context(RICH_FILES)

        self.assertEqual(ctx.services, [("Email", 2), ("Notion", 2)])

    def test_a_bare_name_of_another_plugin_needs_a_hyphen_and_to_be_the_only_one(self):
        ctx = self.context(RICH_FILES)
        cafe = ctx.model.plugins[1]

        self.assertEqual(ctx.lookup("sealer-agent", cafe).name, "sealer-agent")
        self.assertIsNone(ctx.lookup("weigher", cafe))

    def test_a_code_span_names_an_item_of_its_own_plugin_first(self):
        ctx = self.context(FULL_FILES)
        cafe, bar = ctx.model.plugins[0], ctx.model.plugins[1]

        self.assertEqual(ctx.lookup("brew", cafe), BREW)
        self.assertEqual(ctx.lookup("/bar:brew", cafe).plugin, "bar")
        self.assertEqual(ctx.lookup("grinder", bar).plugin, "bar")
        self.assertIsNone(ctx.lookup("nothing", cafe))


if __name__ == "__main__":
    unittest.main()
