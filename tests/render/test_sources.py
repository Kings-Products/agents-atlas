import unittest

from agents_atlas.render._sources import inputs, limits, outputs

BODY = """
## Input

- one
  - nested
- two

## Output

A **table**.

## Never

1. guess
"""


class SourceSectionTests(unittest.TestCase):
    def test_entries_keep_what_is_nested_below_them(self):
        self.assertEqual(inputs(BODY), ["one\n- nested", "two"])

    def test_sections_keep_their_markdown(self):
        self.assertEqual(outputs(BODY), "A **table**.")
        self.assertEqual(limits(BODY), ["guess"])

    def test_a_body_without_the_sections_gives_nothing(self):
        self.assertEqual((inputs("Text."), outputs("Text."), limits("Text.")), ([], "", []))


if __name__ == "__main__":
    unittest.main()
