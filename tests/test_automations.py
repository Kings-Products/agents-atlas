import unittest

from agents_atlas import ConfigError, ItemKind, ItemRef, Model
from agents_atlas._automations import (
    MAX_AUTOMATIONS,
    MAX_CARDS,
    MAX_KEPT,
    MAX_NAME,
    MAX_REPORTS,
    MAX_STEPS,
    MAX_TEXT,
)
from agents_atlas._yaml import repeated_keys
from helpers import PLUGIN, RepoCase, agent, manifest, marketplace, skill

CONFIG = {"agents-atlas.yml": "automations: {path: flows}\n"}
SWEEP = """
name: Sweep
description: Reads and records
trigger: [every morning, on demand]
cards:
  sweep:
    name: Sweep
    note: one browser
    passes: {apply: roles to apply for}
    steps:
      - Index
      - name: Read
        uses: read
        waits: you log in
  apply:
    needs: sweep
    optional:
      reason: only if wanted
      setting: queue
      default: off
      guide: Profile#queue
    when: there are roles
    automation: sweep
    waits: true
"""


class AutomationsCase(RepoCase):
    def flows(self, files: dict[str, str], extra: dict[str, str] | None = None) -> Model:
        repository = {
            **CONFIG,
            PLUGIN: manifest("cafe"),
            "skills/read/SKILL.md": skill("read", "Reads."),
            **(extra or {}),
            **{f"flows/{name}": text for name, text in files.items()},
        }
        return self.read(repository)

    def only(self, text: str):
        return self.flows({"a.yml": text}).automations[0]

    def reasons(self, text: str) -> list[str]:
        return [problem.reason for problem in self.flows({"a.yml": text}).problems]

    def assert_reported(self, text: str, fragment: str) -> None:
        reasons = self.reasons(text)
        self.assertTrue(any(fragment in reason for reason in reasons), reasons)


class ReadTests(AutomationsCase):
    def test_every_key_of_the_format_is_read(self):
        model = self.flows({"sweep.yml": SWEEP})

        found = model.automations[0]
        sweep, apply = found.cards

        self.assertEqual(model.problems, [])
        self.assertEqual(
            (found.id, found.name, found.source), ("sweep", "Sweep", "flows/sweep.yml")
        )
        self.assertEqual(found.trigger, ("every morning", "on demand"))
        self.assertEqual(sweep.passes[0].card, "apply")
        self.assertEqual(sweep.passes[0].values, ("roles to apply for",))
        self.assertEqual(sweep.steps[1].item, ItemRef("cafe", ItemKind.SKILL, "read"))
        self.assertEqual(sweep.steps[1].waits, "you log in")
        self.assertEqual((apply.name, apply.needs, apply.waits), ("apply", ("sweep",), ""))
        self.assertEqual(apply.optional.default, "off")
        self.assertEqual(apply.optional.guide, "Profile#queue")

    def test_words_that_yaml_1_1_reads_as_booleans_stay_as_written(self):
        found = self.only("name: A\ncards: {a: {optional: {default: on}, when: yes}}\n")

        self.assertEqual((found.cards[0].optional.default, found.cards[0].when), ("on", "yes"))

    def test_a_boolean_is_spelt_as_yaml_does(self):
        found = self.only("name: A\ncards: {a: {optional: {default: true}}}\n")

        self.assertEqual(found.cards[0].optional.default, "true")

    def test_files_are_read_in_the_order_of_their_names(self):
        text = "name: A\ncards: {a: {}}\n"

        model = self.flows({"b.yaml": text, "a.yml": text, "notes.md": "no"})

        self.assertEqual([found.id for found in model.automations], ["a", "b"])

    def test_passes_as_a_text_goes_to_every_card_that_needs_it(self):
        found = self.only(
            "name: A\ncards: {a: {passes: x}, b: {needs: a}, c: {needs: a}, d: {needs: b}}\n"
        )

        self.assertEqual([h.card for h in found.cards[0].passes], ["b", "c"])

    def test_uses_takes_an_agent_by_the_name_the_session_types(self):
        files = {"agents/grind.md": agent("grind")}

        model = self.flows(
            {"a.yml": "name: A\ncards: {a: {steps: [{name: s, uses: 'cafe:grind'}]}}\n"}, files
        )

        self.assertEqual(model.automations[0].cards[0].steps[0].item.name, "grind")

    def test_uses_takes_a_script_of_the_config(self):
        files = {
            "agents-atlas.yml": (
                "automations: {path: flows}\ncommands: [{prefix: kit, repository: acme/scripts}]\n"
            ),
            "skills/read/SKILL.md": skill("read", "Reads.", "Run `kit seal`.\n"),
        }

        model = self.flows(
            {"a.yml": "name: A\ncards: {a: {steps: [{name: s, uses: kit seal}]}}\n"}, files
        )

        step = model.automations[0].cards[0].steps[0]
        self.assertEqual(step.url, "https://github.com/acme/scripts")

    def test_the_json_leaves_automations_out_without_any(self):
        model = self.read({PLUGIN: manifest()})

        self.assertNotIn("automations", model.to_dict())

    def test_the_json_holds_the_automations(self):
        data = self.flows({"sweep.yml": SWEEP}).to_dict()

        step = data["automations"][0]["cards"][0]["steps"][1]

        self.assertEqual(step["item"], {"plugin": "cafe", "kind": "skill", "name": "read"})


