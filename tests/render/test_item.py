import unittest

from helpers import MARKETPLACE, PLUGIN, agent, manifest, marketplace, skill
from render.support import (
    COMMAND_FILES,
    FOLDER_COMMAND_FILES,
    RICH_FILES,
    SiteCase,
    broken_links,
    html_problems,
    read_page,
)


class ItemPageTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(RICH_FILES)

    def page(self, path: str):
        return read_page(self.site, path)

    def section(self, path: str, ident: str) -> str:
        (found,) = self.page(path).find("section", id=ident)
        return " ".join(found.text.split())

    def test_the_flow_sits_in_the_box_whose_width_decides_its_layout(self):
        page = (self.site / "skills/pack-it.html").read_text(encoding="utf-8")
        sheet = (self.site / "assets/site.css").read_text(encoding="utf-8")

        self.assertIn('<div class="flow-box"><div class="flow">', page)
        self.assertIn(".flow-box { container-type: inline-size; }", sheet)
        self.assertRegex(
            sheet,
            r"@container \(max-width: \d+px\) \{\s*\.flow \{ grid-template-columns: minmax\(0, 1fr\)",
        )

    def test_a_skill_page_has_its_sections_in_reading_order(self):
        self.assertEqual(
            self.page("skills/pack-it.html").sections(),
            [
                "ask",
                "flow",
                "steps",
                "touches",
                "scripts",
                "never",
                "files",
                "evals",
                "used-by",
                "mentions",
                "instructions",
            ],
        )

    def test_an_agent_page_has_its_sections_in_reading_order(self):
        self.assertEqual(
            self.page("agents/weigher.html").sections(),
            [
                "called-by",
                "impact",
                "receives",
                "returns",
                "tools",
                "never",
                "mentions",
                "instructions",
            ],
        )

    def test_a_step_lists_only_what_it_calls(self):
        steps = self.section("skills/pack-it.html", "steps")

        self.assertIn("Weighweigher", steps)
        self.assertIn("Sealsealer-agent", steps)

    def test_what_a_skill_touches_names_the_service_and_the_agent(self):
        touches = self.section("skills/pack-it.html", "touches")

        self.assertIn("Email", touches)
        self.assertIn("Notion", touches)
        self.assertIn("weigher", touches)
        self.assertNotIn("Files", touches)

    def test_a_script_shows_the_line_that_runs_it_and_its_folder(self):
        scripts = self.section("skills/pack-it.html", "scripts")

        self.assertIn("Run kit seal now.", scripts)
        self.assertIn("acme/scripts", scripts)
        self.assertIn("Scripts/Seal", scripts)

    def test_what_an_item_never_does_is_quoted(self):
        self.assertIn("Never pack wet beans.", self.section("skills/pack-it.html", "never"))

    def test_the_evals_of_a_skill_say_when_they_pass(self):
        evals = self.section("skills/pack-it.html", "evals")

        self.assertIn("It weighs first", evals)
        self.assertIn("Claude calls a skill", evals)
        self.assertNotIn("The whole depot", evals)

    def test_an_agent_says_what_it_receives_and_returns(self):
        self.assertIn("BEANSwhat to weigh", self.section("agents/weigher.html", "receives"))
        self.assertIn("One weight in grams.", self.section("agents/weigher.html", "returns"))

    def test_a_change_of_an_agent_says_what_to_check_and_what_comes_after(self):
        impact = self.section("agents/weigher.html", "impact")

        self.assertIn("Check the skill that calls it first:pack-it", impact)
        self.assertTrue(impact.endswith("Then what mentions pack-it:ship"), impact)

    def test_tools_tell_every_tool_apart_from_none(self):
        every = self.section("agents/free.html", "tools")
        none = self.section("agents/idle.html", "tools")
        some = self.section("agents/weigher.html", "tools")

        self.assertIn("every tool of the session", every)
        self.assertIn("It has no tools.", none)
        self.assertNotIn("every tool", none)
        self.assertIn("search_threads", some)
        self.assertNotIn("every tool", some)

    def test_callers_stay_open_and_mentions_alone_are_folded(self):
        called = self.page("agents/weigher.html").find("section", id="called-by")[0]
        used = self.page("skills/label.html").find("section", id="used-by")[0]

        self.assertNotIn("folded", called.classes)
        self.assertIn("folded", used.classes)

    def test_a_one_sentence_description_is_shown_once(self):
        label = self.page("skills/label.html")
        pack = self.page("skills/pack-it.html")

        self.assertEqual(label.find("p", cls="description"), [])
        self.assertEqual(label.text().count("Labels a bag."), 1)
        self.assertEqual(len(pack.find("p", cls="description")), 1)


