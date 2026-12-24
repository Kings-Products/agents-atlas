import json
from typing import ClassVar

from agents_atlas import ItemKind
from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill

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

    def test_a_skill_that_is_the_whole_plugin_takes_the_name_of_the_plugin(self):
        plugin = self.plugin({"SKILL.md": "---\ndescription: x\n---\n"})

        self.assertEqual([item.name for item in plugin.skills], ["demo"])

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

    def test_evals_is_not_read_when_another_folder_is_set(self):
        plugin = self.plugin(
            {
                PLUGIN: manifest(experimental={"evals": "./qa"}),
                "evals/old/prompt.md": "old",
            }
        )

        self.assertEqual(plugin.evals, [])


class CommandReadTests(RepoCase):
    def commands(self, files, **options):
        return {c.name: c for c in self.plugin(files, **options).slash_commands}

    def test_a_command_is_named_by_its_path_and_not_by_its_front_matter(self):
        commands = self.commands(
            {
                "commands/review.md": "---\nname: other\n---\nGo.\n",
                "commands/db/migrate.md": "x",
                "commands/README.md": "x",
                "commands/notes.txt": "x",
            }
        )

        self.assertEqual(list(commands), ["README", "db:migrate", "review"])

    def test_a_folder_with_a_skill_file_is_one_command(self):
        files = {"commands/db/seed/SKILL.md": "x", "commands/db/seed/notes.md": "x"}
        model = self.read({PLUGIN: manifest(), **files})

        found = model.plugins[0].slash_commands
        self.assertEqual(
            [(command.name, command.files) for command in found], [("db:seed", ("notes.md",))]
        )
        self.assertEqual(model.problems, [])

    def test_the_front_matter_gives_what_the_command_page_shows(self):
        front = (
            "---\ndescription: Ships it.\nargument-hint: [branch]\n"
            "allowed-tools: Bash(git add:*), Read Grep\nmodel: opus\n---\n## 1. Go\n"
        )

        command = self.commands({"commands/ship.md": front})["ship"]

        self.assertEqual(
            (command.description, command.argument_hint, command.allowed_tools, command.model),
            ("Ships it.", "[branch]", ("Bash(git add:*)", "Read", "Grep"), "opus"),
        )
        self.assertEqual([step.title for step in command.steps], ["Go"])

    def test_without_a_description_the_first_line_stands_for_it_with_no_problem(self):
        model = self.read({PLUGIN: manifest(), "commands/a.md": "\n# Do the thing\n\nNow.\n"})

        self.assertEqual(model.plugins[0].slash_commands[0].description, "Do the thing")
        self.assertEqual(model.problems, [])

    def test_excluded_and_linked_commands_are_not_read(self):
        self.write({"outside.md": "x"}, root=self.tmp)
        (self.root / "commands").mkdir()
        (self.root / "commands/link.md").symlink_to(self.tmp / "outside.md")

        commands = self.commands(
            {"commands/skip.md": "x", "agents-atlas.yml": "exclude: [commands/skip.md]"}
        )

        self.assertEqual(commands, {})

    def test_a_command_named_as_a_skill_is_listed_and_reported(self):
        model = self.read(
            {PLUGIN: manifest(), "skills/brew/SKILL.md": skill(), "commands/brew.md": "x"}
        )

        self.assertEqual(len(model.plugins[0].slash_commands), 1)
        self.assertEqual(
            self.problems(model),
            [("commands/brew.md", "a skill is also named brew")],
        )

    def test_the_commands_of_the_config_rules_are_found_in_a_command_too(self):
        config = "commands:\n  - prefix: kit\n    repository: acme/scripts\n"

        command = self.commands(
            {"agents-atlas.yml": config, "commands/go.md": "Run `kit seal`.\n"}
        )["go"]

        self.assertEqual([found.command for found in command.commands], ["kit seal"])

    def test_an_eval_tagged_with_a_command_belongs_to_it(self):
        plugin = self.plugin(
            {
                "commands/go.md": "x",
                "evals/first/prompt.md": "---\ntags: [go]\n---\nGo.\n",
            }
        )

        self.assertEqual(plugin.slash_commands[0].evals, ("first",))

    def test_the_json_form_has_commands_only_when_there_are_any(self):
        without = self.read({PLUGIN: manifest()}).to_dict()["plugins"][0]
        self.write({"commands/go.md": "x"})

        self.assertNotIn("slash_commands", without)
        self.assertEqual(self.read().to_dict()["plugins"][0]["slash_commands"][0]["name"], "go")

    def test_two_files_with_one_command_name_give_one_command_and_a_problem(self):
        model = self.read(
            {PLUGIN: manifest(commands=["./a/", "./b/"]), "a/go.md": "x", "b/go.md": "x"}
        )

        self.assertEqual([c.source for c in model.plugins[0].slash_commands], ["a/go.md"])
        self.assertEqual(self.problems(model), [("b/go.md", "command name go is already used")])

    def test_a_source_of_the_map_that_is_not_markdown_is_a_problem(self):
        model = self.read(
            {PLUGIN: manifest(commands={"go": {"source": "./go.txt"}}), "go.txt": "x"}
        )

        self.assertEqual(model.plugins[0].slash_commands, [])
        self.assertEqual(self.problems(model), [("go.txt", "a command source must be a .md file")])

    def test_an_inline_command_of_a_plugin_in_a_folder_points_at_its_manifest(self):
        model = self.read(
            {
                MARKETPLACE: marketplace({"name": "demo", "source": "./demo"}),
                "demo/.claude-plugin/plugin.json": manifest(commands={"go": {"content": "x"}}),
            }
        )

        command = model.plugins[0].slash_commands[0]
        self.assertEqual(command.source, "demo/.claude-plugin/plugin.json")

    def test_an_inline_command_has_no_steps_and_no_scripts(self):
        config = "commands:\n  - prefix: kit\n    repository: acme/scripts\n"
        content = "## 1. Seal\n\nRun `kit seal`.\n"

        command = self.commands(
            {"agents-atlas.yml": config, PLUGIN: manifest(commands={"go": {"content": content}})}
        )["go"]

        self.assertEqual((command.steps, command.commands), ((), ()))

    def test_a_lone_surrogate_in_inline_text_never_reaches_the_model(self):
        content = "---\ndescription: a \ud800 b\nmodel: m\ud800\n---\nbody \ud800\n"

        model = self.read({PLUGIN: manifest(commands={"go\ud800": {"content": content}})})

        json.dumps(model.to_dict(), ensure_ascii=False).encode("utf-8")
        command = model.plugins[0].slash_commands[0]
        self.assertEqual((command.name, command.description), ("go\ufffd", "a \ufffd b"))

    def test_allowed_tools_that_are_a_mapping_are_a_problem_and_not_listed(self):
        model = self.read(
            {PLUGIN: manifest(), "commands/go.md": "---\nallowed-tools: {Bash: git}\n---\nx\n"}
        )

        self.assertEqual(model.plugins[0].slash_commands[0].allowed_tools, ())
        self.assertEqual(
            self.problems(model), [("commands/go.md", "allowed-tools is not a text or a list")]
        )

    def inline_lines(self, names):
        """The line of the relation each plugin's inline command has to its own agent."""
        entries = [
            {"name": name, "source": f"./{name}", "commands": {cmd: {"content": "`grinder`"}}}
            for name, cmd in names
        ]
        files = {MARKETPLACE: json.dumps(json.loads(marketplace(*entries)), indent=2)}
        for name, _ in names:
            files[f"{name}/.claude-plugin/plugin.json"] = manifest(name)
            files[f"{name}/agents/grinder.md"] = agent()
        found = self.read(files).relations
        return [relation.line for relation in found]

    def test_an_inline_command_points_at_the_line_of_its_entry_when_only_one_has_the_name(self):
        lines = self.inline_lines([("a", "one"), ("b", "two")])

        self.assertEqual(len(set(lines)), 2)
        self.assertNotIn(0, lines)

    def test_two_entries_of_one_name_in_a_marketplace_get_no_line(self):
        self.assertEqual(self.inline_lines([("a", "status"), ("b", "status")]), [0, 0])