class ProblemTests(AutomationsCase):
    def test_a_file_that_is_not_a_mapping_is_not_listed(self):
        model = self.flows({"a.yml": "- one\n"})

        self.assertEqual(model.automations, [])
        self.assertEqual(model.problems[0].path, "flows/a.yml")
        self.assertIn("not a YAML mapping", model.problems[0].reason)

    def test_invalid_yaml_is_reported(self):
        self.assert_reported("name: [\n", "invalid YAML")

    def test_a_file_without_cards_is_not_listed(self):
        self.assert_reported("name: A\n", "no cards")
        self.assert_reported("name: A\ncards: []\n", "no cards")

    def test_a_missing_name_takes_the_file_name(self):
        model = self.flows({"a.yml": "cards: {a: {}}\n"})

        self.assertEqual(model.automations[0].name, "a")
        self.assertIn("no `name`", model.problems[0].reason)

    def test_unknown_keys_are_reported_at_every_level(self):
        text = "name: A\nx: 1\ncards: {a: {y: 1, optional: {z: 1}, steps: [{name: s, w: 1}]}}\n"

        found = " | ".join(self.reasons(text))

        for key in ("x", "y", "z", "w"):
            self.assertIn(f"unknown keys: {key}", found)

    def test_needs_of_a_card_that_is_not_there_is_dropped(self):
        self.assert_reported("name: A\ncards: {a: {needs: b}}\n", "needs 'b', which is not a card")

    def test_passes_to_a_card_that_is_not_there_is_reported(self):
        self.assert_reported("name: A\ncards: {a: {passes: {b: x}}}\n", "passes to 'b'")

    def test_passes_to_a_card_that_does_not_need_it_is_reported(self):
        self.assert_reported("name: A\ncards: {a: {passes: {b: x}}, b: {}}\n", "does not need it")

    def test_a_cycle_is_reported_and_cut(self):
        model = self.flows({"a.yml": "name: A\ncards: {a: {needs: b}, b: {needs: a}}\n"})

        cards = model.automations[0].cards

        self.assertEqual(sum(len(card.needs) for card in cards), 1)
        self.assertIn("cycle (a -> b -> a)", model.problems[0].reason)

    def test_a_card_that_needs_itself_is_a_cycle(self):
        self.assert_reported("name: A\ncards: {a: {needs: a}}\n", "cycle (a -> a)")

    def test_a_card_written_twice_is_reported(self):
        self.assert_reported("name: A\ncards:\n  a: {}\n  a: {}\n", "duplicate key or id 'a'")

    def test_two_files_of_one_stem_are_a_duplicate_id(self):
        text = "name: A\ncards: {a: {}}\n"

        model = self.flows({"a.yaml": text, "a.yml": text})

        self.assertEqual(len(model.automations), 1)
        self.assertIn("duplicate id 'a'", model.problems[0].reason)

    def test_uses_that_matches_nothing_is_reported(self):
        self.assert_reported(
            "name: A\ncards: {a: {steps: [{name: s, uses: nope}]}}\n",
            "no skill, agent, command or script",
        )

    def test_uses_that_matches_two_items_is_reported(self):
        model = self.flows(
            {"a.yml": "name: A\ncards: {a: {steps: [{name: s, uses: read}]}}\n"},
            {"agents/read.md": agent("read")},
        )

        self.assertIsNone(model.automations[0].cards[0].steps[0].item)
        self.assertIn("names 2 items", model.problems[0].reason)

    def test_an_unknown_automation_is_reported(self):
        self.assert_reported(
            "name: A\ncards: {a: {automation: b}}\n", "no automation is called 'b'"
        )

    def test_values_of_the_wrong_type_never_stop_the_run(self):
        text = (
            "name: {x: 1}\ndescription: [a]\ntrigger: {a: 1}\n"
            "cards: {a: 3, b: {name: [], needs: [{}], steps: x}, c: {steps: [3, {}, [], null]}}\n"
        )

        model = self.flows({"a.yml": text})

        self.assertEqual([card.id for card in model.automations[0].cards], ["b", "c"])
        self.assertGreater(len(model.problems), 5)


