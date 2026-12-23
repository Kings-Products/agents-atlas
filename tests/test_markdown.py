import re
import unittest

from agents_atlas import _markdown

BODY = """\
# Title

## 1. Load `it`

Text.

```
## 9. Not a step
```

## 2b. Send

## Input

- **one** — first,
  continued
- two
"""


class MarkdownTests(unittest.TestCase):
    def test_steps_are_the_numbered_headings_outside_code(self):
        steps = _markdown.steps(_markdown.lines(BODY))

        self.assertEqual([(s.number, s.title) for s in steps], [("1", "Load it"), ("2b", "Send")])

    def test_step_at_returns_the_section_that_holds_the_line(self):
        lines = _markdown.lines(BODY)

        found = [_markdown.step_at(lines, number) for number in (1, 8, 17)]

        self.assertEqual([step and step.number for step in found], [None, "1", None])

    def test_items_are_the_bullets_without_markup(self):
        section = _markdown.section(_markdown.lines(BODY), re.compile("Input"))

        self.assertEqual(_markdown.items(section), ["one — first, continued", "two"])

    def test_items_of_a_table_join_the_cells_of_each_row(self):
        lines = _markdown.lines("## Input\n\n| Name | Holds |\n|---|---|\n| `URL` | link |\n")

        items = _markdown.items(_markdown.section(lines, re.compile("Input")))

        self.assertEqual(items, ["URL — link"])

    def test_phrases_are_the_quoted_parts_once_each(self):
        phrases = _markdown.phrases('Use for "brew it", “make coffee” or "brew it".')

        self.assertEqual(phrases, ["brew it", "make coffee"])

    def test_summary_ends_at_the_first_sentence_outside_quotes_and_parentheses(self):
        summary = _markdown.summary('Reads a .fig file (e.g. v2. Or so) as "a. B" does. Then more.')

        self.assertEqual(summary, 'Reads a .fig file (e.g. v2. Or so) as "a. B" does.')
