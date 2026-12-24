import posixpath
import unittest

from agents_atlas.model import ItemKind, ItemRef, Plugin, PluginKind
from agents_atlas.render._links import PageIndex, PageLinks, _relative, github_url


def plugin(name: str = "demo", repository: str | None = "acme/tools", ref: str | None = None):
    return Plugin(
        name=name,
        namespace=name,
        version=None,
        description=None,
        folder="",
        repository=repository,
        external=False,
        read=True,
        install=None,
        updated=None,
        ref=ref,
    )


def skill(plugin_name: str, name: str) -> ItemRef:
    return ItemRef(plugin_name, ItemKind.SKILL, name)


class RelativeLinkTests(unittest.TestCase):
    def test_it_gives_what_relpath_gives(self):
        paths = ["index.html", "skills/a.html", "skills/b.html", "agents/a.html", "assets/f/x.js"]
        for here in paths:
            for path in paths:
                with self.subTest(here=here, path=path):
                    expected = posixpath.relpath(path, posixpath.dirname(here) or ".")

                    self.assertEqual(_relative(path, here), expected)


class PageIndexTests(unittest.TestCase):
    def test_a_name_shared_by_two_plugins_takes_the_plugin_in_front(self):
        refs = [skill("a", "brew"), skill("b", "brew"), skill("a", "pour")]

        pages = PageIndex([plugin("a"), plugin("b")], refs)

        self.assertEqual(
            [pages.item(ref) for ref in refs],
            ["skills/a.brew.html", "skills/b.brew.html", "skills/pour.html"],
        )

    def test_names_that_differ_only_in_case_or_symbols_get_their_own_pages(self):
        refs = [skill("a", "Brew"), skill("a", "brew"), skill("a", "br/ew"), skill("a", "br ew")]

        pages = PageIndex([plugin("a")], refs)

        found = [pages.item(ref).casefold() for ref in refs]
        self.assertEqual(len(set(found)), len(refs))

    def test_a_hostile_or_endless_name_stays_a_plain_file_of_its_folder(self):
        refs = [skill("a", "../../etc"), skill("a", "x" * 400), skill("a", "CON"), skill("a", "..")]

        pages = PageIndex([plugin("a")], refs)

        for ref in refs:
            folder, _, name = pages.item(ref).partition("/")
            self.assertEqual(folder, "skills")
            self.assertNotIn("/", name)
            self.assertFalse(name.startswith("."), name)
            self.assertLessEqual(len(name.encode()), 100)
        self.assertNotEqual(pages.item(refs[2]).casefold(), "skills/con.html")


class PageLinksTests(unittest.TestCase):
    def setUp(self):
        self.pages = PageIndex([plugin()], [])

    def test_links_are_relative_to_the_page(self):
        links = PageLinks(self.pages, "skills/brew.html")

        self.assertEqual(links.to("index.html"), "../index.html")
        self.assertEqual(links.asset("site.css"), "../assets/site.css")

    def test_a_base_url_makes_them_absolute(self):
        links = PageLinks(self.pages, "skills/brew.html", "https://example.test/docs/")

        self.assertEqual(links.to("index.html"), "https://example.test/docs/index.html")


class GithubUrlTests(unittest.TestCase):
    def test_no_repository_gives_no_address(self):
        self.assertIsNone(github_url(plugin(repository=None), "a.md"))

    def test_a_line_of_a_markdown_file_is_shown_as_source(self):
        url = github_url(plugin(ref="abc"), "a b.md", line=3)

        self.assertEqual(url, "https://github.com/acme/tools/blob/abc/a%20b.md?plain=1#L3")


class SkillFolderPathTests(unittest.TestCase):
    def test_folders_with_the_same_file_name_get_their_own_pages(self):
        folders = [
            Plugin(name, None, None, None, name, None, False, True, None, None, None, kind=kind)
            for name, kind in (
                ("a b", PluginKind.PLUGIN),
                ("a b", PluginKind.FOLDER),
                ("A-b", PluginKind.FOLDER),
            )
        ]

        pages = PageIndex(folders[1:], [])

        self.assertEqual(
            (pages.plugin("a b"), pages.plugin("A-b")), ("folders/a-b.html", "folders/A-b-2.html")
        )
        self.assertEqual(PageIndex(folders[:1], []).plugin("a b"), "plugins/a-b.html")


if __name__ == "__main__":
    unittest.main()