class HostileTests(AutomationsCase):
    def test_an_alias_bomb_is_read_within_the_limits(self):
        bomb = "a: &a [x,x,x,x,x,x,x,x,x]\n"
        for now, before in zip("bcdefghi", "abcdefgh", strict=True):
            bomb += f"{now}: &{now} [{','.join([f'*{before}'] * 9)}]\n"
        bomb += "name: A\ntrigger: *i\ncards: {a: {steps: *i, note: *i}}\n"

        model = self.flows({"a.yml": bomb})

        self.assertEqual(model.automations[0].trigger, ())

    def test_a_card_that_contains_itself_is_read(self):
        model = self.flows({"a.yml": "name: A\ncards: &c\n  a: {steps: *c}\n"})

        self.assertEqual(model.automations[0].cards[0].steps, ())

    def test_deep_nesting_is_refused(self):
        self.assert_reported("name: " + "[" * 300 + "]" * 300, "nested too deeply")

    def test_cards_and_steps_past_their_limits_are_cut_and_reported(self):
        steps = ", ".join(["s"] * (MAX_STEPS + 1))
        cards = "".join(f"  c{n}: {{}}\n" for n in range(MAX_CARDS))
        text = f"name: A\ncards:\n  a: {{steps: [{steps}]}}\n{cards}"

        model = self.flows({"a.yml": text})

        found = model.automations[0]
        self.assertEqual(len(found.cards), MAX_CARDS)
        self.assertEqual(len(found.cards[0].steps), MAX_STEPS)
        self.assertEqual(len(model.problems), 2)

    def test_a_long_text_is_cut_and_reported(self):
        model = self.flows(
            {"a.yml": f"description: {'x' * (MAX_TEXT + 1)}\nname: A\ncards: {{a: {{}}}}\n"}
        )

        self.assertEqual(len(model.automations[0].description), MAX_TEXT + 1)
        self.assertIn("is cut", model.problems[0].reason)

    def test_a_large_file_is_not_read(self):
        self.assert_reported("#" * 200_001, "larger than")

    def test_files_past_the_limit_are_reported(self):
        files = {f"{n:03}.yml": "name: A\ncards: {a: {}}\n" for n in range(MAX_AUTOMATIONS + 1)}

        model = self.flows(files)

        self.assertEqual(len(model.automations), MAX_AUTOMATIONS)
        self.assertEqual(len(model.problems), 1)

    def test_a_linked_file_is_not_followed(self):
        self.write({"outside.yml": "name: A\ncards: {a: {}}\n"}, self.tmp)
        (self.root / "flows").mkdir()
        (self.root / "flows/a.yml").symlink_to(self.tmp / "outside.yml")

        model = self.flows({})

        self.assertEqual(model.automations, [])
        self.assertIn("symbolic link", model.problems[0].reason)


