import tempfile
import unittest
from pathlib import Path
from typing import ClassVar
from unittest.mock import patch

from agents_atlas.render import OptionsError, SiteOptions, build_site
from agents_atlas.render._wiki import load_guides
from helpers import MARKETPLACE, agent, marketplace, skill
from render.support import (
    COMMAND_FILES,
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
            "https://docs.test/atlas/guides/files/flow.png",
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


class IntroTests(GuidesSiteCase):
    def described(self, text: str) -> list[str]:
        site = self.site_of({"Page.md": text})
        return [e.text for e in read_page(site, "guides/index.html").find("small")]

    def test_only_a_paragraph_before_the_first_heading_describes_a_page(self):
        self.assertEqual(self.described("# T\n\nIntro.\n\n## A\n\nLater.\n"), ["Intro."])
        self.assertEqual(self.described("# T\n\n#### Index\n\n- [A](#a)\n\nLater.\n"), [])

    def test_a_long_introduction_is_cut_at_a_word(self):
        for length, expected in ((140, "a" * 140), (141, "word " * 27 + "word…")):
            with self.subTest(length=length):
                text = "a" * 140 if length == 140 else ("word " * 40).strip()

                self.assertEqual(self.described(text), [expected])

    def test_comments_are_left_out_except_in_code(self):
        text = (
            "<!-- top -->\nBefore <!-- inline --> after.\n\n<!--\nblock\n\nstill\n--> tail\n\n"
            "`<!-- span -->`\n\n```\n<!-- fenced -->\n```\n\n    <!-- indented -->\n\n"
            "## Head <!-- h -->\n\n<!-- open\nhidden\n"
        )

        site = self.site_of({"Page.md": text})

        shown = read_page(site, "guides/Page.html").text()
        for gone in ("top", "inline", "block", "still", "open", "hidden"):
            self.assertNotIn(f" {gone} ", f" {shown} ")
        for kept in ("Before after.", "tail", "<!-- span -->", "<!-- fenced -->"):
            self.assertIn(kept, shown)
        self.assertIn("<!-- indented -->", shown)
        self.assertIn("text-head", read_page(site, "guides/Page.html").ids())


class RemovedTitleTests(GuidesSiteCase):
    def test_the_title_keeps_its_anchor_and_a_link_to_it_goes_to_the_top(self):
        page = "# Install\n\n[top](#install) [second](#install-1)\n\n## Install\n"
        other = "[top](Page#install) [second](Page#install-1)\n"

        site = self.site_of({"Page.md": page, "Other.md": other})

        found = self.links(site, "guides/Page.html")
        self.assertEqual((found["top"], found["second"]), ("#content", "#text-install-1"))
        found = self.links(site, "guides/Other.html")
        self.assertEqual((found["top"], found["second"]), ("Page.html", "Page.html#text-install-1"))
        self.assertEqual(broken_links(site), [])


class WikiLinkTests(GuidesSiteCase):
    def test_a_page_name_with_spaces_or_a_colon_is_found(self):
        site = self.site_of(
            {
                "Start.md": "[[Named paths]] [[Note: x]]\n",
                "Named-paths.md": "# First\n",
                "Note:-x.md": "# Second\n",
            }
        )

        found = self.links(site, "guides/Start.html")

        self.assertEqual(found["Named paths"], "Named-paths.html")
        self.assertEqual(found["Note: x"], "Note--x.html")


class RepositoryLinkTests(GuidesSiteCase):
    def linked(self, text: str, files: dict[str, str]) -> dict[str, str]:
        self.write({**files, "docs/Guide.md": text, "agents-atlas.yml": "guides: {path: docs}\n"})
        model = self.read(FULL_FILES, repository="acme/tools")
        site = self.build_model(model, guides=load_guides(self.root, None, None))
        return self.links(site, "guides/Guide.html")

    def test_a_decoded_absolute_path_is_never_linked(self):
        (self.root / "docs").mkdir()
        found = self.linked(
            "[a](%2Fetc/passwd) [b](back%5Cslash.txt)\n", {"docs/back\\slash.txt": "x"}
        )

        self.assertNotIn("a", found)
        self.assertNotIn("b", found)

    def test_an_existing_file_outside_the_repository_is_not_linked(self):
        self.write({"x.md": "x"}, self.tmp)
        (self.root / "away").symlink_to(self.tmp, target_is_directory=True)

        found = self.linked("[out](../../x.md) [link](../away/x.md)\n", {})

        self.assertNotIn("out", found)
        self.assertNotIn("link", found)

    def test_a_hidden_file_is_not_linked(self):
        found = self.linked("[env](../.env)\n", {".env": "x"})

        self.assertNotIn("env", found)


class SidebarLabelTests(GuidesSiteCase):
    def lists(self, sidebar: str) -> list[str | None]:
        site = self.site_of({"_Sidebar.md": sidebar, "A.md": "a", "B.md": "b"})
        return [
            e.attrs.get("aria-label")
            for e in read_page(site, "guides/A.html").find("ul", cls="guide-list")
        ]

    def test_the_untitled_list_is_named_when_others_have_titles(self):
        self.assertEqual(self.lists("[A](A)\n**More**\n[B](B)\n"), ["Guides", None])


class ImageTests(GuidesSiteCase):
    def test_an_image_of_the_folder_is_copied_and_a_web_one_stays_a_link(self):
        site = self.site_of(WIKI, images={"images/flow.png": PNG})

        page = read_page(site, "guides/Install.html")

        image = page.find("img")[0]
        self.assertEqual((image.attrs["src"], image.attrs["alt"]), ("files/flow.png", "diagram"))
        self.assertEqual(len(page.find("img")), 1)
        self.assertEqual((site / "guides/files/flow.png").read_bytes(), PNG)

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

    def test_a_file_and_a_folder_of_one_name_are_both_copied(self):
        site = self.site_of(
            {"Page.md": "![a](x%20.png) ![b](x.png/y.png)\n"},
            images={"x .png": PNG, "x.png/y.png": PNG},
        )

        copies = sorted(p.name for p in (site / "guides" / "files").iterdir())

        self.assertEqual(copies, ["x.png", "y.png"])

    def test_names_that_differ_only_in_case_do_not_collide(self):
        site = self.site_of(
            {"Page.md": "![a](a/flow.png) ![b](b/Flow.png)\n"},
            images={"a/flow.png": PNG, "b/Flow.png": PNG + b"2"},
        )

        copies = sorted(p.name for p in (site / "guides" / "files").iterdir())

        self.assertEqual(copies, ["Flow-2.png", "flow.png"])

    def test_an_image_over_the_limit_is_not_copied(self):
        with patch("agents_atlas.render._images.MAX_IMAGE_BYTES", len(PNG) - 1):
            site = self.site_of({"Page.md": "![a](a.png)\n"}, images={"a.png": PNG})

        self.assertFalse((site / "guides" / "files").exists())
        self.assertIn("larger than", self.guides.problems[0].reason)

    def test_an_image_name_with_a_backslash_is_refused(self):
        site = self.site_of({"Page.md": "![a](a%5Cb.png)\n"}, images={"a\\b.png": PNG})

        self.assertFalse((site / "guides" / "files").exists())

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
        own = ["assets/site.css", "assets/guides.css", "assets/llms.css"]
        self.assertEqual(sheets, [*own, "assets/style.css"])


DOC = """# How tasting works

Cups are compared.

![diagram](images/flow.png)

## Steps

### Cup

[down](#steps) [me](Tasting#cup) [top](#how-tasting-works) [rules](Rules#named-paths)
[more](More#cup) [skill](cafe)
"""
MORE = "# More on cups\n\n## Steps\n\n### Cup\n\n[back](Tasting#steps) [whole](Tasting)\n"
ATTACH_WIKI = {
    "_Sidebar.md": "**Setup**\n- [Rules](Rules)\n- [Tasting notes](Tasting)\n",
    "Rules.md": "# Rules\n\n## Named paths\n\n[how](Tasting) [cup](Tasting#cup) "
    "[title](Tasting#how-tasting-works) [more](More) [gone](Tasting#nowhere)\n",
    "Tasting.md": DOC,
    "More.md": MORE,
}
ATTACH = "{taste: Tasting, cafe/grinder: [More, Tasting.md, tasting]}"
TASTE = "skills/taste.html"
GRINDER = "agents/cafe.grinder.html"


class AttachCase(GuidesSiteCase):
    def attached(self, wiki=ATTACH_WIKI, attach=ATTACH, files=FULL_FILES, **options):
        folder = self.tmp / "wiki"
        self.write(wiki, folder)
        (folder / "images").mkdir(exist_ok=True)
        (folder / "images" / "flow.png").write_bytes(PNG)
        config = f"guides: {{path: unused, attach: {attach}}}\n"
        model = self.read({**files, "agents-atlas.yml": files.get("agents-atlas.yml", "") + config})
        self.guides = load_guides(self.root, None, folder, model.plugins)
        return self.build_model(model, guides=self.guides, **options)

    def reported(self):
        return [(problem.path, problem.reason) for problem in self.guides.problems]


class AttachedPageTests(AttachCase):
    def test_the_site_is_sound(self):
        site = self.attached()

        self.assertEqual(broken_links(site), [])
        for page in iter_html(site):
            self.assertEqual(html_problems(page.read_text(encoding="utf-8")), [], page.name)
        self.assertEqual(self.reported(), [])

    def test_an_attached_page_is_a_section_of_the_item_and_not_a_guide(self):
        site = self.attached()

        page = read_page(site, TASTE)

        self.assertEqual(page.sections()[0], "doc-tasting")
        self.assertEqual(page.find("h2")[0].text, "Tasting notes")
        self.assertNotIn("How tasting works", page.text())
        self.assertIn("Tasting notes", page.find("nav", cls="toc")[0].text)
        self.assertEqual(
            sorted(p.name for p in (site / "guides").glob("*.html")), ["Rules.html", "index.html"]
        )
        for path in ("index.html", "guides/index.html", "guides/Rules.html"):
            found = [e.text for e in read_page(site, path).find("a", cls="guide")]
            self.assertNotIn("Tasting notes", found, path)
        self.assertEqual(read_page(site, "guides/Rules.html").find("a", rel="next"), [])
        self.assertNotIn("guides/Tasting", (site / "llms.txt").read_text(encoding="utf-8"))
        self.assertEqual(read_page(site, GRINDER).sections()[:2], ["doc-more", "doc-tasting"])

    def test_the_title_is_the_heading_or_the_name_when_the_sidebar_does_not_list_it(self):
        wiki = {"A-page.md": "# The heading\n", "B-page.md": "Text.\n"}

        site = self.attached(wiki, "{taste: [A-page, B-page]}")

        found = [e.text for e in read_page(site, TASTE).find("h2")]
        self.assertEqual(found[:2], ["The heading", "B page"])
        self.assertEqual(self.reported(), [])

    def test_it_comes_after_how_to_ask_and_before_the_rest_in_the_order_of_the_list(self):
        files = dict(COMMAND_FILES)
        files["skills/brew/SKILL.md"] = skill(
            "brew", 'Brews. Use when the user says "make coffee".', "Run the `grinder` agent.\n"
        )
        files["commands/order.md"] = files["commands/order.md"].replace(
            "Takes an order.", 'Takes an order. Use when the user says "one coffee".'
        )
        wiki = {"One.md": "1\n", "Two.md": "2\n"}

        site = self.attached(wiki, "{order: One, brew: [Two, One], idle: One}", files)

        order = read_page(site, "commands/order.html").sections()
        self.assertEqual(order[:5], ["call", "allowed", "ask", "doc-one", "flow"])
        brew = read_page(site, "skills/brew.html").sections()
        self.assertEqual(brew[:3], ["ask", "doc-two", "doc-one"])
        self.assertEqual(read_page(site, "agents/idle.html").sections()[0], "doc-one")

    def test_it_comes_before_the_instructions_of_an_item_with_nothing_else(self):
        site = self.attached({"One.md": "1\n"}, "{cafe/taste: One}")

        sections = read_page(site, TASTE).sections()

        self.assertLess(sections.index("doc-one"), sections.index("instructions"))
        self.assertEqual(read_page(site, TASTE).find("section", cls="folded", id="doc-one"), [])

    def test_headings_are_below_the_section_and_their_ids_are_the_page_s_own(self):
        wiki = {
            "A.b.md": "## Steps\n\n## Steps\n\n# Instructions\n",
            "Ab.md": "## Steps\n",
        }

        site = self.attached(wiki, "{taste: [A.b, Ab]}")

        text = (site / TASTE).read_text(encoding="utf-8")
        self.assertIn('<h3 class="md-h md-h1" id="doc-ab.instructions">', text)
        self.assertIn('<h4 class="md-h md-h2" id="doc-ab.steps-1">', text)
        self.assertIn('<h3 class="md-h md-h2" id="doc-ab-2.steps">', text)
        self.assertEqual(html_problems(text), [])

    def test_links_to_an_attached_page_reach_its_section(self):
        site = self.attached()

        found = self.links(site, "guides/Rules.html")

        section = "../skills/taste.html#doc-tasting"
        self.assertEqual(found["how"], section)
        self.assertEqual(found["cup"], "../skills/taste.html#doc-tasting.cup")
        self.assertEqual(found["title"], section)
        self.assertEqual(found["gone"], section)
        self.assertEqual(found["more"], f"../{GRINDER}#doc-more")

    def test_links_inside_an_attached_page_are_those_of_the_page_of_the_item(self):
        site = self.attached()

        taste = self.links(site, TASTE)
        grinder = self.links(site, GRINDER)

        self.assertEqual(taste["down"], "#doc-tasting.steps")
        self.assertEqual(taste["me"], "taste.html#doc-tasting.cup")
        self.assertEqual(taste["top"], "#doc-tasting")
        self.assertEqual(taste["rules"], "../guides/Rules.html#text-named-paths")
        self.assertEqual(taste["more"], f"../{GRINDER}#doc-more.cup")
        self.assertEqual(grinder["me"], "cafe.grinder.html#doc-tasting.cup")
        self.assertEqual(grinder["back"], "cafe.grinder.html#doc-tasting.steps")
        self.assertEqual(grinder["whole"], "cafe.grinder.html#doc-tasting")
        for path in (TASTE, GRINDER):
            sources = [e.attrs["src"] for e in read_page(site, path).find("img")]
            self.assertEqual(sources, ["../guides/files/flow.png"], path)

    def test_with_every_page_attached_the_site_has_no_guides(self):
        wiki = {"_Sidebar.md": "- [Tasting](Tasting)\n", "Tasting.md": "![d](images/flow.png)\n"}

        site = self.attached(wiki, "{taste: Tasting}")

        home = read_page(site, "index.html")
        self.assertEqual(home.find("nav", cls="guide-block"), [])
        self.assertNotIn("Guides", [a.text for a in home.find("a")])
        self.assertEqual(
            sorted(p.name for p in (site / "guides").rglob("*")), ["files", "flow.png"]
        )
        self.assertTrue((site / "assets" / "guides.css").is_file())
        self.assertEqual([e for e in search_data(site) if e["k"] == "guide"], [])
        self.assertNotIn("## Guides", (site / "llms.txt").read_text(encoding="utf-8"))
        self.assertEqual(broken_links(site), [])
        self.assertEqual(self.reported(), [])

    def test_the_search_leads_to_the_section_of_the_first_item(self):
        site = self.attached()

        found = [e for e in search_data(site) if "#" in e["u"]]

        self.assertEqual(
            found[0],
            {
                "n": "Tasting notes",
                "k": "skill",
                "p": "taste",
                "u": "skills/taste.html#doc-tasting",
                "s": "Cups are compared.",
                "t": "Steps Cup",
            },
        )
        self.assertEqual([e["u"] for e in found[1:]], [f"{GRINDER}#doc-more"])

    def test_the_search_reads_a_wiki_link_of_an_attached_page_as_its_text(self):
        wiki = {
            "Page.md": "See [[the rules|Rules]].\n\n## About [[Rules]]\n",
            "Rules.md": "R.\n",
        }

        site = self.attached(wiki, "{taste: Page}")

        entry = next(e for e in search_data(site) if e["u"].endswith("#doc-page"))
        self.assertEqual((entry["s"], entry["t"]), ("See the rules.", "About Rules"))

    def test_text_of_an_attached_page_is_never_markup(self):
        wiki = {
            "_Sidebar.md": f"[{HOSTILE}](Bad)\n",
            "Bad.md": f"# {HOSTILE}\n\n{HOSTILE}\n\n## {HOSTILE}\n\n<script>x()</script>\n\n"
            "[js](javascript:alert(1))\n",
        }

        site = self.attached(wiki, "{taste: Bad}")

        text = (site / TASTE).read_text(encoding="utf-8")
        for unsafe in ("<img src=x", "{{ 49", "<script>x()", 'href="javascript:'):
            self.assertNotIn(unsafe, text)
        self.assertEqual(html_problems(text), [])
        self.assertNotIn("</script>", (site / "assets" / "data.js").read_text(encoding="utf-8"))
        copy = (site / "skills/taste.md").read_text(encoding="utf-8")
        self.assertNotIn("\n<script>", copy)
        self.assertNotIn("## <img", copy)

    def test_the_output_may_not_hold_an_attached_page(self):
        self.write({"Page.md": "Page.\n"}, self.tmp / "out" / "wiki")
        self.write({"agents-atlas.yml": "guides: {path: unused, attach: {taste: Page}}\n"})
        model = self.read(FULL_FILES)
        guides = load_guides(self.root, None, self.tmp / "out" / "wiki", model.plugins)

        with self.assertRaisesRegex(OptionsError, "Page.md"):
            build_site(model, self.tmp / "out", SiteOptions(guides=guides))

    def test_a_page_that_cannot_be_read_leaves_nothing_behind(self):
        for data, reason in (
            (b"x" * 2_000_001, "larger than"),
            (b"\xff\xfe broken", "not UTF-8 text"),
        ):
            with self.subTest(reason=reason):
                (self.tmp / "wiki").mkdir(exist_ok=True)
                (self.tmp / "wiki" / "Bad.md").write_bytes(data)

                site = self.attached({"_Sidebar.md": "- [Bad](Bad)\n"}, "{taste: Bad}")

                problems = self.reported()
                self.assertEqual([path for path, _ in problems], ["Bad.md", "."])
                self.assertIn(reason, problems[0][1])
                self.assertEqual(problems[1][1], "no guide to publish")
                self.assertNotIn("doc-bad", read_page(site, TASTE).sections())
                self.assertNotIn("Guides", [a.text for a in read_page(site, TASTE).find("a")])
                self.assertFalse((site / "guides").exists())
                self.assertEqual(broken_links(site), [])

    def test_a_link_to_a_page_that_cannot_be_read_is_plain_text(self):
        (self.tmp / "wiki").mkdir()
        (self.tmp / "wiki" / "Bad.md").write_bytes(b"\xff")

        site = self.attached({"Home.md": "[gone](Bad)\n"}, "{taste: Bad}")

        self.assertNotIn("gone", self.links(site, "guides/Home.html"))
        self.assertEqual(broken_links(site), [])

    def test_links_to_the_repository_work_with_every_page_attached(self):
        page = "[file](../cafe/skills/brew/notes.md) [item](../cafe/skills/brew/SKILL.md)\n"
        config = "guides: {path: docs, attach: {taste: Page}}\n"
        self.write({**FULL_FILES, "docs/Page.md": page, "agents-atlas.yml": config})
        model = self.read({}, repository="acme/tools")

        site = self.build_model(model, guides=load_guides(self.root, None, None, model.plugins))

        found = self.links(site, TASTE)
        url = "https://github.com/acme/tools/blob/HEAD/cafe/skills/brew/notes.md"
        self.assertEqual((found["file"], found["item"]), (url, "cafe.brew.html"))


class AttachNameTests(AttachCase):
    WIKI: ClassVar = {
        "_Sidebar.md": "- [Listed](Listed)\n",
        "Listed.md": "L.\n",
        "Loose.md": "O.\n",
    }

    def refused(self, key, files=FULL_FILES):
        """The warnings of a build that attaches a page to `key`."""
        self.attached(self.WIKI, f"{{{key}: Loose}}", files)
        return [reason for path, reason in self.reported() if path == "agents-atlas.yml"]

    def test_a_name_in_two_plugins_is_answered_with_the_keys_to_write(self):
        found = self.refused("brew")

        self.assertEqual(
            found,
            [
                "guides.attach: 'brew' names 2 items; not attached, "
                "write one of: cafe/brew, bar/brew"
            ],
        )
        self.assertEqual([g.name for g in self.guides.pages], ["Listed"])

    def test_the_plugin_before_the_name_picks_one(self):
        site = self.attached(self.WIKI, "{Bar/Brew.md: Loose}")

        self.assertIn("doc-loose", read_page(site, "skills/bar.brew.html").sections())
        self.assertNotIn("doc-loose", read_page(site, "skills/cafe.brew.html").sections())
        self.assertEqual(self.reported(), [])

    KINDS: ClassVar = {
        **COMMAND_FILES,
        "agents/brew.md": agent("brew"),
        "commands/brew.md": "Brews.\n",
    }

    def test_each_kind_of_one_name_gets_its_own_page(self):
        wiki = {"S.md": "S.\n", "A.md": "A.\n", "C.md": "C.\n"}
        attach = "{cafe/skills/brew: S, cafe/agents/brew: A, Cafe/Commands/Brew.md: C}"

        site = self.attached(wiki, attach, self.KINDS)

        self.assertEqual(self.reported(), [])
        for path, page in (("skills", "s"), ("agents", "a"), ("commands", "c")):
            found = read_page(site, f"{path}/brew.html").sections()
            self.assertEqual([i for i in found if i.startswith("doc-")], [f"doc-{page}"], path)

    def test_a_name_of_several_kinds_is_answered_with_a_key_for_each(self):
        for key in ("brew", "cafe/brew"):
            with self.subTest(key=key):
                self.assertEqual(
                    self.refused(key, self.KINDS),
                    [
                        f"guides.attach: {key!r} names 3 items; not attached, "
                        "write one of: cafe/commands/brew, cafe/skills/brew, cafe/agents/brew"
                    ],
                )

    def test_each_item_is_offered_its_shortest_key(self):
        files = {**FULL_FILES, "cafe/agents/brew.md": agent("brew")}

        found = self.refused("brew", files)

        self.assertEqual(
            found[0].partition("write one of: ")[2],
            "cafe/skills/brew, cafe/agents/brew, bar/brew",
        )

    def test_a_kind_that_is_unknown_or_has_no_such_item_names_nothing(self):
        for key in ("cafe/skill/brew", "cafe/hooks/brew", "cafe/agents/taste"):
            with self.subTest(key=key):
                self.assertEqual(
                    self.refused(key),
                    [
                        f"guides.attach: {key!r} names no skill, agent or command; "
                        "not attached, use name, plugin/name or plugin/skills|agents|commands/name"
                    ],
                )

    def test_a_folder_outside_plugins_takes_the_three_forms(self):
        files = {
            "agents-atlas.yml": (
                "skills: [{path: kit, name: Kit}]\nagents: [{path: a, name: Kit}]\n"
            ),
            "kit/tone/SKILL.md": skill("tone"),
            "a/tone.md": agent("tone"),
        }
        wiki = {"S.md": "S.\n", "A.md": "A.\n"}

        site = self.attached(wiki, "{Kit/skills/tone: S, Kit/agents/tone: A}", files)

        self.assertEqual(self.reported(), [])
        self.assertIn("doc-s", read_page(site, "skills/tone.html").sections())
        self.assertIn("doc-a", read_page(site, "agents/tone.html").sections())

    def test_two_parts_are_a_plugin_and_a_name_even_for_a_plugin_called_skills(self):
        files = {
            MARKETPLACE: marketplace(
                {"name": "skills", "source": "./a"}, {"name": "bar", "source": "./b"}
            ),
            "a/skills/brew/SKILL.md": skill(),
            "b/skills/brew/SKILL.md": skill(),
        }

        site = self.attached(self.WIKI, "{skills/brew: Loose}", files)

        self.assertEqual(self.reported(), [])
        self.assertIn("doc-loose", read_page(site, "skills/skills.brew.html").sections())
        self.assertNotIn("doc-loose", read_page(site, "skills/bar.brew.html").sections())

    def test_names_that_differ_only_by_case_ask_for_a_rename(self):
        files = {
            MARKETPLACE: marketplace(
                {"name": "cafe", "source": "./a"}, {"name": "Cafe", "source": "./b"}
            ),
            "a/skills/brew/SKILL.md": skill(),
            "b/skills/brew/SKILL.md": skill(),
        }

        self.assertEqual(
            self.refused("cafe/brew", files),
            [
                "guides.attach: 'cafe/brew' names 2 items; not attached, "
                "rename what differs only by case or spaces"
            ],
        )
        files["a/agents/brew.md"] = agent("brew")
        self.assertEqual(
            self.refused("brew", files),
            [
                "guides.attach: 'brew' names 3 items; not attached, "
                "write one of: cafe/agents/brew or rename what differs only by case or spaces"
            ],
        )

    def test_warnings_name_the_config_file_that_was_chosen(self):
        config = self.tmp / "atlas.yml"
        config.write_text("guides: {path: wiki, attach: {nothing: Gone}}\n", encoding="utf-8")
        self.write({"Page.md": "P.\n"}, self.tmp / "wiki")
        model = self.read(FULL_FILES)

        guides = load_guides(self.root, config, None, model.plugins)

        self.assertEqual([p.path for p in guides.problems], ["atlas.yml", "atlas.yml"])

    def test_a_name_that_matches_nothing_leaves_the_page_as_it_was(self):
        self.attached(self.WIKI, "{nothing: [Listed, Loose], cafe: Listed}")

        self.assertEqual([g.name for g in self.guides.pages], ["Listed"])
        reasons = [reason for _, reason in self.reported()]
        self.assertEqual(len([r for r in reasons if "names no skill, agent or command" in r]), 2)
        self.assertIn("not listed in _Sidebar.md, not published", reasons)

    def test_a_page_that_does_not_exist_is_skipped(self):
        site = self.attached(self.WIKI, "{taste: [Nowhere, loose]}")

        self.assertEqual(read_page(site, TASTE).sections()[0], "doc-loose")
        self.assertEqual(
            self.reported(),
            [
                (
                    "agents-atlas.yml",
                    "guides.attach: 'taste' lists 'Nowhere', which is not a page of the folder",
                )
            ],
        )

    def test_an_empty_list_of_pages_is_reported(self):
        self.attached(self.WIKI, "{taste: []}")

        self.assertIn(
            ("agents-atlas.yml", "guides.attach: 'taste' lists no page; not attached"),
            self.reported(),
        )

    def test_two_keys_of_one_item_add_up_their_pages(self):
        site = self.attached(self.WIKI, "{taste: Loose, cafe/taste: Listed}")

        self.assertEqual(read_page(site, TASTE).sections()[:2], ["doc-loose", "doc-listed"])

    def test_two_keys_of_one_item_show_a_page_once(self):
        site = self.attached(self.WIKI, "{taste: Loose, cafe/taste: Loose.md}")

        self.assertEqual(read_page(site, TASTE).sections().count("doc-loose"), 1)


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
                "s": "",
                "t": "Named paths",
            },
        )


if __name__ == "__main__":
    unittest.main()
