import unittest

from agents_atlas.render._markdown import Resolver, has_diagram, render_blocks, render_inline
from render.support import Page, html_problems

RESOLVER = Resolver(link=lambda href: f"page/{href}" if href.endswith(".md") else None)


def blocks(text: str, **options) -> str:
    return str(render_blocks(text, RESOLVER, **options).html)


def anchors(html: str) -> list[str]:
    return [e.attrs["href"] for e in Page(html).find("a")]


class HostileTextTests(unittest.TestCase):
    def test_raw_html_is_shown_as_text(self):
        html = blocks("<script>alert(1)</script>\n\nA <img src=x onerror=alert(1)> b\n")

        self.assertEqual(Page(html).find("script") + Page(html).find("img"), [])
        self.assertIn("&lt;script&gt;", html)

    def test_only_web_and_mail_addresses_are_kept(self):
        for href in (
            "javascript:alert(1)",
            "JAVASCRIPT:alert(1)",
            "data:text/html;base64,PHNjcmlwdD4=",
            "vbscript:x",
            "file:///etc/passwd",
            "//evil.test/x",
            "/etc/passwd",
        ):
            with self.subTest(href=href):
                self.assertEqual(anchors(blocks(f"[label]({href})")), [])
        self.assertEqual(anchors(blocks("[a](https://ok.test)")), ["https://ok.test"])
        self.assertEqual(anchors(blocks("[a](mailto:a@ok.test)")), ["mailto:a@ok.test"])

    def test_an_image_is_never_loaded(self):
        html = blocks("![tracker](https://evil.test/p.png) ![local](p.png)")

        self.assertEqual(Page(html).find("img"), [])
        self.assertEqual(anchors(html), ["https://evil.test/p.png"])
        self.assertIn("local", html)

    def test_an_image_inside_a_link_does_not_nest_links(self):
        html = blocks("[![badge](https://a.test/b.svg)](https://ok.test)")

        self.assertEqual(anchors(html), ["https://ok.test"])

    def test_template_syntax_stays_text(self):
        html = str(render_inline("{{ 7 * 7 }} {% raw %}"))

        self.assertEqual(html, "{{ 7 * 7 }} {% raw %}")

    def test_quotes_cannot_leave_an_attribute(self):
        html = blocks('[a](https://ok.test/"onmouseover="x "t\\"itle")\n\n```"><b>\nx\n```\n')

        self.assertEqual(html_problems(html), [])
        self.assertEqual(Page(html).find("b"), [])
        self.assertFalse(any("onmouseover" in e.attrs for e in Page(html).elements))

    def test_a_path_from_the_root_of_a_host_is_refused_whatever_the_resolver_takes(self):
        anything = Resolver(link=lambda href: href)
        for href in ("/etc/passwd", "//evil.test/x", "%5C%5Cevil.test"):
            with self.subTest(href=href):
                html = str(render_blocks(f"[label]({href})", anything).html)

                self.assertEqual([a for a in anchors(html) if not a.startswith("%")], [])

    def test_no_other_scheme_than_the_web_and_mail_reaches_the_resolver(self):
        anything = Resolver(link=lambda href: href)
        for href in ("data:text/html,x", "ftp://x.test/a", "vbscript:x", "file:///x", "tel:1"):
            with self.subTest(href=href):
                self.assertEqual(anchors(str(render_blocks(f"[a]({href})", anything).html)), [])


class DiagramTests(unittest.TestCase):
    def test_a_mermaid_block_is_marked_only_where_the_resolver_asks_for_diagrams(self):
        text = "```mermaid\nflowchart LR\n```\n"

        drawn = render_blocks(text, Resolver(diagrams=True)).html
        plain = render_blocks(text, Resolver()).html

        self.assertEqual(len(Page(drawn).find("div", "code", data_lang="mermaid")), 1)
        self.assertIn("data-diagram", Page(drawn).find("div", "code")[0].attrs)
        self.assertNotIn("data-diagram", plain)

    def test_the_text_of_a_marked_block_stays_escaped(self):
        html = render_blocks("```mermaid\n<script>x</script>\n```\n", Resolver(diagrams=True)).html

        self.assertNotIn("<script>", html)

    def test_only_a_fence_of_mermaid_counts_as_a_diagram(self):
        for text, expected in (
            ("- item\n\n  ```mermaid\n  a\n  ```\n", True),
            ("```mermaidx\n```\n", False),
            ("    mermaid\n", False),
            ("`mermaid`\n", False),
        ):
            with self.subTest(text=text):
                self.assertEqual(has_diagram(text), expected)


class HeadingTests(unittest.TestCase):
    def test_headings_get_prefixed_unique_ids_below_the_page_title(self):
        rendered = render_blocks("# Ask\n\n## Steps\n\n## Steps\n", RESOLVER, id_prefix="text-")

        page = Page(str(rendered.html))
        self.assertEqual(page.ids(), {"text-ask", "text-steps", "text-steps-1"})
        self.assertEqual(page.find("h1") + page.find("h2"), [])

    def test_a_link_to_a_heading_of_the_text_follows_its_new_id(self):
        html = blocks("## Cup\n\n[up](#cup) [gone](#nothing)\n", id_prefix="text-")

        self.assertEqual(anchors(html), ["#text-cup"])

    def test_a_link_to_a_heading_with_letters_beyond_ascii_is_kept(self):
        html = blocks("## Configuração\n\n[up](#configuração)\n", id_prefix="text-")

        self.assertEqual(anchors(html), ["#text-configuração"])

    def test_many_headings_with_the_same_title_stay_unique(self):
        rendered = render_blocks("# a\n" * 3000 + "# a-1\n", RESOLVER, id_prefix="t-")

        ids = [heading.ident for heading in rendered.toc]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids[:3], ["t-a", "t-a-1", "t-a-2"])


class BlockTests(unittest.TestCase):
    def test_a_table_scrolls_and_names_its_columns(self):
        html = blocks("| a | b |\n|---|---|\n| 1 | 2 |\n")

        self.assertIn('class="table-wrap cols-2"', html)
        self.assertEqual(len(Page(html).find("th", scope="col")), 2)

    def test_task_boxes_and_notes_are_drawn(self):
        html = blocks("- [x] done\n- [ ] open\n\n> [!NOTE]\n> Mind this.\n")

        labels = [e.attrs["aria-label"] for e in Page(html).find("span", cls="box")]
        self.assertEqual(labels, ["Done", "To do"])
        self.assertIn('class="quote-label">Note<', html)

    def test_inside_a_link_every_link_is_only_its_label(self):
        self.assertEqual(str(render_inline("[a](https://ok.test) b", links=False)), "a b")
        self.assertEqual(str(render_inline("![a](https://ok.test/i.png)", links=False)), "a")


if __name__ == "__main__":
    unittest.main()
