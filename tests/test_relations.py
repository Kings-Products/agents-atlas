import time

from agents_atlas import RelationKind
from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill


class RelationTests(RepoCase):
    def relations(self, body: str, description: str = "Grinds beans.", name: str = "grinder"):
        self.write(
            {
                PLUGIN: manifest(),
                "skills/brew/SKILL.md": skill(body=body),
                f"agents/{name}.md": agent(name, description),
            }
        )
        return [r for r in self.read().relations if r.source.name == "brew"]

    def kinds(self, body: str, **options) -> list[RelationKind]:
        return [relation.kind for relation in self.relations(body, **options)]

    def test_a_name_in_code_is_a_mention_with_its_evidence(self):
        found = self.relations("## 1. Go\n\nSee `grinder`.\n")[0]

        self.assertEqual(
            (found.kind, found.file, found.line, found.excerpt, found.step.number),
            (RelationKind.MENTIONS, "skills/brew/SKILL.md", 8, "See `grinder`.", "1"),
        )

    def test_a_name_inside_a_longer_word_or_path_does_not_count(self):
        body = "`grinders`, coffee-grinder agent, lib/grinder agent, grinder.py agent\n"

        self.assertEqual(self.relations(body), [])

    def test_a_single_word_name_in_prose_needs_the_word_skill_or_agent(self):
        self.assertEqual(self.relations("The grinder is loud.\n"), [])
        self.assertEqual(self.kinds("The grinder agent.\n"), [RelationKind.MENTIONS])

    def test_a_verb_that_hands_work_to_an_agent_is_a_call(self):
        for body in (
            "Call `grinder`.\n",
            "Hand the beans to the `grinder` agent.\n",
            "Hand `grind beans.json` to `grinder`.\n",
        ):
            with self.subTest(body=body):
                self.assertEqual(self.kinds(body), [RelationKind.CALLS])

    def test_a_negated_verb_is_only_a_mention(self):
        self.assertEqual(self.kinds("Never call `grinder` here.\n"), [RelationKind.MENTIONS])

    def test_the_declaration_of_the_target_makes_a_call(self):
        descriptions = (
            "Grinds. Called by the brew skill.",
            "Grinds. Called by the roast skill (and brew) before use.",
            "Grinds, for the brew skill.",
            "Grinds. Called by every demo skill.",
        )
        for description in descriptions:
            with self.subTest(description=description):
                kinds = self.kinds("Uses `grinder`.\n", description=description)

                self.assertEqual(kinds, [RelationKind.CALLS])

    def test_a_call_known_only_from_the_declaration_points_at_it(self):
        found = self.relations("Nothing.\n", description="Grinds. Called by the brew skill.")[0]

        self.assertEqual(
            (found.file, found.line, found.excerpt, found.step),
            ("agents/grinder.md", 3, "Called by the brew skill", None),
        )

    def test_a_name_after_the_clause_is_not_a_caller(self):
        description = "Grinds. Called by the roast skill after the brew step."

        self.assertEqual(self.relations("Nothing.\n", description=description), [])

    def test_the_evidence_prefers_the_line_that_hands_work_over(self):
        found = self.relations("## 1. A\n\n`grinder`\n\n## 2. B\n\nRun `grinder`.\n")[0]

        self.assertEqual((found.line, found.step.number), (12, "2"))

    def test_a_heading_is_not_joined_to_the_text_under_it(self):
        self.assertEqual(
            self.kinds("## What to call\n`grinder` is loud.\n"), [RelationKind.MENTIONS]
        )

    def test_a_mention_in_another_plugin_uses_the_manifest_name(self):
        self.write(
            {
                MARKETPLACE: marketplace(
                    {"name": "a", "source": "./a"}, {"name": "listed", "source": "./b"}
                ),
                "a/skills/brew/SKILL.md": skill(body="See `real:roaster`.\n"),
                f"b/{PLUGIN}": manifest("real"),
                "b/skills/roaster/SKILL.md": skill("roaster"),
            }
        )

        found = [(r.target.plugin, r.target.name) for r in self.read().relations]

        self.assertEqual(found, [("listed", "roaster")])

    def test_another_plugin_is_only_reached_by_its_qualified_name(self):
        files = {
            MARKETPLACE: marketplace(
                {"name": "a", "source": "./a"}, {"name": "b", "source": "./b"}
            ),
            "a/skills/brew/SKILL.md": skill(body="`grinder` and `b:roaster`\n"),
            "b/agents/grinder.md": agent(),
            "b/agents/roaster.md": agent("roaster"),
        }

        relations = self.read(files).relations

        self.assertEqual([(r.target.plugin, r.target.name) for r in relations], [("b", "roaster")])

    def test_phrasings_that_hand_work_to_an_agent(self):
        for body in (
            "Screen each with a `grinder`.\n",
            "Grind through an `grinder`.\n",
            "Grind it using the `grinder` subagent.\n",
            "Dispatch `grinder`.\n",
            "Keep dispatching the `grinder`.\n",
            "Use the `grinder` agent to grind.\n",
            "Spawn two `grinder` agents.\n",
            "Launch the plugin's `grinder` agent.\n",
            "Launch the plugin\u2019s `grinder` agent.\n",
            "Run **`grinder`** now.\n",
            "Launch the\n`grinder` agent.\n",
            "- Then launch\n  `grinder`.\n",
            "Launch the grinder agent.\n",
            "If it is not ready, run `grinder`.\n",
            "Do not stop. Run `grinder`.\n",
            "## 2. Call the `grinder` agent\n",
        ):
            with self.subTest(body=body):
                self.assertEqual(self.kinds(body), [RelationKind.CALLS])

    def test_phrasings_that_do_not_hand_work_over(self):
        for body in (
            "Don\u2019t call `grinder`.\n",
            "You cannot run `grinder`.\n",
            "We can't run `grinder`, so stop.\n",
            "You won't spawn `grinder`.\n",
            "You shouldn't spawn `grinder`.\n",
            "Avoid running it and avoid the step that would run `grinder`.\n",
            "Do this instead of work that would run `grinder`.\n",
            "Rather than call `grinder`, stop.\n",
            "The review skill calls `grinder` itself.\n",
            "The results come with `grinder`.\n",
            "Compare it with the `grinder`.\n",
            "```\nrun `grinder`\n```\n",
            "Call the\n\n`grinder`.\n",
            "Suggest `Use the grinder agent to check` to the user.\n",
        ):
            with self.subTest(body=body):
                self.assertNotIn(RelationKind.CALLS, self.kinds(body))

    def test_the_skill_that_is_the_subject_still_calls(self):
        self.assertEqual(self.kinds("The brew skill calls `grinder`.\n"), [RelationKind.CALLS])

    def test_a_single_word_agent_needs_the_word_agent_in_prose(self):
        self.assertEqual(self.relations("Call a grinder.\n"), [])

    def test_a_negated_declaration_is_no_call(self):
        for description in (
            "Grinds. Not used by the brew skill.",
            "Grinds. Never called by brew.",
            "Grinds. Called by roast, never by brew.",
            "Grinds. Called by roast but not brew.",
            "Grinds. Not for the brew skill.",
        ):
            with self.subTest(description=description):
                self.assertEqual(self.relations("z\n", description=description), [])

    def test_a_declaration_split_over_lines_counts(self):
        description = "|\n  Grinds. Called by the\n  brew skill."

        self.assertEqual(self.kinds("z\n", description=description), [RelationKind.CALLS])

    def test_an_agent_in_a_subfolder_is_reached_by_its_full_name(self):
        self.write(
            {
                PLUGIN: manifest(),
                "skills/brew/SKILL.md": skill(body="Run `demo:beans:grinder`.\n"),
                "agents/beans/grinder.md": agent("grinder"),
            }
        )

        relation = self.read().relations[0]

        self.assertEqual((relation.target.name, str(relation.kind)), ("beans:grinder", "calls"))

    def test_a_name_before_a_colon_and_a_word_is_another_name(self):
        for body in (
            "Run `/grinder:threat-model` first.\n",
            "Run /grinder:threat-model first.\n",
            "The grinder:threat agent.\n",
            "The bean-grinder:threat model.\n",
            "Run /demo:grinder:sub now.\n",
        ):
            with self.subTest(body=body):
                name = "bean-grinder" if "bean-" in body else "grinder"
                self.assertEqual(self.relations(body, name=name), [])

    def test_a_colon_that_ends_the_name_still_counts(self):
        for body in ("The bean-grinder: it grinds.\n", "Run /bean-grinder: it grinds.\n"):
            with self.subTest(body=body):
                self.assertEqual(self.kinds(body, name="bean-grinder"), [RelationKind.MENTIONS])

    def test_many_colons_stay_fast(self):
        body = "grinder:" * 20_000 + "\n"
        start = time.perf_counter()

        self.relations(body)

        self.assertLess(time.perf_counter() - start, 2)


