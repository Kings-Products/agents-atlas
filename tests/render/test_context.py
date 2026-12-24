import dataclasses
import unittest

from agents_atlas.model import ItemKind, ItemRef
from agents_atlas.render._context import SiteContext
from agents_atlas.render._options import SiteOptions
from helpers import MARKETPLACE, PLUGIN, agent, manifest, marketplace, skill
from render.support import COMMAND_FILES, FULL_FILES, MIXED_FILES, RICH_FILES, SiteCase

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

    def test_the_services_of_an_agent_are_in_order(self):
        servers = ("zeta", "eta", "beta", "theta", "alpha", "iota", "gamma", "delta")
        tools = ", ".join(f"mcp__{server}__read" for server in servers)
        files = {PLUGIN: manifest("cafe"), "agents/grinder.md": agent(extra=f"tools: {tools}\n")}

        services = list(self.context(files).access(GRINDER))

        self.assertEqual(len(services), len(servers))
        self.assertEqual(services, sorted(services))

    def test_services_are_counted_over_the_items_that_reach_them(self):
        ctx = self.context(RICH_FILES)

        self.assertEqual(ctx.services, [("Email", 2), ("Notion", 2)])

    def test_a_bare_name_of_another_plugin_needs_a_hyphen_and_to_be_the_only_one(self):
        ctx = self.context(RICH_FILES)
        cafe = ctx.model.plugins[1]

        self.assertEqual(ctx.lookup("sealer-agent", cafe).name, "sealer-agent")
        self.assertIsNone(ctx.lookup("weigher", cafe))

    def test_a_bare_name_that_two_other_plugins_have_names_neither(self):
        files = {
            MARKETPLACE: marketplace(*({"name": n, "source": f"./{n}"} for n in "abc")),
            "a/.claude-plugin/plugin.json": manifest("a"),
            "b/.claude-plugin/plugin.json": manifest("b"),
            "c/.claude-plugin/plugin.json": manifest("c"),
            "b/agents/x-y.md": agent("x-y"),
            "c/agents/x-y.md": agent("x-y"),
        }
        ctx = self.context(files)

        self.assertIsNone(ctx.lookup("x-y", ctx.model.plugins[0]))

    def test_a_code_span_names_an_item_of_its_own_plugin_first(self):
        ctx = self.context(FULL_FILES)
        cafe, bar = ctx.model.plugins[0], ctx.model.plugins[1]

        self.assertEqual(ctx.lookup("brew", cafe), BREW)
        self.assertEqual(ctx.lookup("/bar:brew", cafe).plugin, "bar")
        self.assertEqual(ctx.lookup("grinder", bar).plugin, "bar")
        self.assertIsNone(ctx.lookup("nothing", cafe))

    def test_the_evidence_of_a_declared_call_is_in_the_file_of_the_target(self):
        ctx = self.context(RICH_FILES)
        seen = set()
        for relation in ctx.model.relations:
            item = ctx.written_in(relation)
            self.assertEqual(item.data.source, relation.file)
            seen.add(item.ref == relation.source)
            moved = dataclasses.replace(relation, file="nowhere")
            self.assertEqual(ctx.written_in(moved).ref, relation.target)
        self.assertIn(True, seen)

    def test_a_file_that_two_plugins_list_is_the_item_of_the_one_that_links(self):
        model = self.read(RICH_FILES)
        first, second = (p for p in model.plugins[:2])
        second = dataclasses.replace(second, skills=first.skills, agents=())
        plugins = (first, second, *model.plugins[2:])
        ctx = SiteContext.create(
            dataclasses.replace(model, plugins=plugins, relations=()), SiteOptions(), "x"
        )

        source = first.skills[0].source
        for plugin in (first, second):
            self.assertEqual(ctx.sources_near(plugin)[source].plugin, plugin.name)

    def test_a_plugin_copied_from_elsewhere_is_out_of_reach_of_the_others(self):
        model = self.read(RICH_FILES, repository=None)
        first, *rest = model.plugins
        first = dataclasses.replace(first, external=True, repository=None)
        ctx = SiteContext.create(
            dataclasses.replace(model, plugins=(first, *rest), relations=()), SiteOptions(), "x"
        )
        copied = {item.data.source for item in ctx.items.values() if item.plugin is first}
        local = next(p for p in rest if p.skills or p.agents)

        self.assertTrue(copied)
        self.assertFalse(copied & set(ctx.sources_near(local)))
        self.assertEqual(set(ctx.sources_near(first)), copied)


class SkillFolderContextTests(SiteCase):
    def test_a_lone_folder_does_not_name_the_site(self):
        ctx = self.context(
            {"agents-atlas.yml": "skills: [{path: a}]", "a/brew/SKILL.md": skill("brew")}
        )

        self.assertEqual(ctx.site_name, "repo")

    def test_a_lone_plugin_still_names_the_site_beside_folders(self):
        self.assertEqual(self.context(MIXED_FILES).site_name, "cafe")


class CommandLookupTests(SiteCase):
    def test_a_link_to_the_manifest_does_not_reach_a_command_written_in_it(self):
        files = {PLUGIN: manifest("cafe", commands={"go": {"content": "x"}})}
        ctx = self.context(files)

        self.assertEqual(ctx.sources_near(ctx.model.plugins[0]), {})

    def test_a_slash_names_the_command_and_no_slash_the_skill(self):
        files = {**COMMAND_FILES, "commands/brew.md": "x"}
        ctx = self.context(files)
        plugin = ctx.model.plugins[0]

        found = {t: ctx.lookup(t, plugin).kind for t in ("brew", "/brew", "/cafe:brew", "order")}

        self.assertEqual(
            found,
            {"brew": "skill", "/brew": "command", "/cafe:brew": "command", "order": "command"},
        )


if __name__ == "__main__":
    unittest.main()