class ScalarTests(AutomationsCase):
    def test_a_scalar_is_shown_as_the_file_writes_it(self):
        text = (
            "name: 1.10\ncards: {a: {when: 1e3, note: 0x10, steps: [007, 0755, 1_000],"
            " optional: {setting: .inf, default: null}}}\n"
        )

        found = self.only(text)

        card = found.cards[0]
        self.assertEqual((found.name, card.when, card.note), ("1.10", "1e3", "0x10"))
        self.assertEqual([step.name for step in card.steps], ["007", "0755", "1_000"])
        self.assertEqual((card.optional.setting, card.optional.default), (".inf", "null"))

    def test_null_says_nothing_anywhere_else(self):
        text = (
            "name: A\ndescription: null\ngroup: ~\ntrigger: [null]\ncards: {a: {name: null,"
            " description: ~, note: null, when: Null, needs: [null], automation: NULL,"
            " optional: {reason: null, setting: ~, guide: null}, steps: [{name: s, uses: null,"
            " note: ~}, null, ~]}}\n"
        )

        model = self.flows({"a.yml": text})

        found = model.automations[0]
        card, step = found.cards[0], found.cards[0].steps[0]
        self.assertEqual((found.description, found.group, found.trigger), (None, None, ()))
        self.assertEqual(
            (card.name, card.description, card.note, card.when), ("a", None, None, None)
        )
        self.assertEqual((card.optional.reason, card.optional.guide, step.uses), (None, None, None))
        self.assertEqual([p.reason.split(": ")[1] for p in model.problems], ["empty; left out"] * 2)

    def test_a_tag_that_asks_for_a_number_or_boolean_keeps_the_text(self):
        long = "0x" + "f" * 9000
        text = f"name: !!int {long}\ncards: {{!!int 007: {{when: !!bool no, note: !!float 1e999}}}}"

        found = self.only(text)

        self.assertEqual((len(found.name), found.cards[0].id), (MAX_NAME + 1, "007"))
        self.assertEqual((found.cards[0].when, found.cards[0].note), ("no", "1e999"))

    def test_true_marks_without_words_and_false_or_null_says_nothing(self):
        found = self.only(
            "name: A\ncards:\n  a: {optional: true, waits: true}\n"
            "  b: {optional: false, waits: false, needs: ~, steps: null, passes: }\n  c: null\n"
        )

        a, b, c = found.cards
        self.assertEqual((a.optional.reason, a.waits), (None, ""))
        self.assertEqual((b.optional, b.waits, b.needs, b.steps), (None, None, (), ()))
        self.assertEqual(c.name, "c")


