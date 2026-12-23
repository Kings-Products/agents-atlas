import unittest

from agents_atlas.model import Eval, Grader
from agents_atlas.render._evals import eval_rows
from agents_atlas.render._text import Texts
from render.support import FULL_FILES, SiteCase


class EvalRowTests(SiteCase):
    def rules(self, *graders: Grader) -> list[str]:
        ctx = self.context(FULL_FILES)
        texts = Texts(ctx, ctx.links("index.html"), ctx.model.plugins[0])
        case = Eval(
            name="case",
            description=None,
            tags=("safety",),
            prompt=" <b>ask</b> ",
            graders=graders,
            path="cafe/evals/case/prompt.md",
            owner=None,
            updated=None,
        )
        (row,) = eval_rows(texts, [case])
        self.assertEqual((row.tests, row.kind), ("case", "Safety"))
        return [str(rule) for rule in row.rules]

    def test_a_judged_criterion_keeps_its_verdicts_and_lists(self):
        text = "PASS only if:\n1. it asks\n2. it waits\n\nFAIL if it sends <script>.\n"

        (rule,) = self.rules(Grader("judge", "llm", {}, text))

        self.assertIn('<p class="pass"><strong>PASS</strong> only if:</p>', rule)
        self.assertIn("<ol><li>it asks</li><li>it waits</li></ol>", rule)
        self.assertIn("&lt;script&gt;", rule)

    def test_checked_graders_are_said_in_words(self):
        rules = self.rules(
            Grader(
                "a",
                "tool_used",
                {"tool": "Skill", "min": 1, "input_match": '(?:[\\w-]+:)?(?:a|b)"'},
                "",
            ),
            Grader("b", "tool_used", {"tool": "Bash", "max": 0}, ""),
            Grader("c", "regex", {"pattern": "<x>", "match": "not_contains"}, ""),
        )

        self.assertEqual(
            rules[1:],
            [
                "<p>Claude does not call <code>Bash</code></p>",
                "<p>The final message does not match a pattern</p><p><code>&lt;x&gt;</code></p>",
            ],
        )
        self.assertEqual(rules[0], "<p>Claude calls the <code>a</code> or <code>b</code> skill</p>")

    def test_a_pattern_looked_for_elsewhere_than_the_answer_is_not_said_of_the_answer(self):
        (rule,) = self.rules(Grader("a", "regex", {"pattern": "x", "target": "files"}, ""))

        self.assertNotIn("final message", rule)
        self.assertIn("target: files", rule)

    def test_an_unknown_check_shows_its_settings_and_never_fails(self):
        (rule,) = self.rules(Grader("odd", "file_exists", {"path": ["<a>", {"b": None}]}, ""))

        self.assertIn("file_exists", rule)
        self.assertIn("&lt;a&gt;", rule)


if __name__ == "__main__":
    unittest.main()
