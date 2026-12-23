"""Bad values and large inputs neither crash a run, leak local paths nor make it slow."""

import json
import time
from unittest.mock import patch

from agents_atlas import _markdown
from agents_atlas._files import FileError, Tree
from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill

SIZE = 200_000
SECONDS = 3.0


def written(model) -> str:
    """Return the JSON as UTF-8 text, which refuses a lone surrogate."""
    text = json.dumps(model.to_dict(), ensure_ascii=False, allow_nan=False)
    text.encode("utf-8")
    return text


class ReportTests(RepoCase):
    def test_many_problems_are_reported_once_each_in_order_and_at_once(self):
        tree = Tree(self.root, [])

        start = time.monotonic()
        for number in range(30_000):
            tree.report(f"f{number}", "bad")
        tree.report("f0", "bad")

        self.assertLess(time.monotonic() - start, SECONDS)
        self.assertEqual(len(tree.problems), 30_000)
        self.assertEqual([p.path for p in tree.problems[:2]], ["f0", "f1"])


class BadValueTests(RepoCase):
    def test_surrogates_in_json_are_replaced(self):
        model = self.read({PLUGIN: '{"name": "d", "description": "a\\ud800"}'})

        self.assertEqual(model.plugins[0].description, "a\ufffd")
        written(model)

    def test_a_source_with_a_surrogate_is_a_problem(self):
        entry = '{"name": "m", "plugins": [{"name": "a", "source": "./\\ud800"}]}'

        model = self.read({MARKETPLACE: entry})

        self.assertIn("not a folder", model.problems[0].reason)
        written(model)

    def test_file_names_that_are_not_utf8_are_replaced(self):
        with patch.object(Tree, "files_below", return_value=["a\udcff.txt"]):
            model = self.read({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})

        self.assertEqual(model.plugins[0].skills[0].files, ("a\ufffd.txt",))
        written(model)

    def test_a_tree_path_the_system_refuses_is_not_a_crash(self):
        tree = Tree(self.root, [])

        with patch.object(Tree, "_stat", side_effect=ValueError("bad")):
            found = tree.folder("x")

        self.assertFalse(found)

    def test_tags_that_do_not_fit_their_value_are_problems(self):
        for value in ("!!bool maybe", "!!timestamp abc", '!!float ""'):
            with self.subTest(value=value):
                text = f"---\nname: a\ndescription: d\nx: {value}\n---\n"

                model = self.read({PLUGIN: manifest(), "agents/a.md": text})

                self.assertIn("does not fit its tag", model.problems[0].reason)

    def test_a_system_error_never_puts_a_local_path_in_the_model(self):
        model = self.read({MARKETPLACE: marketplace({"name": "a", "source": "a" * 5000})})

        self.assertTrue(model.problems)
        self.assertNotIn(str(self.tmp), written(model))

    def test_deeply_nested_json_is_a_problem(self):
        model = self.read({PLUGIN: "[" * 100_000})

        self.assertIn("invalid JSON", model.problems[0].reason)


class LargeInputTests(RepoCase):
    def quickly(self, function, *args):
        start = time.perf_counter()
        result = function(*args)
        self.assertLess(time.perf_counter() - start, SECONDS)
        return result

    def test_a_heading_of_many_marks(self):
        lines = _markdown.lines("# " + "# " * (SIZE // 2) + "x")

        self.quickly(_markdown.steps, lines)

    def test_many_unclosed_quotes(self):
        self.quickly(_markdown.phrases, "“" * SIZE)

    def test_many_unclosed_links(self):
        self.quickly(_markdown.plain, "[" * SIZE)
        self.quickly(_markdown.plain, "[a](" * (SIZE // 4))

    def test_many_periods(self):
        self.quickly(_markdown.summary, "a. b" * (SIZE // 4))

    def test_many_negations_after_a_long_run_of_spaces(self):
        body = "x." + " " * 40_000 + "z " + "not " * 10_000 + "run gr-x\n"
        files = {
            PLUGIN: manifest(),
            "skills/brew/SKILL.md": skill(body=body),
            "agents/gr-x.md": agent("gr-x"),
        }

        self.quickly(self.read, files)

    def test_bodies_full_of_names_verbs_and_steps(self):
        bodies = {
            "negated": "no run gr-x " * (SIZE // 12),
            "verbs": "run gr-x " * (SIZE // 9),
            "mention lines": "## 1. a\n\n" + "`gr-x`\n\n" * (SIZE // 8),
            "hands": "hand " * (SIZE // 5) + "gr-x",
        }
        for label, body in bodies.items():
            with self.subTest(label=label):
                self.write(
                    {
                        PLUGIN: manifest(),
                        "skills/brew/SKILL.md": skill(body=body),
                        "agents/gr-x.md": agent("gr-x"),
                    }
                )

                self.quickly(self.read)

    def test_descriptions_full_of_declaration_words(self):
        for words in ("called by a ", "any ", "not for the x skill, "):
            with self.subTest(words=words):
                description = "gr-x " + words * (SIZE // len(words))
                self.write(
                    {
                        PLUGIN: manifest(),
                        "skills/brew/SKILL.md": skill(body="`gr-x`\n"),
                        "agents/gr-x.md": agent("gr-x", description),
                    }
                )

                self.quickly(self.read)

    def test_a_tools_list_of_commas(self):
        self.write({PLUGIN: manifest(), "agents/a.md": agent(extra=f"tools: {'x,' * SIZE}\n")})

        self.quickly(self.read)


class RefusedNameTests(RepoCase):
    def test_a_file_name_the_system_refuses_is_a_file_error(self):
        tree = Tree(self.root, [])

        refused = patch.object(Tree, "_stat", side_effect=ValueError("bad"))

        with refused, self.assertRaisesRegex(FileError, "not a usable file name"):
            tree.text("x")