class CompositionTests(AutomationsCase):
    def test_group_and_the_automation_of_a_step_are_read(self):
        model = self.flows(
            {
                "a.yml": "name: A\ngroup: Often\ncards: {x: {steps: [{name: s, automation: b}]}}",
                "b.yml": "name: B\ncards: {x: {automation: a}}\n",
            }
        )

        a, b = model.automations
        self.assertEqual(model.problems, [])
        self.assertEqual((a.group, b.group), ("Often", None))
        self.assertEqual(a.cards[0].steps[0].automation, "b")
        self.assertEqual(model.to_dict()["automations"][0]["group"], "Often")

    def test_an_unknown_automation_of_a_step_is_reported_once(self):
        text = "name: A\ncards: {x: {steps: [{name: s, automation: z}, {name: t, automation: z}]}}"

        reasons = self.reasons(text)

        self.assertEqual(reasons, ["card 'x', step 's': no automation is called 'z'"])

    def test_accents_composed_either_way_name_the_same_file(self):
        composed, decomposed = "caf\u00e9", "cafe\u0301"
        for name, said in ((composed, decomposed), (decomposed, composed)):
            with self.subTest(name=name):
                model = self.flows(
                    {f"{name}.yml": f"name: A\ncards: {{x: {{automation: {said}}}}}\n"}
                )

                self.assertEqual(model.problems, [])
                self.assertEqual(model.automations[0].cards[0].automation, composed)
                # Linux keeps the two spellings as two files, so the next one needs an empty folder.
                (self.root / "flows" / f"{name}.yml").unlink()

    def test_uses_takes_a_script_file_of_the_plugin(self):
        files = {"skills/read/scripts/seal.py": "", "lib/shared.py": ""}
        text = (
            "name: A\ncards: {a: {steps: [{name: s, uses: seal.py}, {name: t, uses: shared.py}]}}"
        )

        model = self.flows({"a.yml": text}, files)

        steps = model.automations[0].cards[0].steps
        self.assertEqual(model.problems, [])
        self.assertEqual(
            [(step.file_plugin, step.file) for step in steps],
            [("cafe", "skills/read/scripts/seal.py"), ("cafe", "lib/shared.py")],
        )

    def test_a_script_name_of_two_files_needs_more_of_its_path(self):
        files = {"skills/read/scripts/seal.py": "", "lib/seal.py": ""}
        text = (
            "name: A\ncards: {a: {steps: [{name: s, uses: seal.py}, {name: t, uses: lib/seal.py}]}}"
        )

        model = self.flows({"a.yml": text}, files)

        steps = model.automations[0].cards[0].steps
        self.assertEqual([step.file for step in steps], [None, "lib/seal.py"])
        self.assertIn("names 2 items", model.problems[0].reason)

    def test_a_file_that_several_plugins_hold_is_one_file(self):
        shared = {"name": "one", "source": "./", "strict": False, "skills": ["./skills/read"]}
        other = {**shared, "name": "two", "skills": ["./skills/write"]}
        files = {
            **CONFIG,
            ".claude-plugin/marketplace.json": marketplace(shared, other),
            "skills/read/SKILL.md": skill("read", "Reads."),
            "skills/write/SKILL.md": skill("write", "Writes."),
            "lib/seal.py": "",
            "flows/a.yml": "name: A\ncards: {a: {steps: [{name: s, uses: seal.py}]}}\n",
        }

        model = self.read(files)

        self.assertEqual(model.problems, [])
        self.assertEqual(model.automations[0].cards[0].steps[0].file, "lib/seal.py")

    def test_looking_for_scripts_reports_nothing_of_other_folders(self):
        (self.root / "data").mkdir(parents=True)
        (self.root / "data/link").symlink_to(self.tmp)

        reasons = self.reasons("name: A\ncards: {a: {steps: [{name: s, uses: x.py}]}}\n")

        self.assertEqual(len(reasons), 1)
        self.assertIn("uses 'x.py'", reasons[0])


class GroupOrderTests(AutomationsCase):
    def with_groups(self, groups: str, files: dict[str, str] | None = None) -> Model:
        config = {"agents-atlas.yml": f"automations: {{path: flows, groups: {groups}}}\n"}
        return self.flows(files or {"a.yml": "name: A\ngroup: Later\ncards: {a: {}}\n"}, config)

    def test_a_listed_group_that_no_file_uses_is_reported_on_the_config(self):
        model = self.with_groups("[Later, Never]")

        self.assertEqual(model.automation_groups, ("Later", "Never"))
        self.assertEqual(
            [(p.path, p.reason) for p in model.problems],
            [("agents-atlas.yml", "automations.groups: no automation is in the group 'Never'")],
        )
        self.assertNotIn("automation_groups", model.to_dict())

    def test_groups_of_the_wrong_type_are_refused(self):
        for groups in ("Later", "[1]", "[[a]]", "{a: b}", "['']"):
            with self.subTest(groups=groups), self.assertRaises(ConfigError) as caught:
                self.with_groups(groups)
            self.assertIn("automations.groups", str(caught.exception))

    def test_an_unknown_automation_warning_names_the_file_that_holds_it(self):
        files = {
            "a.yml": "name: A\ncards: {a: {}}\n",
            "b.yml": "name: B\ncards: {a: {automation: z}}\n",
        }

        model = self.flows(files)

        self.assertEqual([p.path for p in model.problems], ["flows/b.yml"])


