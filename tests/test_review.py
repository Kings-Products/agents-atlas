import time

from agents_atlas import RelationKind
from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill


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


class EntryTests(RepoCase):
    def test_the_entry_description_wins_and_the_manifest_version_stays(self):
        entry = {"name": "p", "source": "./p", "description": "Entry.", "version": "9"}
        self.write(
            {
                MARKETPLACE: marketplace(entry),
                f"p/{PLUGIN}": manifest("p", description="Manifest."),
            }
        )

        plugin = self.read().plugins[0]

        self.assertEqual((plugin.description, plugin.version), ("Entry.", "1.0.0"))

    def test_a_component_path_without_dot_slash_is_read_and_reported(self):
        model = self.read(
            {
                PLUGIN: manifest(skills=["more", "."], agents="x.md", commands="./c.md"),
                "more/brew/SKILL.md": skill(),
                "x.md": agent(),
                "c.md": "Do it.\n",
            }
        )

        reasons = [reason for _, reason in self.problems(model)]

        self.assertEqual([item.name for item in model.plugins[0].skills], ["brew"])
        self.assertCountEqual(
            [reason for reason in reasons if "must start" in reason],
            [
                "plugin demo: skills path 'more' must start with ./",
                "plugin demo: agents path 'x.md' must start with ./",
            ],
        )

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


class ManyNamesTests(RepoCase):
    def test_items_that_all_name_each_other_are_read_in_time(self):
        names = [f"item-{number}" for number in range(200)]
        body = "".join(f"`{name}`\n" for name in names)
        files = {f"agents/{name}.md": agent(name, body=body) for name in names}
        start = time.monotonic()

        self.plugin(files)

        self.assertLess(time.monotonic() - start, 12)
