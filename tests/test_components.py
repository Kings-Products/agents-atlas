"""Where a plugin's items are, as its manifest and marketplace entry say."""

from typing import ClassVar

from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill


def named(items) -> list[str]:
    return [item.name for item in items]


class SkillPathTests(RepoCase):
    def test_entries_at_the_marketplace_root_load_only_the_skills_they_list(self):
        model = self.read(
            {
                MARKETPLACE: marketplace(
                    {"name": "a", "source": "./", "strict": False, "skills": ["./skills/one"]},
                    {"name": "b", "source": "./", "strict": False, "skills": ["./skills/two"]},
                ),
                "skills/one/SKILL.md": skill("one"),
                "skills/two/SKILL.md": skill("two"),
            }
        )

        self.assertEqual([named(p.skills) for p in model.plugins], [["one"], ["two"]])

    def test_below_the_root_the_entry_adds_to_the_skills_folder(self):
        model = self.read(
            {
                MARKETPLACE: marketplace({"name": "a", "source": "./a", "skills": "./extra"}),
                "a/skills/one/SKILL.md": skill("one"),
                "a/extra/two/SKILL.md": skill("two"),
            }
        )

        self.assertEqual(named(model.plugins[0].skills), ["one", "two"])

    def test_the_manifest_adds_to_the_skills_folder(self):
        model = self.read(
            {
                PLUGIN: manifest(skills=["./extra/two", "./skills/"]),
                "skills/one/SKILL.md": skill("one"),
                "extra/two/SKILL.md": skill("two"),
            }
        )

        self.assertEqual(named(model.plugins[0].skills), ["one", "two"])
        self.assertEqual(self.problems(model), [])

    def test_the_listed_root_is_a_skill_named_after_the_plugin(self):
        plugin = self.plugin(
            {PLUGIN: manifest(skills="."), "SKILL.md": "---\ndescription: d\n---\n"}
        )

        self.assertEqual((named(plugin.skills), plugin.skills[0].files), (["demo"], ()))

    def test_a_single_skill_at_the_root_is_read(self):
        plugin = self.plugin({"SKILL.md": skill("solo")})

        self.assertEqual((named(plugin.skills), plugin.skills[0].source), (["solo"], "SKILL.md"))

    def test_a_root_skill_is_ignored_when_there_is_a_skills_folder(self):
        plugin = self.plugin({"SKILL.md": skill("solo"), "skills/one/SKILL.md": skill("one")})

        self.assertEqual(named(plugin.skills), ["one"])

    def test_paths_that_leave_the_plugin_or_do_not_exist_are_problems(self):
        model = self.read({PLUGIN: manifest(skills=["../x", "/etc", "./gone", 1])})

        reasons = " | ".join(problem.reason for problem in model.problems)
        self.assertEqual(reasons.count("is not inside the plugin"), 3)
        self.assertIn("listed skills folder not found", reasons)

    def test_a_strict_false_entry_that_repeats_components_does_not_load(self):
        entry = {"name": "a", "source": "./a", "strict": False, "skills": "./skills"}

        model = self.read(
            {
                MARKETPLACE: marketplace(entry),
                f"a/{PLUGIN}": manifest("a"),
                "a/skills/one/SKILL.md": skill(),
            }
        )

        self.assertFalse(model.plugins[0].read)
        self.assertIn("does not load it", model.problems[0].reason)


class AgentPathTests(RepoCase):
    def test_listed_agent_files_replace_the_agents_folder(self):
        plugin = self.plugin(
            {
                PLUGIN: manifest(agents="./custom/deep/two.md"),
                "agents/one.md": agent("one"),
                "custom/deep/two.md": agent("two"),
            }
        )

        self.assertEqual(named(plugin.agents), ["two"])

    def test_the_entry_and_the_manifest_lists_are_joined(self):
        model = self.read(
            {
                MARKETPLACE: marketplace({"name": "a", "source": "./a", "agents": ["./x.md"]}),
                f"a/{PLUGIN}": manifest("a", agents=["./y.md"]),
                "a/x.md": agent("x"),
                "a/y.md": agent("y"),
                "a/agents/z.md": agent("z"),
            }
        )

        self.assertEqual(named(model.plugins[0].agents), ["x", "y"])

    def test_a_folder_in_an_agents_list_is_a_problem(self):
        model = self.read({PLUGIN: manifest(agents="./custom"), "custom/a.md": agent()})

        self.assertIn(".md file", model.problems[0].reason)

    def test_subfolders_of_agents_are_part_of_the_name(self):
        plugin = self.plugin(
            {"agents/review/security.md": agent("audit"), "agents/review/sub/x.md": "text"}
        )

        self.assertEqual(named(plugin.agents), ["review:audit", "review:sub:x"])

    def test_readme_files_in_agents_are_not_agents(self):
        plugin = self.plugin({"agents/README.md": "# Agents", "agents/a/README.md": "# More"})

        self.assertEqual(plugin.agents, [])


class UnsupportedTests(RepoCase):
    def test_commands_are_one_problem_with_their_count(self):
        model = self.read({PLUGIN: manifest(), "commands/a.md": "a", "commands/db/b.md": "b"})

        self.assertEqual(
            self.problems(model), [("commands", "commands are not supported yet: 2 not read")]
        )

    def test_commands_declared_in_the_manifest_are_counted(self):
        model = self.read({PLUGIN: manifest(commands={"a": {"content": "x"}})})

        self.assertIn("1 not read", model.problems[0].reason)

    def test_case_yaml_and_grouped_evals_are_one_problem_each(self):
        model = self.read(
            {
                PLUGIN: manifest(),
                "evals/one/case.yaml": "name: one",
                "evals/two/case.yaml": "name: two",
                "evals/group/three/prompt.md": "x",
                "evals/group/four/case.yaml": "x",
                "evals/results/run/prompt.md": "x",
                "evals/notes/readme.txt": "x",
            }
        )

        self.assertEqual(
            [reason for _, reason in self.problems(model)],
            [
                "evals grouped in subfolders are not supported yet: 2 not read",
                "evals with only case.yaml are not supported yet: 2 not read",
            ],
        )

    def test_another_evals_folder_is_a_problem(self):
        model = self.read(
            {PLUGIN: manifest(experimental={"evals": "./qa"}), "qa/one/prompt.md": "x"}
        )

        self.assertEqual(
            self.problems(model),
            [("qa", "another evals folder is not supported yet: 1 cases not read")],
        )


class NameTests(RepoCase):
    FILES: ClassVar[dict[str, str]] = {
        MARKETPLACE: marketplace(
            {"name": "entry", "source": "./p"}, {"name": "q", "source": "./q"}
        ),
        f"p/{PLUGIN}": manifest("real"),
        "p/agents/g-x.md": agent("g-x"),
        "q/skills/s/SKILL.md": skill("s", body="Launch `real:g-x`.\n"),
    }

    def test_references_use_the_manifest_name_and_installing_uses_the_entry(self):
        model = self.read(self.FILES)

        plugin = model.plugins[0]
        self.assertEqual(
            (plugin.name, plugin.namespace, plugin.install),
            ("entry", "real", "claude plugin install entry@market"),
        )
        self.assertEqual(
            [(r.target.plugin, str(r.kind)) for r in model.relations], [("entry", "calls")]
        )


class QualifiedNameTests(RepoCase):
    def test_a_name_written_with_the_plugin_name_is_the_short_name(self):
        self.write({PLUGIN: manifest(), "skills/brew/SKILL.md": skill("demo:brew")})

        self.assertEqual([item.name for item in self.read().plugins[0].skills], ["brew"])