class SkillFolderReadTests(RepoCase):
    CONFIG: ClassVar = {"agents-atlas.yml": "skills: [{path: loose}]"}

    def test_the_subfolders_with_a_skill_are_its_skills_and_nothing_else_is_read(self):
        model = self.read(
            {
                **self.CONFIG,
                "loose/SKILL.md": skill("at-root"),
                "loose/brew/SKILL.md": skill("brew"),
                "loose/brew/notes.md": "x",
                "loose/group/deep/SKILL.md": skill("deep"),
                "loose/agents/a.md": agent("a"),
                "loose/commands/c.md": "x",
                "loose/evals/brew/prompt.md": "x",
            }
        )

        entry = model.plugins[0]
        self.assertEqual([item.name for item in entry.skills], ["brew"])
        self.assertEqual((entry.agents, entry.evals, model.problems), ([], [], []))
        self.assertEqual(entry.skills[0].source, "loose/brew/SKILL.md")
        self.assertEqual(entry.skills[0].files, ("notes.md",))

    def test_bad_and_excluded_skills_do_not_stop_the_others(self):
        self.write(
            {
                "agents-atlas.yml": "skills: [{path: loose}]\nexclude: [loose/draft]",
                "loose/brew/SKILL.md": skill("brew"),
                "loose/draft/SKILL.md": skill("draft"),
                "loose/copy/SKILL.md": skill("brew"),
            }
        )
        (self.root / "loose/bad").mkdir()
        (self.root / "loose/bad/SKILL.md").write_bytes(b"\xff")

        model = self.read()

        self.assertEqual([item.name for item in model.plugins[0].skills], ["brew"])
        self.assertEqual(
            self.problems(model),
            [
                ("loose/bad/SKILL.md", "not UTF-8 text"),
                ("loose/copy/SKILL.md", "name brew is already used"),
            ],
        )

    def test_a_folder_that_a_plugin_covers_is_left_out(self):
        model = self.read(
            {
                PLUGIN: manifest(),
                "agents-atlas.yml": "skills: [{path: skills, name: loose}]",
                "skills/brew/SKILL.md": skill(),
            }
        )

        self.assertEqual([entry.name for entry in model.plugins], ["demo"])
        self.assertEqual(
            self.problems(model),
            [
                ("skills", "no skill to list, so the folder is left out"),
                ("skills", "skills already listed: 1 not repeated"),
            ],
        )

    def test_a_folder_lists_only_what_the_plugins_do_not(self):
        model = self.read(
            {
                MARKETPLACE: marketplace(
                    {"name": "demo", "source": "./", "skills": ["./loose/brew"]}
                ),
                **self.CONFIG,
                "loose/brew/SKILL.md": skill("brew"),
                "loose/tea/SKILL.md": skill("tea"),
            }
        )

        demo, loose = model.plugins
        self.assertEqual([item.name for item in demo.skills], ["brew"])
        self.assertEqual([item.name for item in loose.skills], ["tea"])

    def test_a_local_copy_with_the_same_path_takes_nothing_from_a_folder(self):
        source = {"source": "github", "repo": "a/far"}
        copy = self.tmp / "far"
        self.write({"skills/one/SKILL.md": skill("one")}, copy)

        model = self.read(
            {
                MARKETPLACE: marketplace({"name": "far", "source": source}),
                "agents-atlas.yml": "skills: [{path: skills, name: loose}]",
                "skills/one/SKILL.md": skill("one"),
            },
            plugin_paths={"far": copy},
        )

        self.assertEqual(
            [(e.name, [s.name for s in e.skills]) for e in model.plugins],
            [("far", ["one"]), ("loose", ["one"])],
        )
        self.assertEqual(model.problems, [])

    def test_a_folder_reached_by_two_entries_is_listed_once(self):
        model = self.read(
            {
                "agents-atlas.yml": "skills: [{path: a}, {path: a/b, name: inner}]",
                "a/b/SKILL.md": skill("outer"),
                "a/b/c/SKILL.md": skill("inner"),
                "a/b/c/d/SKILL.md": skill("deepest"),
            }
        )
        nested = self.read({"agents-atlas.yml": "skills: [{path: a/b}, {path: a/b/c, name: x}]"})

        self.assertEqual(
            [[s.name for s in e.skills] for e in model.plugins], [["outer"], ["inner"]]
        )
        self.assertEqual(
            [[s.name for s in e.skills] for e in nested.plugins], [["inner"], ["deepest"]]
        )

    def test_an_empty_folder_is_a_problem_and_not_an_entry(self):
        self.write({PLUGIN: manifest(), **self.CONFIG})
        (self.root / "loose").mkdir()

        model = self.read()

        self.assertEqual([entry.name for entry in model.plugins], ["demo"])
        self.assertEqual(
            self.problems(model), [("loose", "no skill to list, so the folder is left out")]
        )


