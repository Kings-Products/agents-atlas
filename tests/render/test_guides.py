import tempfile
import unittest
from pathlib import Path

from agents_atlas._guides import load_guides
from agents_atlas.render import OptionsError, SiteOptions, build_site
from render.support import (
    FULL_FILES,
    SiteCase,
    broken_links,
    html_problems,
    iter_html,
    read_page,
    search_data,
)

PNG = b"\x89PNG\r\n\x1a\nimage"
HOSTILE = '<img src=x onerror=alert(1)>"{{ 7*7 }}</script>'
INSTALL = """# Installing

[![Badge](https://img.test/b.svg)](https://ci.test)

Run the **installer** once, see [[the rules|Rules]].

## Steps

[rules](Rules#named-paths) [md](./Rules.md) [[Rules#Named-paths]] [title](Rules#rules-of-the-house)
[plugin](cafe) [far](far) [skill](taste) [agent](Grinder) [both](brew) [nothing](Nowhere)
[own](#steps) [up](../secret) [js](javascript:alert(1)) [site](https://example.com)

| Page | Link |
|---|---|
| [[Rules\\|Rules]] | `code` |

![diagram](images/flow.png) ![web](https://img.test/x.png)
"""
RULES = "# Rules of the house\n\n## Named paths\n\nText.\n"
WIKI = {
    "_Sidebar.md": "**[Home](Home)**\n\n**Setup**\n- [Install](Install)\n- [Rules](Rules)\n"
    "- [Index](Index)\n- [Index.html](index-2)\n",
    "Home.md": "# Home\n\nThe start.\n",
    "Install.md": INSTALL,
    "Rules.md": RULES,
    "Index.md": "An index page.\n",
    "index-2.md": "Another.\n",
}


class GuidesSiteCase(SiteCase):
    def site_of(self, wiki, files=FULL_FILES, home=4, images=(), **options):
        folder = self.tmp / "wiki"
        self.write(wiki, folder)
        for name, data in dict(images).items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(data)
        self.write({"agents-atlas.yml": f"guides: {{path: unused, home: {home}}}\n"})
        model = self.read(files, repository="acme/tools")
        self.guides = load_guides(self.root, None, folder)
        return self.build_model(model, guides=self.guides, **options)

    def links(self, site, path):
        return {
            e.text: e.attrs["href"]
            for e in read_page(site, path).find("a")
            if "href" in e.attrs and e.text
        }