class CallTextTests(RepoCase):
    def kinds(self, body: str) -> list[RelationKind]:
        self.write(
            {
                PLUGIN: manifest(),
                "skills/brew/SKILL.md": skill(body=body),
                "agents/grinder.md": agent(),
                "agents/burr-mill.md": agent("burr-mill"),
            }
        )
        relations = self.read().relations
        return [r.kind for r in relations if r.target.name == "grinder"]

    def assert_all(self, kind: RelationKind, bodies: tuple[str, ...]) -> None:
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.kinds(body), [kind])

    def test_a_negation_reaches_past_commas_and_parentheses(self):
        self.assert_all(
            RelationKind.MENTIONS,
            (
                "Do not call, run or spawn `grinder`.\n",
                "Never, under any circumstances, call `grinder`.\n",
                "Never run the tests, launch `grinder` or push.\n",
                "Don't spawn agents (or call `grinder`).\n",
                "Rather than call `grinder`, stop.\n",
                "When the cache is not there, never call `grinder`.\n",
            ),
        )

    def test_a_negated_condition_ends_at_the_comma(self):
        self.assert_all(
            RelationKind.CALLS,
            (
                "If it is not ready, run `grinder`.\n",
                "- Unless nothing changed, launch `grinder`.\n",
                "Instead of grinding by hand, launch `grinder`.\n",
                "Grind (if not done) and run `grinder`.\n",
                "Do not wait. Run `grinder`.\n",
            ),
        )

    def test_orders_that_are_not_for_this_skill_are_mentions(self):
        self.assert_all(
            RelationKind.MENTIONS,
            (
                "Stop using the `grinder` agent.\n",
                "Nobody should run `grinder`.\n",
                "The user runs `grinder` by hand.\n",
                "Ask the user to run `grinder`.\n",
                'Say "please run `grinder`" to the team.\n',
                "Never:\n\n- call `grinder`\n",
                "**Do not:**\n- call `grinder`\n",
            ),
        )

    def test_a_list_after_a_plain_or_conditional_lead_in_still_calls(self):
        self.assert_all(
            RelationKind.CALLS,
            (
                "Then:\n- call `grinder`\n",
                "When there is no cache:\n- call `grinder`\n",
                "Never:\n- shout\n\nAfter that, call `grinder`.\n",
            ),
        )

    def test_calls_in_quotes_lists_of_names_and_after_a_stray_mark(self):
        self.assert_all(
            RelationKind.CALLS,
            (
                "> Launch the\n> `grinder` agent.\n",
                "Launch `burr-mill` and `grinder`.\n",
                "Run `burr-mill`, `other` or the `grinder` agent.\n",
                'Press ` first and set 5" wide. Then call `grinder`.\n',
            ),
        )


