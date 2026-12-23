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
        for body in ("Call `grinder`.\n", "Hand the beans to the `grinder` agent.\n"):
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
