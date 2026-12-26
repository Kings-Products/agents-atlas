import unittest

from markdown_it import MarkdownIt

from agents_atlas.render._markdown import Link, Resolver
from agents_atlas.render._rewrite import blocks, code, fence, inline, paragraph, plain, table


def reading(text: str) -> list[str]:
    """The kinds of block a reader of Markdown that takes HTML finds in a text."""
    return [token.type for token in MarkdownIt("commonmark").enable("table").parse(text)]


class BlocksTests(unittest.TestCase):
    def test_the_highest_heading_takes_the_level_asked_and_the_others_follow(self):
        found = blocks("Title\n=====\n\n## Part\n\n###### Deep\n", Resolver())

        self.assertEqual(found, "### Title\n\n#### Part\n\n###### Deep")

    def test_a_fence_left_open_is_closed(self):
        found = blocks("```sh\necho `a`\n", Resolver())

        self.assertEqual(found, "```sh\necho `a`\n```")

    def test_a_fence_is_longer_than_the_fences_of_the_code(self):
        found = blocks("~~~~\n```\ninside\n```\n~~~~\n", Resolver())

        self.assertEqual(found, "````\n```\ninside\n```\n````")

    def test_raw_html_is_written_as_text(self):
        found = blocks("<script>alert(1)</script>\n\nA <b>bold</b> word.\n", Resolver())

        self.assertNotIn("html_block", reading(found))
        self.assertEqual(found, "\\<script>alert(1)\\</script>\n\nA \\<b>bold\\</b> word.")

    def test_text_that_looks_like_a_block_stays_a_paragraph(self):
        for text in (
            "\\# no",
            "\\- no",
            "\\+ no",
            "1\\. no",
            "\\> no",
            "a\n\\=\\=\\=",
            "a\\\n\\---",
        ):
            with self.subTest(text=text):
                found = blocks(text, Resolver())

                self.assertEqual(reading(found), ["paragraph_open", "inline", "paragraph_close"])

    def test_lists_quotes_tasks_and_tables_are_written_again(self):
        text = """
        1. one
           - [x] done
        2. two

        > [!NOTE]
        > Mind it.

        | a | b |
        |---|---|
        | `x\\|y` | 2 |
        """
        text = "\n".join(line[8:] for line in text.split("\n"))

        found = blocks(text, Resolver())

        self.assertEqual(
            found,
            "1. one\n   - [x] done\n2. two\n\n> **Note** Mind it.\n\n"
            "| a | b |\n|---|---|\n| `x\\|y` | 2 |",
        )

    def test_a_nested_list_that_opens_with_nothing_stays_a_list(self):
        found = blocks("- Steps:\n\n  1. [a]: b\n  2. two\n", Resolver())

        kinds = reading(found)
        self.assertEqual(kinds.count("ordered_list_open"), 1)
        self.assertNotIn("1.", [token.content for token in MarkdownIt().parse(found)])

    def test_lists_keep_their_first_number_and_their_blank_lines(self):
        self.assertEqual(blocks("3. c\n4. d\n", Resolver()), "3. c\n4. d")
        self.assertEqual(blocks("- a\n\n- b\n", Resolver()), "- a\n\n- b")

    def test_rules_hashes_breaks_and_entities_keep_their_meaning(self):
        for text, written in (
            ("a\n\n---\n", "a\n\n***"),
            ("# C \\#\n", "### C \\#"),
            ("a  \nb", "a\\\nb"),
            ("a &amp;lt; b", "a \\&lt; b"),
            ("a\x00\x07b", "a\ufffd\x07b"),
        ):
            with self.subTest(text=text):
                self.assertEqual(blocks(text, Resolver()), written)

    def test_nested_lists_and_quotes_of_any_depth_are_written(self):
        for text in (
            "> " * 2000 + "x",
            "- " * 2000 + "x",
            "".join(f"{'  ' * n}- x\n" for n in range(500)),
        ):
            with self.subTest(text=text[:8]):
                # Past its own limit the parser leaves the text out, as on the HTML page.
                self.assertTrue(blocks(text, Resolver()))

    def test_control_characters_are_left_out_of_names_and_code(self):
        self.assertEqual(plain("a\x00\x07b"), "ab")
        self.assertEqual(code("a\x00b"), "`ab`")
        self.assertEqual(fence("a\x00b"), "```\nab\n```")

    def test_a_link_goes_where_the_resolver_says_and_an_unsafe_one_is_its_label(self):
        resolver = Resolver(link=lambda href: "over (there).md")

        found = blocks(
            "[a](b.md) [c](javascript:x) [d](#part) ![e](https://x.test/i.png)", resolver
        )

        self.assertEqual(
            found, r"[a](over%20%28there%29.md) \[c\](javascript:x) d [e](https://x.test/i.png)"
        )

    def test_a_code_span_that_names_something_is_a_link(self):
        resolver = Resolver(code=lambda text: Link("there.md") if text == "it" else None)

        self.assertEqual(blocks("`it` and `this`", resolver), "[`it`](there.md) and `this`")


class TextTests(unittest.TestCase):
    def test_a_line_is_written_in_one_line(self):
        self.assertEqual(inline("**a**\n`b` [c](https://x.test)", links=False), "**a** `b` c")

    def test_a_plain_text_reads_as_written(self):
        self.assertEqual(
            plain("a_b _c_ *d* [e](f) <g>\n# h"), "a_b \\_c\\_ \\*d\\* \\[e\\](f) \\<g> # h"
        )
        self.assertEqual(paragraph("# title"), "\\# title")

    def test_code_and_fences_hold_backticks(self):
        self.assertEqual(code("a ``b``"), "``` a ``b`` ```")
        self.assertEqual(fence("````", "a`b"), "`````ab\n````\n`````")

    def test_a_cell_cannot_add_a_column(self):
        self.assertEqual(table(["h"], [["a|b\nc"]]), "| h |\n|---|\n| a\\|b c |")


if __name__ == "__main__":
    unittest.main()