class SubagentTypeTests(RepoCase):
    def relations(self, body: str, name: str = "grinder"):
        self.write(
            {
                PLUGIN: manifest(),
                "skills/brew/SKILL.md": skill(body=body),
                f"agents/{name}.md": agent(name),
            }
        )
        return self.read().relations

    def kinds(self, body: str, name: str = "grinder") -> list[RelationKind]:
        return [relation.kind for relation in self.relations(body, name)]

    def across_plugins(self, body: str) -> list[tuple[str, str]]:
        files = {
            MARKETPLACE: marketplace(
                {"name": "a", "source": "./a"}, {"name": "b", "source": "./b"}
            ),
            "a/skills/brew/SKILL.md": skill(body=body),
            "b/agents/grinder.md": agent(),
        }
        return [(r.target.plugin, str(r.kind)) for r in self.read(files).relations]

    def test_an_agent_given_as_a_subagent_type_is_a_call(self):
        for body in (
            '```\nAgent(subagent_type: "demo:grinder", prompt: "x")\n```\n',
            '```\n  subagent_type="grinder",\n```\n',
            '```json\n{"subagent_type": "grinder"}\n```\n',
            "```yaml\nsubagent_type: grinder\n```\n",
            "~~~\nsubagent_type = 'grinder'\n~~~\n",
            'Use it with `subagent_type="grinder"`.\n',
            '- `subagent_type`: "demo:grinder"\n',
            "Launch one (subagent_type: `grinder`, model: `opus`).\n",
            "| `subagent_type` | `demo:grinder` |\n",
            "Set **subagent_type**: grinder.\n",
        ):
            with self.subTest(body=body):
                self.assertEqual(self.kinds(body), [RelationKind.CALLS])

    def test_a_subagent_type_is_evidence_with_its_line_and_step(self):
        body = "`grinder`\n\n## 2. Grind\n\n```\nsubagent_type: grinder\n```\n"

        found = self.relations(body)[0]

        self.assertEqual(
            (found.kind, found.line, found.excerpt, found.step.number),
            (RelationKind.CALLS, 11, "subagent_type: grinder", "2"),
        )

    def test_a_subagent_type_wrapped_in_prose_points_at_the_line_of_the_name(self):
        found = self.relations("Set subagent_type:\n`grinder`.\n")[0]

        self.assertEqual((found.kind, found.line), (RelationKind.CALLS, 7))

    def test_a_negated_subagent_type_in_prose_is_no_call(self):
        for body in (
            "Never use `subagent_type: grinder`.\n",
            "Never set `subagent_type`: `grinder`.\n",
            "Do not:\n- pass `subagent_type: grinder`\n",
        ):
            with self.subTest(body=body):
                self.assertNotIn(RelationKind.CALLS, self.kinds(body))

    def test_another_type_or_key_gives_nothing(self):
        for body in (
            "subagent_type: general-purpose\n",
            "subagent_type: grinder-pro\n",
            "subagent_type: demo:grinder:fine\n",
            "subagent_type: other:grinder\n",
            "subagent_type: grinder.md\n",
            "subagent_type: the grinder\n",
            "by_subagent_type: grinder\n",
        ):
            with self.subTest(body=body):
                self.assertEqual(self.relations(f"```\n{body}```\n"), [])

    def test_a_subagent_type_in_another_letter_case_is_no_call(self):
        kinds = self.kinds("`grinder`\n\n```\nsubagent_type: Grinder\n```\n")

        self.assertEqual(kinds, [RelationKind.MENTIONS])

    def test_a_skill_is_never_the_target_of_a_subagent_type(self):
        self.write(
            {
                PLUGIN: manifest(),
                "skills/brew/SKILL.md": skill(body="`subagent_type: roast`\n"),
                "skills/roast/SKILL.md": skill("roast"),
            }
        )

        relations = self.read().relations

        self.assertNotIn(RelationKind.CALLS, [r.kind for r in relations])

    def test_another_plugin_is_typed_only_by_its_qualified_name(self):
        found = self.across_plugins("`b:grinder`\n\n```\nsubagent_type: grinder\n```\n")

        self.assertEqual(found, [("b", "mentions")])

    def test_the_qualified_type_of_another_plugin_is_a_call(self):
        found = self.across_plugins('```\nsubagent_type: "b:grinder"\n```\n')

        self.assertEqual(found, [("b", "calls")])