class PagesTests(GuidesSiteCase):
    def test_the_site_is_sound(self):
        site = self.site_of(WIKI, images={"images/flow.png": PNG})

        self.assertEqual(broken_links(site), [])
        for page in iter_html(site):
            self.assertEqual(html_problems(page.read_text(encoding="utf-8")), [], page.name)

    def test_every_guide_has_its_page_and_none_takes_the_home_of_guides(self):
        site = self.site_of(WIKI)

        pages = sorted(p.name for p in (site / "guides").glob("*.html"))

        self.assertEqual(
            pages,
            [
                "Home.html",
                "Index-2.html",
                "Install.html",
                "Rules.html",
                "index-2-2.html",
                "index.html",
            ],
        )

    def test_the_tab_comes_after_home_on_every_page(self):
        site = self.site_of(WIKI)

        for path, current in (
            ("index.html", None),
            ("flow.html", None),
            ("guides/index.html", "page"),
            ("guides/Rules.html", "true"),
        ):
            with self.subTest(path=path):
                page = read_page(site, path)
                nav = page.find("ul", cls="side-nav")[0].text.split()
                tab = next(a for a in page.find("a") if a.text == "Guides")

                self.assertEqual(nav, ["Home", "Guides", "Flow", "Icons"])
                self.assertEqual(tab.attrs.get("aria-current"), current)

    def test_the_sidebar_of_a_guide_lists_the_guides_and_marks_the_current_one(self):
        site = self.site_of(WIKI)

        page = read_page(site, "guides/Rules.html")

        self.assertEqual(page.find("nav", aria_label="Plugins"), [])
        current = [a.text for a in page.find("a", cls="guide", aria_current="page")]
        self.assertEqual(current, ["Rules"])
        self.assertEqual([e.text for e in page.find("p", cls="label")][:1], ["Setup"])
        self.assertTrue(read_page(site, "flow.html").find("nav", aria_label="Plugins"))

    def test_a_guide_has_its_trail_title_index_and_neighbours(self):
        site = self.site_of(WIKI)

        page = read_page(site, "guides/Rules.html")

        self.assertEqual(page.find("h1")[0].text, "Rules")
        self.assertEqual(page.find("nav", cls="crumbs")[0].text, "HomeGuidesRules")
        self.assertNotIn("Rules of the house", page.text())
        self.assertEqual(page.find("p", cls="lead"), [])
        self.assertEqual(
            page.find("nav", cls="toc")[0].text.split(), ["On", "this", "page", "Named", "paths"]
        )
        self.assertEqual(page.find("a", rel="prev")[0].attrs["href"], "Install.html")
        self.assertEqual(page.find("a", rel="next")[0].attrs["href"], "Index-2.html")

    def test_the_home_of_guides_shows_every_guide_under_its_section(self):
        site = self.site_of(WIKI, home="false")

        page = read_page(site, "guides/index.html")

        self.assertEqual([e.text for e in page.find("h2")], ["Setup"])
        self.assertEqual(len(page.find("ul", cls="guide-cards")), 2)
        self.assertEqual(len(page.find("strong")), 5)

    def test_a_card_describes_the_first_paragraph_with_words(self):
        site = self.site_of({"Install.md": INSTALL, "Empty.md": "## Only a title\n"})

        page = read_page(site, "guides/index.html")

        self.assertEqual(
            [e.text for e in page.find("small")], ["Run the installer once, see the rules."]
        )

    def test_the_same_guides_give_the_same_bytes(self):
        first = self.tree(self.site_of(WIKI, images={"images/flow.png": PNG}))

        second = self.tree(self.site_of(WIKI, images={"images/flow.png": PNG}))

        self.assertEqual(first, second)


class HomeTests(GuidesSiteCase):
    def six(self):
        return {f"Guide-{n}.md": f"Text {n}.\n" for n in range(6)}

    def block(self, home):
        page = read_page(self.site_of(self.six(), home=home), "index.html")
        cards = page.find("nav", cls="guide-block")
        more = page.find("p", cls="guide-all")
        return (
            len(page.find("small")) if cards else 0,
            more[0].text if more else None,
        )

    def test_home_shows_all_none_or_the_first_ones(self):
        for home, expected in (
            ("true", (6, None)),
            ("false", (0, None)),
            (2, (2, "View all 6 guides")),
            (6, (6, None)),
        ):
            with self.subTest(home=home):
                self.assertEqual(self.block(home), expected)

    def test_the_block_comes_before_the_finder_and_the_tab_stays_without_it(self):
        shown = (self.site_of(self.six()) / "index.html").read_text(encoding="utf-8")
        hidden = (self.site_of(self.six(), home="false") / "index.html").read_text(encoding="utf-8")

        self.assertLess(shown.index("guide-block"), shown.index('class="finder"'))
        self.assertNotIn("guide-block", hidden)
        self.assertIn('href="guides/index.html"', hidden)


