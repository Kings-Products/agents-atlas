import time
import unittest
from unittest.mock import patch

from agents_atlas import ConfigError
from agents_atlas._files import Tree
from agents_atlas.render._wiki import load_guides, page_key, read_guides
from helpers import RepoCase

SIDEBAR = """
<!-- [Draft](Draft) -->
**[Home](Home)**

**Start**
- [Install it](Install-and-updates)
- [[Named paths|Paths]]
- [[Paths]]
- [README](https://github.com/acme/tools#readme)
- [[Docs|https://example.com/docs]]

## Empty
- [Gone](Gone-page)

### Repository ###
[Maintenance](Maintenance.md#structure) and [again](Home)
"""
WIKI = {
    "_Sidebar.md": SIDEBAR,
    "_Footer.md": "Footer.\n",
    "Home.md": "# Welcome\n\nHello.\n",
    "Install-and-updates.md": "# Install\n\nRun it.\n",
    "Paths.md": "Paths.\n",
    "Maintenance.md": "Maintenance\n===\n\nRelease.\n",
    "Draft.md": "# Draft\n",
}


class GuidesCase(RepoCase):
    def wiki(self, files: dict[str, str]):
        folder = self.tmp / "wiki"
        folder.mkdir(exist_ok=True)
        self.write(files, folder)
        return folder

    def reported(self, guides) -> list[tuple[str, str]]:
        return [(problem.path, problem.reason) for problem in guides.problems]

    def titles(self, guides) -> list[tuple[str, list[str]]]:
        return [(s.title, [g.title for g in s.guides]) for s in guides.sections]


class SidebarTests(GuidesCase):
    def test_the_sidebar_gives_order_names_and_sections(self):
        guides = read_guides(self.wiki(WIKI))

        self.assertEqual(
            self.titles(guides),
            [
                ("", ["Home"]),
                ("Start", ["Install it", "Named paths"]),
                ("Repository", ["Maintenance"]),
            ],
        )

    def test_missing_and_unlisted_pages_are_reported_and_not_published(self):
        guides = read_guides(self.wiki(WIKI))

        self.assertNotIn("Draft", [guide.name for guide in guides.pages])
        self.assertEqual(
            self.reported(guides),
            [
                ("_Sidebar.md", "lists 'Gone-page', which is not a page of the folder"),
                ("Draft.md", "not listed in _Sidebar.md, not published"),
            ],
        )

    def test_the_heading_that_opens_a_page_is_not_part_of_its_body(self):
        guides = read_guides(self.wiki(WIKI))

        pages = {guide.name: guide for guide in guides.pages}
        self.assertEqual(pages["Install-and-updates"].heading, "Install")
        self.assertEqual(pages["Install-and-updates"].body.strip(), "Run it.")
        self.assertEqual(pages["Maintenance"].body.strip(), "Release.")
        self.assertEqual((pages["Paths"].heading, pages["Paths"].body), ("", "Paths.\n"))

    def test_without_a_sidebar_every_page_is_listed_by_name(self):
        wiki = self.wiki(
            {
                "zeta.md": "Zeta.\n",
                "Alpha-page.md": "Alpha.\n",
                "beta.md": "# The second\n",
                "_Footer.md": "Footer.\n",
                "notes.txt": "Notes.\n",
                "sub/deep.md": "Deep.\n",
            }
        )

        guides = read_guides(wiki)

        self.assertEqual(self.titles(guides), [("", ["Alpha page", "The second", "zeta"])])
        self.assertEqual(self.reported(guides), [])

    def test_a_folder_with_nothing_to_publish_says_so(self):
        guides = read_guides(self.wiki({"_Footer.md": "Footer.\n"}))

        self.assertEqual(guides.pages, [])
        self.assertEqual(self.reported(guides), [(".", "no guide to publish")])

    def test_links_to_a_page_and_to_files_are_never_followed(self):
        secret = self.tmp / "secret.md"
        secret.write_text("secret", encoding="utf-8")
        wiki = self.wiki({"Real.md": "Real.\n"})
        (wiki / "Linked.md").symlink_to(secret)

        guides = read_guides(wiki)

        self.assertEqual([guide.name for guide in guides.pages], ["Real"])
        self.assertEqual(self.reported(guides), [("Linked.md", "symbolic link, not followed")])

    def test_names_that_differ_in_case_and_spaces_are_one_page(self):
        self.assertEqual(page_key("./Named Paths.MD"), page_key("named-paths"))