class ManyNamesTests(RepoCase):
    def test_items_that_all_name_each_other_are_read_in_time(self):
        names = [f"item-{number}" for number in range(200)]
        body = "".join(f"`{name}`\n" for name in names)
        files = {f"agents/{name}.md": agent(name, body=body) for name in names}
        start = time.monotonic()

        self.plugin(files)

        self.assertLess(time.monotonic() - start, 12)


class SkillFolderRelationTests(RepoCase):
    def pairs(self, files: dict[str, str]) -> list[tuple[str, str, str]]:
        model = self.read({"agents-atlas.yml": "skills: [{path: a}, {path: b}]", **files})
        return [(r.source.name, r.target.name, str(r.kind)) for r in model.relations]

    def test_skills_of_a_folder_name_each_other_by_bare_name(self):
        pairs = self.pairs(
            {
                "a/card-grid/SKILL.md": skill(
                    "card-grid", body="Use hero-banner, `tone` or /pad.\n"
                ),
                "a/hero-banner/SKILL.md": skill("hero-banner", "Called by the card-grid skill."),
                "a/tone/SKILL.md": skill("tone"),
                "a/pad/SKILL.md": skill("pad"),
                "a/cup/SKILL.md": skill("cup", body="Not None:pad.\n"),
                "b/other/SKILL.md": skill("other"),
            }
        )

        self.assertEqual(
            pairs,
            [
                ("card-grid", "hero-banner", "calls"),
                ("card-grid", "pad", "mentions"),
                ("card-grid", "tone", "mentions"),
            ],
        )

    def test_a_skill_of_another_folder_is_not_reached_by_name(self):
        pairs = self.pairs(
            {
                "a/card-grid/SKILL.md": skill(
                    "card-grid", body="See `hero-banner`, `None:hero-banner`.\n"
                ),
                "b/hero-banner/SKILL.md": skill("hero-banner"),
            }
        )

        self.assertEqual(pairs, [])

    def test_a_folder_skill_reaches_a_plugin_by_its_qualified_name(self):
        pairs = self.pairs(
            {
                PLUGIN: manifest(),
                "agents/grinder.md": agent(),
                "a/card-grid/SKILL.md": skill("card-grid", body="Call `demo:grinder`.\n"),
                "b/other/SKILL.md": skill("other", body="`grinder`\n"),
            }
        )

        self.assertEqual(pairs, [("card-grid", "grinder", "calls")])

    def test_a_folder_skill_gives_a_plugin_agent_as_subagent_type_only_qualified(self):
        pairs = self.pairs(
            {
                PLUGIN: manifest(),
                "agents/grinder.md": agent(),
                "a/card-grid/SKILL.md": skill("card-grid", body="subagent_type: demo:grinder\n"),
                "b/other/SKILL.md": skill("other", body="subagent_type: grinder\n"),
            }
        )

        self.assertEqual(pairs, [("card-grid", "grinder", "calls")])


