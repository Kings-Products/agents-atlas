import unittest

from docs import DocsError
from docs.checks import check_text_copies
from docs.llms import write_llms
from docs.wiki import LOGO_URL, Page

from helpers import RepoCase

URL = "https://site.test/"
PAGES = [
    Page("Overview", "Home", "", "index.md"),
    Page("Features", "What is read", "Features", "features/index.md"),
    Page("Evals", "Evals", "Features", "features/evals.md"),
]
WIKI = {
    "wiki/Overview.md": f"# ![Atlas]({LOGO_URL})\n\nReads [what](Features). More text.\n",
    "wiki/Features.md": "# What is read\n\nFiles of `a/<name>`, e.g. skills. More.\n",
    "wiki/Evals.md": "# Evals\n\n[[Home|Overview]] has them.\n\n## The rules\n\n"
    "[up](#the-rules) `[x](Gone)`\n",
}


class LlmsCase(RepoCase):
    def build(self, **changed):
        self.write({**WIKI, **{f"wiki/{name}.md": text for name, text in changed.items()}})
        site = self.root / "site"
        write_llms(
            self.root / "wiki", site, PAGES, URL, "https://code.test/atlas", "Atlas", "What it is."
        )
        return site

    def read(self, path):
        return (self.root / "site" / path).read_text(encoding="utf-8")


class WriteTests(LlmsCase):
    def test_llms_txt_lists_the_copies_under_the_sections_with_their_first_sentence(self):
        self.build()

        self.assertEqual(
            self.read("llms.txt"),
            "# Atlas\n\n> What it is.\n\n"
            f"[All pages in one file]({URL}llms-full.txt), "
            "[GitHub repository](https://code.test/atlas).\n\n## Docs\n\n"
            f"- [Home]({URL}index.md): Reads what.\n\n## Features\n\n"
            f"- [What is read]({URL}features/index.md): Files of `a/<name>`, e.g. skills.\n"
            f"- [Evals]({URL}features/evals/index.md): Home has them.\n",
        )

    def test_a_copy_links_to_the_other_copies_without_what_only_the_theme_reads(self):
        self.build()

        self.assertIn(f"# ![Atlas]({LOGO_URL})\n", self.read("index.md"))
        self.assertNotIn("atlas-logo", self.read("index.md"))
        self.assertIn(f"[what]({URL}features/index.md)", self.read("index.md"))
        self.assertIn(
            f"[up]({URL}features/evals/index.md#the-rules) `[x](Gone)`",
            self.read("features/evals/index.md"),
        )

    def test_llms_full_holds_every_page_under_its_title_and_address(self):
        self.build()

        full = self.read("llms-full.txt")

        self.assertTrue(full.startswith(f"# Home\n\nAddress: {URL}index.md\n\nReads [what]({URL}"))
        self.assertLess(full.index("# What is read\n"), full.index("# Evals\n"))
        self.assertIn(f"# Evals\n\nAddress: {URL}features/evals/index.md\n\n[Home]", full)

    def test_a_page_with_no_paragraph_under_its_title_is_refused(self):
        blocks = [
            "| Key | What |\n|---|---|",
            "## Rules",
            "- one",
            "* one",
            "+ one",
            "1. one",
            "> quoted",
            "```\ncode\n```",
            "~~~\ncode\n~~~",
            "![a picture](https://example.test/a.png)",
            "<div>text</div>",
            "",
        ]
        for block in blocks:
            refusal = self.assertRaisesRegex(DocsError, "Evals.md has no paragraph")
            with self.subTest(block=block), refusal:
                self.build(Evals=f"# Evals\n\n{block}\n")


class CheckTests(LlmsCase):
    def refused(self, site, reason):
        with self.assertRaisesRegex(DocsError, reason):
            check_text_copies(site, URL, PAGES)

    def change(self, path, old, new):
        (self.root / "site" / path).write_text(self.read(path).replace(old, new), "utf-8")

    def test_what_is_written_is_accepted(self):
        self.write({"site/index.html": ""})
        site = self.build(Features=f"# F\n\nSee [a]({URL}llms.txt) and [b]({URL}).\n")

        check_text_copies(site, URL, PAGES)

    def test_a_link_to_a_heading_of_an_html_page_is_accepted(self):
        self.write({"site/features/evals/index.html": '<h2 id="the-rules">The rules</h2>'})
        site = self.build(Features=f"# F\n\nSee [a]({URL}features/evals/#the-rules).\n")

        check_text_copies(site, URL, PAGES)

    def test_a_link_to_a_heading_an_html_page_does_not_have_is_refused(self):
        self.write({"site/features/evals/index.html": '<h2 id="the-rules">The rules</h2>'})
        site = self.build(Features=f"# F\n\nSee [a]({URL}features/evals/#gone).\n")

        self.refused(site, "features/index.md: https://site.test/features/evals/#gone")

    def test_links_in_fenced_code_are_ignored(self):
        site = self.build(Features="# F\n\nText.\n\n```markdown\n[b](nowhere)\n```\n")

        check_text_copies(site, URL, PAGES)

    def test_a_broken_link_of_llms_txt_itself_is_refused(self):
        site = self.build()
        self.change("llms.txt", "> What it is.", "> [a](gone.md)")

        self.refused(site, "llms.txt: gone.md")

    def test_a_missing_copy_is_refused(self):
        site = self.build()
        (site / "features" / "evals" / "index.md").unlink()

        self.refused(site, "features/evals/index.md is missing")

    def test_a_page_missing_from_llms_txt_is_refused(self):
        site = self.build()
        self.change("llms.txt", "- [Evals]", "- Evals")
        self.change("llms.txt", f"({URL}features/evals/index.md)", "")

        self.refused(site, "llms.txt misses Evals")

    def test_a_page_missing_from_llms_full_is_refused(self):
        site = self.build()
        self.change("llms-full.txt", f"Address: {URL}features/evals/index.md", "")

        self.refused(site, "llms-full.txt misses Evals")

    def test_a_link_to_a_file_the_site_does_not_have_is_refused(self):
        site = self.build(Features=f"# F\n\nSee [a]({URL}gone.txt).\n")

        self.refused(site, "features/index.md: https://site.test/gone.txt")

    def test_a_link_to_a_heading_a_copy_does_not_have_is_refused(self):
        site = self.build(Features="# F\n\nSee [a](Evals#gone).\n")

        self.refused(site, "llms-full.txt: https://site.test/features/evals/index.md#gone")

    def test_a_relative_link_is_refused(self):
        site = self.build()
        self.change("llms-full.txt", "More text.", "[a](evals.md)")

        self.refused(site, "llms-full.txt: evals.md")


if __name__ == "__main__":
    unittest.main()