class LinkTests(GuidesSiteCase):
    def test_links_between_guides_and_to_items_reach_their_pages(self):
        site = self.site_of(WIKI)

        links = self.links(site, "guides/Install.html")

        self.assertEqual(links["rules"], "Rules.html#text-named-paths")
        self.assertEqual(links["md"], "Rules.html")
        self.assertEqual(links["the rules"], "Rules.html")
        self.assertEqual(links["Rules#Named-paths"], "Rules.html#text-named-paths")
        self.assertEqual(links["title"], "Rules.html")
        self.assertEqual(links["plugin"], "../plugins/cafe.html")
        self.assertEqual(links["far"], "../plugins/far.html")
        self.assertEqual(links["skill"], "../skills/taste.html")
        self.assertEqual(links["own"], "#text-steps")
        self.assertEqual(links["site"], "https://example.com")

    def test_links_that_reach_nothing_are_plain_text(self):
        site = self.site_of(WIKI)

        links = self.links(site, "guides/Install.html")

        for label in ("agent", "both", "nothing", "up", "js"):
            self.assertNotIn(label, links)
        self.assertIn("nothing", read_page(site, "guides/Install.html").text())

    def test_guides_of_the_repository_link_its_files_and_items(self):
        self.write(
            {
                **FULL_FILES,
                "docs/Guide.md": "[skill](../cafe/skills/taste/SKILL.md) "
                "[file](../cafe/skills/brew/notes.md) [folder](../cafe/skills/) "
                "[gone](../gone.md) [out](../../x.md)\n",
                "agents-atlas.yml": "guides: {path: docs}\n",
            }
        )
        model = self.read({}, repository="acme/tools")

        site = self.build_model(model, guides=load_guides(self.root, None, None))

        links = self.links(site, "guides/Guide.html")
        base = "https://github.com/acme/tools"
        self.assertEqual(links["skill"], "../skills/taste.html")
        self.assertEqual(links["file"], f"{base}/blob/HEAD/cafe/skills/brew/notes.md")
        self.assertEqual(links["folder"], f"{base}/tree/HEAD/cafe/skills")
        self.assertNotIn("gone", links)
        self.assertNotIn("out", links)

    def test_a_base_url_goes_before_every_link_of_a_guide(self):
        site = self.site_of(
            WIKI, base_url="https://docs.test/atlas", images={"images/flow.png": PNG}
        )

        page = read_page(site, "guides/Install.html")

        self.assertEqual(
            page.find("img")[0].attrs["src"],
            "https://docs.test/atlas/guides/files/images/flow.png",
        )
        internal = [h for h in page.hrefs() if not h.startswith(("https://", "#"))]
        self.assertEqual(internal, [])

    def test_text_of_a_guide_is_never_markup(self):
        site = self.site_of(
            {
                "_Sidebar.md": f"**{HOSTILE}**\n[{HOSTILE}](Bad)\n",
                "Bad.md": f"# {HOSTILE}\n\n{HOSTILE}\n\n## {HOSTILE}\n\n[[{HOSTILE}|Bad]]\n",
            }
        )

        for path in ("index.html", "guides/index.html", "guides/Bad.html"):
            text = (site / path).read_text(encoding="utf-8")
            self.assertNotIn("<img src=x", text, path)
            self.assertNotIn("{{ 49", text, path)
            self.assertEqual(html_problems(text), [], path)
        self.assertNotIn("</script>", (site / "assets" / "data.js").read_text(encoding="utf-8"))