class CommandRelationTests(RepoCase):
    def found(self, files, source="go"):
        relations = self.read({PLUGIN: manifest(), **files}).relations
        return {
            (r.target.kind.value, r.target.name): r.kind.value
            for r in relations
            if r.source.name == source
        }

    def test_a_command_calls_agents_by_verb_and_by_subagent_type(self):
        found = self.found(
            {
                "commands/go.md": "Run the `grinder` agent.\n\n```\nsubagent_type: taster\n```\n",
                "agents/grinder.md": agent(),
                "agents/taster.md": agent("taster"),
            }
        )

        self.assertEqual(found, {("agent", "grinder"): "calls", ("agent", "taster"): "calls"})

    def test_a_command_is_mentioned_by_its_slash_forms_and_its_code_name(self):
        files = {"commands/pour.md": "x", "commands/go.md": "x"}
        for body in ("Then /pour it.\n", "See `/demo:pour`.\n", "See `pour`.\n", "demo:pour\n"):
            with self.subTest(body=body):
                found = self.found({**files, "skills/brew/SKILL.md": skill(body=body)}, "brew")

                self.assertEqual(found, {("command", "pour"): "mentions"})

    def test_an_ordinary_word_in_prose_is_a_command_only_with_the_word_command(self):
        files = {"commands/pour.md": "x", "skills/brew/SKILL.md": skill(body="Then pour.\n")}
        self.assertEqual(self.found(files, "brew"), {})

        files["skills/brew/SKILL.md"] = skill(body="Use the pour command.\n")

        self.assertEqual(self.found(files, "brew"), {("command", "pour"): "mentions"})

    def test_a_verb_never_makes_a_command_the_target_of_a_call(self):
        found = self.found({"commands/go.md": "Run `/demo:pour`.\n", "commands/pour.md": "x"})

        self.assertEqual(found, {("command", "pour"): "mentions"})

    def test_a_command_that_declares_its_caller_is_called(self):
        found = self.found(
            {
                "commands/go.md": "See /pour.\n",
                "commands/pour.md": "---\ndescription: Called by every demo command.\n---\nx\n",
            }
        )

        self.assertEqual(found, {("command", "pour"): "calls"})

    def test_an_agent_for_the_command_is_called_by_it(self):
        found = self.found(
            {
                "commands/go.md": "Uses `grinder`.\n",
                "agents/grinder.md": agent(description="Grinds, for the /go command."),
            }
        )

        self.assertEqual(found, {("agent", "grinder"): "calls"})

    def callers(self, description):
        relations = self.read(
            {
                PLUGIN: manifest(),
                "commands/go.md": "Uses `grinder`.\n",
                "skills/go/SKILL.md": skill("go", body="Uses `grinder`.\n"),
                "agents/grinder.md": agent(description=description),
            }
        ).relations
        return {r.source.kind.value: r.kind.value for r in relations if r.target.name == "grinder"}

    def test_a_description_that_names_the_command_calls_it_and_not_the_skill(self):
        for form in ("the /go command", "/go", "/demo:go command", "the `go` command"):
            with self.subTest(form=form):
                found = self.callers(f"Called by {form}.")

                self.assertEqual(found, {"command": "calls", "skill": "mentions"})

    def test_a_description_that_names_the_skill_of_a_shared_name_calls_the_skill(self):
        for form in ("Called by the go skill.", "Grinds, for the go skill."):
            with self.subTest(form=form):
                self.assertEqual(self.callers(form), {"command": "mentions", "skill": "calls"})

    def test_an_agent_for_the_command_of_a_shared_name_is_not_called_by_the_skill(self):
        found = self.callers("Grinds, for the go command.")

        self.assertEqual(found, {"command": "calls", "skill": "mentions"})

    def test_with_a_skill_of_its_name_the_slash_says_the_command(self):
        files = {"commands/pour.md": "x", "skills/pour/SKILL.md": skill("pour")}
        cases = {
            "Then /pour.\n": "command",
            "See `/demo:pour`.\n": "command",
            "Use the pour command.\n": "command",
            "See the `pour` command.\n": "command",
            "See `pour`.\n": "skill",
            "The pour skill.\n": "skill",
            "See `demo:pour`.\n": "skill",
        }
        for body, kind in cases.items():
            with self.subTest(body=body):
                found = self.found({**files, "skills/brew/SKILL.md": skill(body=body)}, "brew")

                self.assertEqual(found, {(kind, "pour"): "mentions"})

    def test_a_slash_name_hands_nothing_to_an_agent_of_that_name(self):
        files = {"commands/pour.md": "x", "agents/pour.md": agent("pour")}
        for body in ("Run `/pour`.\n", "Run the `pour` command.\n"):
            with self.subTest(body=body):
                found = self.found({**files, "commands/go.md": body})

                self.assertEqual(found, {("command", "pour"): "mentions"})

    def test_a_command_calls_the_skill_it_shares_a_name_with_only_by_its_own_body(self):
        found = self.found(
            {
                "commands/pour.md": "Apply the `pour` skill.\n",
                "skills/pour/SKILL.md": skill("pour"),
            },
            "pour",
        )

        self.assertEqual(found, {("skill", "pour"): "mentions"})

    def test_work_that_another_command_hands_over_is_not_a_call(self):
        files = {"commands/pour.md": "x", "agents/grinder.md": agent()}
        other = self.found({**files, "commands/go.md": "The /pour command runs `grinder`.\n"})
        shell = self.found({**files, "commands/go.md": "The `git` command runs `grinder`.\n"})

        self.assertEqual(other[("agent", "grinder")], "mentions")
        self.assertEqual(shell[("agent", "grinder")], "calls")

    def test_a_bare_subagent_type_does_not_match_across_plugins_after_a_local_one(self):
        self.write(
            {
                MARKETPLACE: marketplace(
                    {"name": "a", "source": "./a"}, {"name": "b", "source": "./b"}
                ),
                "a/.claude-plugin/plugin.json": manifest("a"),
                "a/agents/bean-reader.md": agent("bean-reader"),
                "a/skills/own/SKILL.md": skill("own", body="subagent_type: bean-reader\n"),
                "b/.claude-plugin/plugin.json": manifest("b"),
                "b/skills/far/SKILL.md": skill(
                    "far", body="See a:bean-reader.\n\nsubagent_type: bean-reader\n"
                ),
            }
        )

        found = {r.source.name: r.kind for r in self.read().relations}

        self.assertEqual(found, {"own": RelationKind.CALLS, "far": RelationKind.MENTIONS})


class GroupAgentRelationTests(RepoCase):
    def test_agents_of_a_group_are_called_by_bare_name(self):
        model = self.read(
            {
                ".claude/skills/brew/SKILL.md": skill(
                    "brew", body="Spawn the `grinder` agent.\n\n`subagent_type: taster`\n"
                ),
                ".claude/agents/grinder.md": agent("grinder"),
                ".claude/agents/taster.md": agent(
                    "taster", "Tastes, for the brew skill.", "Hand off to the grinder agent.\n"
                ),
                "agents/cashier.md": agent("cashier", body="Call the grinder agent.\n"),
            }
        )

        self.assertEqual(
            [(r.source.name, r.target.name, str(r.kind)) for r in model.relations],
            [
                ("brew", "grinder", "calls"),
                ("brew", "taster", "calls"),
                ("taster", "grinder", "calls"),
            ],
        )
