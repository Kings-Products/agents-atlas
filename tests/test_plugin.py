from agents_atlas import ItemKind
from helpers import PLUGIN, RepoCase, agent, manifest, skill

GRADER = "---\ntype: tool_used\ntool: Skill\nmin: 1\nweight: 2\n---\nChecks it.\n"


def case(name: str, tags: str = "[trigger]") -> str:
    return f"---\nname: {name}\ndescription: Tests it.\ntags: {tags}\n---\nDo it.\n"


class SkillAndAgentTests(RepoCase):
    def test_a_skill_holds_what_its_page_needs(self):
        body = "# Brew\n\n## 1. Boil\n\n## What it never does\n\n- Spill\n"

        plugin = self.plugin(
            {
                "skills/brew/SKILL.md": skill(description='Brews. Say "brew".', body=body),
                "skills/brew/scripts/boil.py": "",
                "skills/brew/.hidden": "",
            }
        )

        found = plugin.skills[0]
        self.assertEqual(
            (found.summary, found.phrases, found.limits, found.files),
            ("Brews.", ("brew",), ("Spill",), ("scripts/boil.py",)),
        )
        self.assertEqual([step.title for step in found.steps], ["Boil"])
        self.assertTrue(found.body.startswith("# Brew"))

    def test_a_numbered_step_is_not_the_limits_section(self):
        body = "## 1. Save, never optional\n\n- a\n\n## Never\n\n- b\n"

        plugin = self.plugin({"skills/brew/SKILL.md": skill(body=body)})

        self.assertEqual(plugin.skills[0].limits, ("b",))

    def test_an_agent_holds_what_its_page_needs(self):
        body = "## Input\n\n- `BEANS`\n\n## Report\n\n```\n## ground\n```\n\n## Never\n\n- Burn\n"

        plugin = self.plugin(
            {"agents/grinder.md": agent(body=body, extra="model: haiku\ntools: Read\n")}
        )

        found = plugin.agents[0]
        self.assertEqual(
            (found.model, found.inputs, found.outputs, found.limits),
            ("haiku", ("BEANS",), "```\n## ground\n```", ("Burn",)),
        )
        self.assertEqual(found.tools[0].service, "Files")

    def test_one_bad_file_never_stops_the_others(self):
        self.write({PLUGIN: manifest(), "agents/good.md": agent("good")})
        (self.root / "agents/binary.md").write_bytes(b"\xff")

        model = self.read()

        self.assertEqual([item.name for item in model.plugins[0].agents], ["good"])
        self.assertEqual(self.problems(model), [("agents/binary.md", "not UTF-8 text")])

    def test_a_missing_name_is_no_problem_and_the_folder_or_file_name_stands_in(self):
        text = "---\ndescription: x\n---\n"

        model = self.read({PLUGIN: manifest(), "skills/brew/SKILL.md": text, "agents/cup.md": text})

        plugin = model.plugins[0]
        self.assertEqual((plugin.skills[0].name, plugin.agents[0].name), ("brew", "cup"))
        self.assertEqual(self.problems(model), [])

    def test_a_second_item_with_the_same_name_is_left_out(self):
        model = self.read(
            {PLUGIN: manifest(), "agents/a.md": agent("same"), "agents/b.md": agent("same")}
        )

        self.assertEqual(len(model.plugins[0].agents), 1)
        self.assertEqual(self.problems(model), [("agents/b.md", "name same is already used")])


class EvalTests(RepoCase):
    def evals(self, *cases: tuple[str, str]):
        files = {
            "skills/brew/SKILL.md": skill("brew"),
            "skills/brew-cold/SKILL.md": skill("brew-cold"),
            "agents/grinder.md": agent(),
        }
        for name, tags in cases:
            files[f"evals/{name}/prompt.md"] = case(name, tags)
        return self.plugin(files)

    def test_the_owner_comes_from_the_tags_first(self):
        plugin = self.evals(("brew-cold-x", "[trigger, grinder]"))

        self.assertEqual(plugin.evals[0].owner.name, "grinder")
        self.assertEqual(plugin.evals[0].owner.kind, ItemKind.AGENT)
        self.assertEqual(plugin.agents[0].evals, ("brew-cold-x",))

    def test_without_a_tag_the_longest_name_that_prefixes_the_eval_owns_it(self):
        plugin = self.evals(("brew-cold-trigger", "[trigger]"))

        self.assertEqual(plugin.evals[0].owner.name, "brew-cold")

    def test_an_eval_of_no_item_stays_on_the_plugin(self):
        plugin = self.evals(("brewery", "[negative]"))

        self.assertIsNone(plugin.evals[0].owner)

    def test_graders_keep_their_type_settings_and_text(self):
        plugin = self.plugin({"evals/a/prompt.md": case("a"), "evals/a/graders/fired.md": GRADER})

        grader = plugin.evals[0].graders[0]
        self.assertEqual(
            (grader.name, grader.type, grader.settings, grader.text),
            ("fired", "tool_used", {"tool": "Skill", "min": 1, "weight": 2}, "Checks it."),
        )
        self.assertEqual(plugin.evals[0].path, "evals/a/prompt.md")


class ComponentFileTests(RepoCase):
    def test_a_root_skill_lists_its_files_without_the_other_components(self):
        plugin = self.plugin(
            {
                "SKILL.md": skill(),
                "reference.md": "r",
                "scripts/go.sh": "g",
                "agents/grinder.md": agent(),
                "evals/a/prompt.md": "p",
                ".gitignore": "x",
            }
        )

        self.assertEqual(plugin.skills[0].files, ("reference.md", "scripts/go.sh"))

    def test_the_files_of_a_commands_folder_are_counted(self):
        model = self.read(
            {
                PLUGIN: manifest(commands="./commands/"),
                "commands/a.md": "a",
                "commands/sub/b.md": "b",
            }
        )

        self.assertEqual(
            self.problems(model),
            [("commands", "commands are not supported yet: 2 not read")],
        )

    def test_evals_is_not_read_when_another_folder_is_set(self):
        plugin = self.plugin(
            {
                PLUGIN: manifest(experimental={"evals": "./qa"}),
                "evals/old/prompt.md": "old",
            }
        )

        self.assertEqual(plugin.evals, [])
