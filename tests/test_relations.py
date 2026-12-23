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