class ImageTests(GuidesSiteCase):
    def test_an_image_of_the_folder_is_copied_and_a_web_one_stays_a_link(self):
        site = self.site_of(WIKI, images={"images/flow.png": PNG})

        page = read_page(site, "guides/Install.html")

        image = page.find("img")[0]
        self.assertEqual(
            (image.attrs["src"], image.attrs["alt"]), ("files/images/flow.png", "diagram")
        )
        self.assertEqual(len(page.find("img")), 1)
        self.assertEqual((site / "guides/files/images/flow.png").read_bytes(), PNG)

    def test_nothing_outside_the_folder_is_copied(self):
        (self.tmp / "secret.png").write_bytes(PNG)
        sources = (
            "![a](../secret.png) ![b](%2E%2E/secret.png) ![c](linked.png) ![d](dir/secret.png)"
        )
        folder = self.tmp / "wiki"
        folder.mkdir()
        (folder / "linked.png").symlink_to(self.tmp / "secret.png")
        (folder / "dir").symlink_to(self.tmp, target_is_directory=True)

        site = self.site_of(
            {"Page.md": f"{sources} ![e](/etc/x.png) ![f]({self.tmp}/secret.png)\n"}
        )

        self.assertFalse((site / "guides" / "files").exists())
        self.assertEqual(read_page(site, "guides/Page.html").find("img"), [])
        self.assertEqual(list(site.rglob("*.png")), [])

    def test_a_file_that_is_not_a_raster_image_is_reported_and_not_copied(self):
        site = self.site_of(
            {"Page.md": "![a](a.svg) ![b](.git/b.png) ![c](missing.png)\n"},
            images={"a.svg": b"<svg/>", ".git/b.png": PNG},
        )

        self.assertFalse((site / "guides" / "files").exists())
        reasons = [problem.reason for problem in self.guides.problems]
        self.assertEqual(
            reasons,
            [
                "image 'a.svg' not copied: not a PNG, JPEG, GIF, WebP or AVIF image",
                "image '.git/b.png' not copied: hidden file",
                "image 'missing.png' not copied: file not found",
            ],
        )

    def test_names_that_fit_no_file_system_do_not_collide(self):
        site = self.site_of(
            {"Page.md": "![a](a%20b.png) ![b](a-b.png)\n"},
            images={"a b.png": PNG, "a-b.png": PNG + b"2"},
        )

        copies = sorted(p.name for p in (site / "guides" / "files").iterdir())

        self.assertEqual(copies, ["a-b-2.png", "a-b.png"])


class OutputTests(GuidesSiteCase):
    def test_the_output_may_not_hold_a_guide(self):
        self.write({"Page.md": "Page.\n"}, self.tmp / "out" / "wiki")
        model = self.read(FULL_FILES)
        guides = load_guides(self.root, None, self.tmp / "out" / "wiki")

        with self.assertRaisesRegex(OptionsError, "Page.md"):
            build_site(model, self.tmp / "out", SiteOptions(guides=guides))

    def test_a_rebuild_without_guides_removes_them(self):
        model = self.read(FULL_FILES)
        self.write({"Page.md": "![a](a.png)\n", "a.png": "x"}, self.tmp / "wiki")
        guides = load_guides(self.root, None, self.tmp / "wiki")
        with tempfile.TemporaryDirectory() as out:
            build_site(model, Path(out), SiteOptions(guides=guides))

            build_site(model, Path(out))

            self.assertFalse((Path(out) / "guides").exists())
            self.assertFalse((Path(out) / "assets" / "guides.css").exists())


class NoGuidesTests(GuidesSiteCase):
    def test_a_folder_with_no_guide_gives_the_site_without_guides(self):
        plain = self.tree(self.build(FULL_FILES))

        empty = self.tree(self.site_of({"_Footer.md": "x\n"}, files={}))

        self.assertEqual(plain, empty)

    def test_a_site_without_guides_has_no_trace_of_them(self):
        site = self.build(FULL_FILES)

        self.assertFalse((site / "guides").exists())
        for path, data in self.tree(site).items():
            if path.endswith((".html", ".js", ".css")) and "licenses" not in path:
                self.assertNotIn(b"i-guide", data, path)
                self.assertNotIn(b"guides/", data, path)

    def test_the_style_of_the_user_loads_after_the_sheet_of_the_guides(self):
        style = self.tmp / "theme.css"
        style.write_text(":root { --bg: #000; }", encoding="utf-8")

        site = self.site_of(WIKI, style=style)

        sheets = [
            e.attrs["href"] for e in read_page(site, "index.html").find("link", rel="stylesheet")
        ]
        self.assertEqual(sheets, ["assets/site.css", "assets/guides.css", "assets/style.css"])


class SearchTests(GuidesSiteCase):
    def test_a_guide_is_found_by_title_first_paragraph_and_headings(self):
        site = self.site_of(WIKI)

        entry = next(e for e in search_data(site) if e["u"] == "guides/Rules.html")

        self.assertEqual(
            entry,
            {
                "n": "Rules",
                "k": "guide",
                "p": "Guide",
                "u": "guides/Rules.html",
                "s": "Text.",
                "t": "Named paths",
            },
        )


if __name__ == "__main__":
    unittest.main()