class SiteOrderTests(SiteCase):
    def test_what_a_skill_touches_follows_the_order_of_the_whole_site(self):
        tools = "tools: mcp__{}__go\n"
        site = self.build(
            {
                PLUGIN: manifest("solo"),
                "skills/s/SKILL.md": skill(
                    "s", body="Call the `a-one` agent.\nCall the `b-two` agent.\n"
                ),
                "agents/a-one.md": agent("a-one", extra=tools.format("first")),
                "agents/b-two.md": agent("b-two", extra=tools.format("second")),
                "agents/c-three.md": agent("c-three", extra=tools.format("second")),
            }
        )

        (touches,) = read_page(site, "skills/s.html").find("section", id="touches")

        self.assertLess(touches.text.index("second"), touches.text.index("first"))


class TaskEntryTests(SiteCase):
    def test_a_task_under_never_or_inputs_has_a_box_in_place_of_its_mark(self):
        entries = "- [ ] `mode`: how\n- [x] done already\n"
        body = f"## Never\n\n{entries}\n## Inputs\n\n{entries}"
        files = {PLUGIN: manifest("solo"), "agents/a.md": agent("a", body=body)}
        page = read_page(self.build(files), "agents/a.html")

        for ident in ("never", "receives"):
            with self.subTest(section=ident):
                (section,) = page.find("section", id=ident)
                self.assertNotIn("[", section.text)
        labels = [e.attrs["aria-label"] for e in page.find("span", cls="box")]
        self.assertEqual(labels, ["To do", "Done"] * 4)


class CommandPageTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(COMMAND_FILES)
        self.page = read_page(self.site, "commands/order.html")

    def test_it_says_how_to_call_it_and_copies_the_call(self):
        copy = self.page.find("button", data_copy="/cafe:order")

        self.assertEqual(len(copy), 1)
        self.assertIn("After the name: [drink]", self.page.text())

    def test_it_shows_its_tools_model_instructions_and_what_it_calls(self):
        allowed = [e.text.strip() for e in self.page.find("ul", cls="allowed")]

        self.assertEqual(" ".join(allowed[0].split()), "Bash(kit seal:*) Read")
        self.assertEqual(
            self.page.sections(),
            ["call", "allowed", "flow", "scripts", "mentions", "instructions"],
        )
        self.assertIn("haiku", self.page.text())
        self.assertIn("Run the grinder agent", self.page.text())

    def test_the_pages_it_relates_to_name_it(self):
        agent_page = read_page(self.site, "agents/grinder.html")
        skill_page = read_page(self.site, "skills/brew.html")

        self.assertIn("order", agent_page.find("section", id="called-by")[0].text)
        self.assertIn("order", skill_page.find("section", id="used-by")[0].text)
        self.assertEqual(broken_links(self.site), [])
        self.assertEqual(
            html_problems((self.site / "commands/order.html").read_text(encoding="utf-8")), []
        )


class FolderCommandPageTests(SiteCase):
    def test_a_command_of_no_plugin_is_typed_and_copied_by_its_name_alone(self):
        page = read_page(self.build(FOLDER_COMMAND_FILES), "commands/db-migrate.html")

        call = page.find("div", cls="call")[0]
        self.assertIn("/db:migrate", call.text)
        self.assertEqual(
            [b.attrs["data-copy"] for b in page.find("button", data_copy="/db:migrate")],
            ["/db:migrate"],
        )
        self.assertNotIn("None:", page.text())


class InlineCommandPageTests(SiteCase):
    def test_a_command_without_a_model_has_no_model_fact(self):
        page = read_page(self.build(COMMAND_FILES), "commands/order.html")
        files = {PLUGIN: manifest("cafe"), "commands/go.md": "x"}
        self.root = self.tmp / "other"
        self.root.mkdir()
        plain = read_page(self.build(files), "commands/go.html")

        self.assertIn("Model", page.find("dl", cls="facts")[0].text)
        self.assertNotIn("Model", plain.find("dl", cls="facts")[0].text)

    def test_what_an_entry_says_of_an_external_plugin_is_not_linked_nor_numbered(self):
        source = {"source": "github", "repo": "a/far"}
        copy = self.tmp / "far"
        self.write(
            {
                ".claude-plugin/plugin.json": manifest("far"),
                # Its own marketplace, with an entry of the same name, is not the one that was read.
                ".claude-plugin/marketplace.json": '{\n"go": {}}',
                "agents/grinder.md": agent(),
            },
            copy,
        )
        entry = {"name": "far", "source": source, "commands": {"go": {"content": "`grinder`"}}}
        model = self.read(
            {MARKETPLACE: marketplace(entry)},
            repository="acme/tools",
            plugin_paths={"far": copy},
        )

        site = self.build_model(model)

        self.assertEqual([relation.line for relation in model.relations], [0])
        for path in ("commands/go.html", "agents/grinder.html", "flow.html"):
            with self.subTest(path=path):
                page = read_page(site, path)
                self.assertEqual([h for h in page.hrefs() if "marketplace.json" in h], [])
                self.assertNotIn("marketplace.json:", page.text())
        self.assertIn("marketplace.json", read_page(site, "agents/grinder.html").text())


if __name__ == "__main__":
    unittest.main()