class TitleTests(GuidesCase):
    def guide(self, text: str):
        return read_guides(self.wiki({"Page.md": text})).pages[0]

    def test_a_title_is_read_as_markdown(self):
        for written, title in (
            ("# Working with C#", "Working with C#"),
            ("# A *new* `tool` ##", "A new tool"),
            ("# Read &amp; write", "Read & write"),
            ("# See [[the rules|Rules]]", "See the rules"),
        ):
            with self.subTest(written=written):
                self.assertEqual(self.guide(f"{written}\n\nText.\n").title, title)

    def test_labels_and_section_titles_of_the_sidebar_are_read_as_markdown(self):
        sidebar = (
            "## Using C#\n- [*New* &amp; C#](Page)\n**A `b` &amp; c**\n- [![b](x.png)](Other)\n"
        )

        guides = read_guides(self.wiki({"_Sidebar.md": sidebar, "Page.md": "x", "Other.md": "x"}))

        self.assertEqual(self.titles(guides), [("Using C#", ["New & C#"]), ("A b & c", ["Other"])])

    def test_indented_code_and_a_list_item_are_no_title(self):
        for text in ("    # x\n\nText.\n", "- item\n===\n\nText.\n"):
            with self.subTest(text=text):
                found = self.guide(text)

                self.assertEqual((found.title, found.heading, found.body), ("Page", "", text))

    def test_a_title_after_a_comment_is_found(self):
        found = self.guide("<!-- note -->\n# Title\n\nText.\n")

        self.assertEqual((found.title, found.body.count("Title")), ("Title", 0))

    def test_front_matter_is_left_out(self):
        found = self.guide("---\ntitle: Other\ntags: [a]\n---\n\n# Real\n\nText.\n")

        self.assertEqual((found.title, found.body.strip()), ("Real", "Text."))

    def test_prose_between_two_rules_is_not_front_matter(self):
        text = "---\n\nJust words.\n\n---\n\nMore.\n"

        self.assertEqual(self.guide(text).body, text)

    def test_a_file_name_that_is_not_utf8_gives_a_clean_title(self):
        children = [("caf\udce9.md", False)]
        with (
            patch.object(Tree, "children", return_value=children),
            patch.object(Tree, "text", return_value="Text.\n"),
        ):
            guides = read_guides(self.wiki({}))

        self.assertEqual(guides.pages[0].title, "caf\ufffd")
        self.assertEqual(guides.pages[0].name, "caf\udce9")


class PageNameTests(GuidesCase):
    def test_two_files_of_one_page_name_publish_the_first(self):
        guides = read_guides(self.wiki({"A-b.md": "first", "a b.md": "second"}))

        self.assertEqual(len(guides.pages), 1)
        ((_, reason),) = self.reported(guides)
        self.assertRegex(reason, "same page name as .*, not published")

    def test_links_in_fenced_code_of_the_sidebar_are_not_listed(self):
        sidebar = "[A](A)\n```\n[B](B)\n**Not a section**\n```\n"

        guides = read_guides(self.wiki({"_Sidebar.md": sidebar, "A.md": "a", "B.md": "b"}))

        self.assertEqual(self.titles(guides), [("", ["A"])])


class SidebarSpeedTests(GuidesCase):
    def test_a_link_left_open_before_many_spaces_is_read_at_once(self):
        wiki = self.wiki({"_Sidebar.md": "[a](" + " " * 100_000 + "\n[A](A)\n", "A.md": "a"})

        start = time.monotonic()
        guides = read_guides(wiki)

        self.assertLess(time.monotonic() - start, 3.0)
        self.assertEqual([g.name for g in guides.pages], ["A"])


class HomeSettingTests(GuidesCase):
    def shown(self, home) -> int:
        files = {f"p{number}.md": "x\n" for number in range(6)}
        return len(read_guides(self.wiki(files), home).on_home)

    def test_home_takes_all_none_or_the_first_ones(self):
        for home, shown in ((True, 6), (False, 0), (1, 1), (4, 4), (9, 6)):
            with self.subTest(home=home):
                self.assertEqual(self.shown(home), shown)


class LoadTests(GuidesCase):
    def setUp(self):
        super().setUp()
        self.write({"wiki/Page.md": "Page.\n"})

    def config(self, text: str, root=None):
        self.write({"agents-atlas.yml": text}, root)

    def test_no_guides_are_asked_for_without_the_key_and_the_option(self):
        self.assertIsNone(load_guides(self.root, None, None))

    def test_the_path_of_the_repository_config_is_read_from_the_repository(self):
        self.config("guides: {path: wiki}\n")

        guides = load_guides(self.root, None, None)

        self.assertEqual(([g.name for g in guides.pages], guides.home), (["Page"], 4))
        self.assertEqual(guides.repository_root, self.root)

    def test_the_path_of_a_chosen_config_is_relative_to_that_file(self):
        outside = self.tmp / "settings"
        self.write({"docs/Other.md": "Other.\n"}, outside)
        self.config("guides: {path: docs, home: false}\n", outside)

        guides = load_guides(self.root, outside / "agents-atlas.yml", None)

        self.assertEqual(([g.name for g in guides.pages], guides.home), (["Other"], False))
        self.assertIsNone(guides.repository_root)

    def test_the_folder_of_the_option_wins_and_keeps_the_home_of_the_config(self):
        self.config("guides: {path: nowhere, home: 2}\n")
        cloned = self.tmp / "cloned"
        self.write({"Cloned.md": "Cloned.\n"}, cloned)

        guides = load_guides(self.root, None, cloned)

        self.assertEqual(([g.name for g in guides.pages], guides.home), (["Cloned"], 2))

    def test_a_clone_inside_the_repository_is_not_part_of_it(self):
        (self.root / "wiki" / ".git").mkdir()

        guides = load_guides(self.root, None, self.root / "wiki")

        self.assertIsNone(guides.repository_root)

    def test_a_missing_folder_is_an_error(self):
        self.config("guides: {path: nowhere}\n")
        for folder, message in ((None, "guides.path: 'nowhere'"), (self.tmp / "no", "--guides")):
            with self.subTest(folder=folder), self.assertRaisesRegex(ConfigError, message):
                load_guides(self.root, None, folder)

    def test_the_repository_config_cannot_publish_files_from_outside(self):
        self.write({"private/Secret.md": "secret\n"}, self.tmp)
        (self.root / "linked").symlink_to(self.tmp / "private")
        for path in ("../private", str(self.tmp / "private"), "linked", "wiki/Page.md"):
            self.config(f"guides: {{path: '{path}'}}\n")
            with self.subTest(path=path), self.assertRaisesRegex(ConfigError, "guides.path"):
                load_guides(self.root, None, None)


if __name__ == "__main__":
    unittest.main()