class GroupReadTests(RepoCase):
    def test_an_agent_is_called_what_its_front_matter_says_in_any_subfolder(self):
        model = self.read(
            {
                ".claude/agents/review/deep/x.md": agent("taster"),
                ".claude/agents/README.md": agent("readme"),
                ".claude/agents/notes.md": "# Notes\n",
                ".claude/agents/half.md": "---\ndescription: d\n---\nx\n",
            }
        )

        self.assertEqual([item.name for item in model.plugins[0].agents], ["taster"])
        reason = "no name in its front matter, so it is not listed as an agent"
        self.assertEqual(
            self.problems(model),
            [(".claude/agents/half.md", reason), (".claude/agents/notes.md", reason)],
        )

    def test_an_agent_claude_code_would_skip_is_left_out_and_reported(self):
        files = {
            "dash.md": agent("-dash"),
            "colon.md": agent("a:b"),
            "long.md": agent("a" * 257),
            "fits.md": agent("b" * 256),
            "mute.md": "---\nname: mute\n---\nx\n",
            "late.md": "\n" + agent("late"),
        }
        model = self.read({f".claude/agents/{name}": text for name, text in files.items()})

        self.assertEqual([item.name for item in model.plugins[0].agents], ["b" * 256])
        ending = ", so it is not listed as an agent"
        self.assertEqual(
            [(path, reason.removesuffix(ending)) for path, reason in self.problems(model)],
            [
                (".claude/agents/colon.md", "its name has a :"),
                (".claude/agents/dash.md", "its name starts with -"),
                (".claude/agents/late.md", "no name in its front matter"),
                (".claude/agents/long.md", "its name is longer than 256 characters"),
                (".claude/agents/mute.md", "no description in its front matter"),
            ],
        )

    def test_a_plugin_keeps_an_agent_with_no_description(self):
        plugin = self.plugin({"agents/mute.md": "---\nname: mute\n---\nx\n"})

        self.assertEqual([item.name for item in plugin.agents], ["mute"])

    def test_a_skill_file_is_not_an_agent_of_the_same_folder(self):
        config = "skills: [{path: kit, name: Shop}]\nagents: [{path: kit, name: Shop}]"
        model = self.read({"agents-atlas.yml": config, "kit/brew/SKILL.md": skill("brew")})

        group = model.plugins[0]
        self.assertEqual([item.name for item in group.skills], ["brew"])
        self.assertEqual(group.agents, [])
        self.assertEqual(self.problems(model), [])

    def test_a_root_commands_folder_found_alone_needs_front_matter(self):
        model = self.read(
            {
                "commands/close.md": "---\ndescription: Closes.\n---\nClose.\n",
                "commands/notes.md": "# Notes of a program\n",
                ".claude/commands/open.md": "Open.\n",
            }
        )

        found = [[item.name for item in group.slash_commands] for group in model.plugins]
        self.assertEqual(found, [["open"], ["close"]])
        self.assertEqual(
            self.problems(model),
            [("commands/notes.md", "no front matter, so it is not listed as a command")],
        )

    def test_a_configured_commands_folder_takes_a_file_without_front_matter(self):
        model = self.read(
            {"agents-atlas.yml": "slash_commands: [{path: commands}]", "commands/go.md": "Go.\n"}
        )

        self.assertEqual([item.name for item in model.plugins[0].slash_commands], ["go"])
        self.assertEqual(self.problems(model), [])

    def test_a_skill_wins_over_a_command_of_its_name(self):
        model = self.read(
            {
                ".claude/skills/brew/SKILL.md": skill("brew"),
                ".claude/commands/brew.md": "Old.\n",
                ".claude/commands/db/migrate.md": "Migrate.\n",
            }
        )

        group = model.plugins[0]
        self.assertEqual([item.name for item in group.slash_commands], ["db:migrate"])
        self.assertEqual(
            self.problems(model),
            [
                (
                    ".claude/commands/brew.md",
                    "not listed: a skill is also named brew, and Claude Code runs the skill",
                )
            ],
        )

    def test_a_group_leaves_out_the_agents_and_commands_of_the_plugins(self):
        config = (
            "agents: [{path: agents, name: loose}]\nslash_commands: [{path: commands, name: loose}]"
        )
        model = self.read(
            {
                PLUGIN: manifest(),
                "agents-atlas.yml": config,
                "agents/grinder.md": agent(),
                "commands/serve.md": "Serve.\n",
            }
        )

        self.assertEqual([entry.name for entry in model.plugins], ["demo"])
        self.assertEqual(
            self.problems(model),
            [
                (".", "no agent or command to list, so the folder is left out"),
                ("agents", "agents already listed: 1 not repeated"),
                ("commands", "commands already listed: 1 not repeated"),
            ],
        )