class SizeTests(AutomationsCase):
    def test_aliases_cannot_multiply_the_text_that_is_kept(self):
        long = "w" * MAX_TEXT
        steps = ", ".join(["*s"] * MAX_STEPS)
        text = f"name: A\ndefs: [&s {{name: {long}, note: {long}}}, &l [{steps}]]\ncards:\n"
        text += "".join(f"  c{n}: {{steps: *l}}\n" for n in range(MAX_CARDS))

        model = self.flows({"a.yml": text})

        kept = sum(
            len(step.name) + len(step.note or "")
            for card in model.automations[0].cards
            for step in card.steps
        )
        self.assertLessEqual(kept, MAX_KEPT)
        cut = [p for p in model.problems if "the rest is left out" in p.reason]
        self.assertEqual(len(cut), 1)
        self.assertLessEqual(len(model.problems), MAX_REPORTS + 1)

    def test_a_value_passed_to_many_cards_counts_for_each(self):
        values = ", ".join(["w" * MAX_TEXT] * 10)
        text = f"name: A\ncards:\n  a: {{passes: [{values}]}}\n"
        text += "".join(f"  c{n}: {{needs: a}}\n" for n in range(MAX_CARDS - 1))

        model = self.flows({"a.yml": text})

        self.assertEqual(model.automations[0].cards[0].passes, ())
        self.assertIn("the rest is left out", model.problems[0].reason)

    def test_a_name_is_cut_shorter_than_a_text(self):
        model = self.flows({"a.yml": f"name: {'x' * 500}\ncards: {{a: {{}}}}\n"})

        self.assertEqual(len(model.automations[0].name), MAX_NAME + 1)

    def test_the_problems_of_one_file_are_capped(self):
        cards = "".join(f"  c{n}: {{x: 1, needs: z}}\n" for n in range(MAX_CARDS))

        model = self.flows({"a.yml": f"name: A\ncards:\n{cards}"})

        self.assertEqual(len(model.problems), MAX_REPORTS + 1)
        self.assertEqual(model.problems[-1].reason, "further problems of this file are not listed")


class FolderTests(RepoCase):
    def refused(self, path: str) -> str:
        self.write({PLUGIN: manifest(), "agents-atlas.yml": f"automations: {{path: {path}}}\n"})
        with self.assertRaises(ConfigError) as caught:
            self.read()
        return str(caught.exception)

    def test_a_folder_outside_the_repository_is_refused(self):
        self.assertIn("outside the repository", self.refused("../flows"))

    def test_a_linked_folder_is_refused(self):
        (self.root / "flows").symlink_to(self.tmp)

        self.assertIn("symbolic link", self.refused("flows"))

    def test_a_missing_folder_is_refused(self):
        self.assertIn("not a folder", self.refused("flows"))

    def test_a_config_of_the_user_reads_a_folder_outside(self):
        files = {"agents-atlas.yml": "automations: {path: flows}\n"}
        self.write({**files, "flows/a.yml": "cards: {a: {}}\n"}, self.tmp / "own")

        model = self.read({PLUGIN: manifest()}, config=self.tmp / "own/agents-atlas.yml")

        self.assertEqual(model.automations[0].source, "a.yml")
        self.assertEqual([problem.path for problem in model.problems], ["a.yml"])


class RepeatedKeyTests(unittest.TestCase):
    def test_a_key_of_any_mapping_written_twice_is_named(self):
        self.assertEqual(repeated_keys("a: [{b: 1, b: 2}]\nc: &c {d: *c}\n"), ["b"])


if __name__ == "__main__":
    unittest.main()
