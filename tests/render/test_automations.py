import contextlib
import io
import json
import re
import unittest

from agents_atlas.cli import main
from agents_atlas.render import SiteOptions, build_site
from agents_atlas.render._automations import check_guides
from agents_atlas.render._wiki import load_guides
from helpers import PLUGIN, manifest, skill
from render.support import (
    FULL_FILES,
    SiteCase,
    broken_links,
    html_problems,
    iter_html,
    read_page,
    search_data,
)

SWEEP = """
name: Sweep
description: Reads and records
trigger: every morning
cards:
  sweep:
    name: Sweep
    passes: {apply: roles to apply for}
    steps: [{name: Read, uses: read}]
  apply:
    name: Apply
    needs: sweep
    optional: {reason: only if wanted, setting: queue, default: off, guide: 'Profile#the-queue'}
    when: there are roles
    note: one browser
    automation: sweep
    steps: [{name: Send, waits: you log in}]
"""
FILES = {
    PLUGIN: manifest("cafe"),
    "skills/read/SKILL.md": skill("read", "Reads."),
    "agents-atlas.yml": "automations: {path: flows}\n",
    "flows/sweep.yml": SWEEP,
}
HOSTILE = '<img src=x onerror=alert(1)>"{{ 7*7 }}</script>'
PAGE = "automations/sweep.html"


class AutomationSiteCase(SiteCase):
    def site_with_guides(
        self, profile="# Profile\n\n## The queue\n\nText.\n", files=FILES, **options
    ):
        folder = self.tmp / "wiki"
        self.write({"Profile.md": profile}, folder)
        self.model = self.read(files, repository="acme/tools")
        guides = load_guides(self.root, None, folder, self.model.plugins)
        check_guides(self.model, guides)
        return self.build_model(self.model, guides=guides, **options)


class PageTests(AutomationSiteCase):
    def test_the_site_is_sound(self):
        site = self.site_with_guides()

        self.assertEqual(self.model.problems, [])
        self.assertEqual(broken_links(site), [])
        for page in iter_html(site):
            self.assertEqual(html_problems(page.read_text(encoding="utf-8")), [], page.name)

    def test_the_page_says_everything_of_the_file(self):
        page = read_page(self.site_with_guides(), PAGE)

        text = page.text()

        for words in (
            "Reads and records",
            "Trigger every morning",
            "Passes to Apply: roles to apply for",
            "Receives from Sweep: roles to apply for",
            "Optional: only if wanted",
            "Setting: queue default off",
            "When: there are roles",
            "Note: one browser",
            "Waits for you: you log in",
        ):
            self.assertIn(words, text)

    def test_uses_the_guide_section_and_the_other_automation_are_links(self):
        hrefs = read_page(self.site_with_guides(), PAGE).hrefs()

        self.assertIn("../skills/read.html", hrefs)
        self.assertIn("../guides/Profile.html#text-the-queue", hrefs)
        self.assertIn("sweep.html", hrefs)

    def test_the_cards_keep_their_links_under_any_base_url(self):
        for base in ("//cdn.example.com/atlas", "https://x.org/my docs"):
            with self.subTest(base=base):
                site = self.site_with_guides(base_url=base)

                html = (site / PAGE).read_text(encoding="utf-8")

                cards = "".join(re.findall(r"<article .*?</article>", html, re.DOTALL))
                for path in ("skills/read.html", PAGE, "guides/Profile.html#text-the-queue"):
                    self.assertIn(f'href="{base}/{path}"', cards)

    def test_the_drawing_has_a_column_per_depth_and_the_values_of_its_edges(self):
        page = read_page(self.site_with_guides(), PAGE)

        drawn = [(e.attrs["id"], e.attrs["data-col"]) for e in page.find("article")]
        lines = [e.attrs for e in page.find("template", "yf-edge")]

        self.assertEqual(drawn, [("cg-card-0", "0"), ("cg-card-1", "1")])
        self.assertEqual(
            [(line["data-from"], line["data-to"], line["data-label"]) for line in lines],
            [("0", "1", "Sweep passes to Apply: roles to apply for")],
        )

    def test_the_list_holds_every_card_without_the_script(self):
        page = read_page(self.site_with_guides(), PAGE)

        listed = page.find("ol", "yf-list")[0]

        self.assertEqual(listed.text.count("Passes to Apply"), 1)
        self.assertEqual(listed.text.count("Needs:"), 1)
        self.assertEqual([e for e in page.find("ol", "yf-steps") if "hidden" in e.attrs], [])

    def test_the_legend_names_only_the_marks_used(self):
        files = {**FILES, "flows/sweep.yml": "name: A\ncards: {a: {}, b: {needs: a}}\n"}

        site = self.build(files)
        legend = read_page(site, PAGE).find("ul", "yf-legend")[0]

        self.assertEqual(" ".join(legend.text.split()), "comes after")

    def test_index_home_sidebar_search_and_icons_name_it(self):
        site = self.site_with_guides()

        self.assertIn("sweep.html", read_page(site, "automations/index.html").hrefs())
        self.assertIn("automations/sweep.html", read_page(site, "index.html").hrefs())
        self.assertIn("automations/index.html", read_page(site, "index.html").hrefs())
        self.assertIn("../automations/index.html", read_page(site, "skills/read.html").hrefs())
        self.assertIn("automations/sweep.html", read_page(site, "icons.html").hrefs())
        entry = next(e for e in search_data(site) if e["k"] == "automation")
        self.assertEqual((entry["n"], entry["u"]), ("Sweep", PAGE))
        self.assertIn("Send", entry["t"])

    def test_the_markdown_copies_and_llms_hold_the_automations(self):
        site = self.site_with_guides()

        page = (site / "automations/sweep.md").read_text(encoding="utf-8")

        self.assertIn("- Passes to Apply: roles to apply for", page)
        self.assertIn("- Needs: Sweep\n- Receives from Sweep: roles to apply for\n", page)
        self.assertIn("1. Read (uses [`read`](../skills/read.md))", page)
        self.assertIn("[Profile, The queue](../guides/Profile.md)", page)
        self.assertIn("automations/sweep.md", (site / "llms.txt").read_text(encoding="utf-8"))
        self.assertIn("# Sweep", (site / "llms-full.txt").read_text(encoding="utf-8"))

    def test_the_script_and_sheets_are_shipped(self):
        site = self.site_with_guides()

        names = {path.name for path in (site / "assets").iterdir()}

        self.assertLessEqual({"cardgraph.js", "cardgraph.css", "automations.css"}, names)


class GuideWarningTests(AutomationSiteCase):
    def reasons(self, **options) -> list[str]:
        self.site_with_guides(**options)
        return [problem.reason for problem in self.model.problems]

    def test_an_unknown_section_is_reported(self):
        self.assertEqual(
            self.reasons(profile="# Profile\n"),
            ["card 'apply': the guide 'Profile' has no section 'the-queue'"],
        )

    def test_an_unknown_guide_is_reported_and_stays_as_words(self):
        files = {**FILES, "flows/sweep.yml": SWEEP.replace("Profile#", "Nowhere#")}

        reasons = self.reasons(files=files)

        self.assertEqual(reasons, ["card 'apply': no page of the guides is called 'Nowhere'"])


class HostileTests(AutomationSiteCase):
    def test_every_text_of_a_file_is_escaped(self):
        said = json.dumps(HOSTILE)
        text = (
            f"name: {said}\ndescription: {said}\ntrigger: {said}\ncards:\n"
            f"  {said}: {{name: {said}, description: {said}, note: {said}, when: {said},\n"
            f"       waits: {said}, automation: {said}, passes: {{b: {said}}},\n"
            f"       optional: {{reason: {said}, setting: {said}, default: {said},"
            f" guide: {said}}},\n"
            f"       steps: [{{name: {said}, uses: {said}, note: {said}, waits: {said}}}]}}\n"
            f"  b: {{needs: {said}}}\n"
        )
        files = {**FILES, "flows/sweep.yml": text}

        site = self.build(files)

        for page in iter_html(site):
            source = page.read_text(encoding="utf-8")
            self.assertNotIn("<img src=x", source, page.name)
            self.assertEqual(html_problems(source), [], page.name)
        markdown = (site / "automations/sweep.md").read_text(encoding="utf-8")
        # Inert in Markdown: escaped in prose, or inside a code span.
        self.assertNotRegex(markdown, r"(?<![\\`])<img")
        self.assertNotIn("</script>", (site / "assets/data.js").read_text(encoding="utf-8"))


SHARED = """
name: Shared
cards:
  one: {name: One, steps: [{name: Look, uses: read}]}
"""
CALLER = """
name: Caller
group: Big
trigger: [often, rarely]
cards:
  first: {name: First, automation: shared}
  second: {name: Second, steps: [{name: Go, automation: shared}, {name: Me, automation: caller}]}
"""
COMPOSED = {**FILES, "flows/caller.yml": CALLER, "flows/shared.yml": SHARED}
del COMPOSED["flows/sweep.yml"]


class CompositionTests(AutomationSiteCase):
    def test_used_by_names_each_card_and_step_that_starts_it(self):
        site = self.build(COMPOSED)

        page = read_page(site, "automations/shared.html")
        section = page.find("ul", "uses")[0]

        self.assertEqual(
            " ".join(section.text.split()), "Caller card First Caller card Second, step Go"
        )
        self.assertIn("caller.html#cg-card-1", page.hrefs())
        self.assertEqual(broken_links(site), [])
        text = (site / "automations/shared.md").read_text(encoding="utf-8")
        self.assertIn("## Used by\n\n- [Caller](../automations/caller.md): card First", text)

    def test_a_flow_that_points_to_itself_has_no_used_by(self):
        site = self.build(COMPOSED)

        self.assertEqual(read_page(site, "automations/caller.html").find("ul", "uses"), [])

    def test_flows_may_use_each_other(self):
        shared = "name: Shared\ncards: {one: {automation: caller}}\n"

        model = self.read({**COMPOSED, "flows/shared.yml": shared})
        site = self.build_model(model)

        self.assertEqual(model.problems, [])
        for name in ("shared", "caller"):
            self.assertEqual(len(read_page(site, f"automations/{name}.html").find("ul", "uses")), 1)

    def test_a_step_links_to_its_automation(self):
        page = read_page(self.build(COMPOSED), "automations/caller.html")

        steps = [e.text for e in page.find("li", "yf-step")]

        self.assertIn("Automation: Shared", " ".join(steps[0].split()))
        self.assertIn("shared.html", page.hrefs())

    def test_the_page_of_a_skill_lists_the_steps_that_use_it(self):
        site = self.build(COMPOSED)

        page = read_page(site, "skills/read.html")

        self.assertEqual(
            " ".join(page.find("ul", "uses")[0].text.split()), "Shared card One, step Look"
        )
        self.assertIn("../automations/shared.html#cg-card-0", page.hrefs())
        text = (site / "skills/read.md").read_text(encoding="utf-8")
        self.assertIn("- [Shared](../automations/shared.md): card One, step Look", text)

    def test_groups_title_the_lists_after_those_without_one(self):
        site = self.build(COMPOSED)

        index = read_page(site, "automations/index.html")
        home = read_page(site, "index.html")

        order = ["automations/shared.html", "automations/caller.html"]
        self.assertEqual([h for h in home.hrefs() if h in order], order)
        self.assertEqual([e.text for e in index.find("h2", "auto-group")], ["Big"])
        self.assertEqual([e.text for e in home.find("h2", "auto-group")], ["Big"])
        side = read_page(site, "automations/shared.html").find("p", "label")
        self.assertIn("Big", [e.text for e in side])
        for path, title in (("index.md", "### Big"), ("automations/index.md", "## Big")):
            text = (site / path).read_text(encoding="utf-8")
            self.assertLess(text.index("[Shared]"), text.index(title), path)
            self.assertLess(text.index(title), text.index("[Caller]"), path)
        self.assertIn(": Big", (site / "llms.txt").read_text(encoding="utf-8"))
        entry = next(e for e in search_data(site) if e["n"] == "Caller")
        self.assertIn("Big", entry["t"])

    def test_without_groups_no_list_has_a_title(self):
        site = self.site_with_guides()

        self.assertEqual(read_page(site, "automations/index.html").find("h2", "auto-group"), [])
        self.assertEqual(read_page(site, "index.html").find("h2", "auto-group"), [])


class GroupOrderTests(AutomationSiteCase):
    def test_every_list_follows_the_order_of_the_config(self):
        files = {
            **COMPOSED,
            "agents-atlas.yml": "automations: {path: flows, groups: [Zeta, Big]}\n",
            "flows/extra.yml": "name: Extra\ngroup: Zeta\ncards: {a: {}}\n",
            "flows/late.yml": "name: Late\ngroup: Unlisted\ncards: {a: {}}\n",
        }

        site = self.build(files)

        order = ["Shared", "Extra", "Caller", "Late"]
        for path in ("index.md", "automations/index.md", "llms.txt"):
            text = (site / path).read_text(encoding="utf-8")
            self.assertEqual(sorted(order, key=lambda name: text.index(f"[{name}]")), order, path)
        for path in ("index.html", "automations/index.html", "automations/late.html"):
            text = read_page(site, path).text()
            found = sorted(("Zeta", "Big", "Unlisted"), key=text.index)
            self.assertEqual(found, ["Zeta", "Big", "Unlisted"], path)


class ManyUsesTests(AutomationSiteCase):
    def test_a_long_list_of_uses_is_cut_and_says_how_many_are_left(self):
        steps = ", ".join(["{name: s, uses: read, automation: shared}"] * 40)
        files = {
            **COMPOSED,
            "flows/caller.yml": f"name: Caller\ncards: {{a: {{steps: [{steps}]}}, b: {{steps: [{steps}]}}}}",
        }

        site = self.build(files)

        for path, more in (("skills/read.html", 31), ("automations/shared.html", 30)):
            page = read_page(site, path)
            self.assertEqual(page.find("ul", "uses")[0].text.count("Caller"), 50, path)
            self.assertIn(f"and {more} more", page.text(), path)
        self.assertIn("- and 31 more", (site / "skills/read.md").read_text(encoding="utf-8"))


class TwinTests(AutomationSiteCase):
    def test_home_lists_the_automations_by_name_and_link(self):
        text = (self.build(FILES) / "index.md").read_text(encoding="utf-8")

        self.assertIn("## Automations\n\n- [Sweep](automations/sweep.md): Reads", text)

    def test_several_triggers_are_a_list(self):
        text = (self.build(COMPOSED) / "automations/caller.md").read_text(encoding="utf-8")

        self.assertIn("- Triggers:\n  - often\n  - rarely", text)

    def test_the_link_to_a_repeated_heading_takes_its_words(self):
        files = {**FILES, "flows/sweep.yml": SWEEP.replace("the-queue", "the-queue-1")}

        site = self.site_with_guides("# Profile\n\n## The queue\n\n## The queue\n", files)

        self.assertEqual(self.model.problems, [])
        self.assertIn("Profile, The queue", read_page(site, PAGE).text())


class WarningPlaceTests(AutomationSiteCase):
    def test_a_guide_warning_names_the_file_that_holds_it(self):
        files = {
            **FILES,
            "flows/a.yml": "name: A\ncards: {x: {}}\n",
            "flows/sweep.yml": SWEEP.replace("Profile#", "Nowhere#"),
        }

        self.site_with_guides(files=files)

        self.assertEqual([p.path for p in self.model.problems], ["flows/sweep.yml"])

    def test_the_build_command_checks_the_guides(self):
        self.write(FILES)
        self.write({"Profile.md": "# Profile\n"}, self.tmp / "wiki")
        errors = io.StringIO()
        arguments = ["build", str(self.root), "--guides", str(self.tmp / "wiki")]

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
            code = main([*arguments, "--output", str(self.tmp / "out")])

        self.assertEqual(code, 0)
        self.assertIn("has no section 'the-queue'", errors.getvalue())


class HostedGuideTests(AutomationSiteCase):
    def hosted(self, guide: str, folder: str = "") -> tuple[list[str], str]:
        files = {**FILES, "flows/sweep.yml": SWEEP.replace("Profile#the-queue", guide)}
        self.model = self.read(files, repository="acme/tools")
        check_guides(self.model, None, hosted=True)
        web = self.tmp / "web"
        page = web / folder / "index.html" if folder else web / "ref" / "index.html"
        self.write({page.name: "<body><!-- agents-atlas:content --></body>"}, page.parent)
        options = SiteOptions(host_page=page)
        build_site(self.model, web / "ref", options, source_roots=[self.root])
        html = (web / "ref" / PAGE).read_text(encoding="utf-8")
        return [problem.reason for problem in self.model.problems], html

    def test_an_address_links_to_a_page_of_the_host(self):
        for guide, href in (
            ("../profile/#the-queue", "../../profile/#the-queue"),
            ("how-to.html", "../how-to.html"),
            ("/docs/profile/", "/docs/profile/"),
            ("https://acme.test/profile", "https://acme.test/profile"),
        ):
            with self.subTest(guide=guide):
                problems, html = self.hosted(guide)

                self.assertEqual(problems, [])
                self.assertIn(f'href="{href}"', html)

    def test_nothing_else_becomes_a_link(self):
        for guide in (
            "javascript:alert(1)//x/y",
            "data:text/html,x/y",
            "//evil.test/x",
            "https:/x",
            "./javascript:alert(1)/x",
            "a/../javascript:alert(1)/x",
            "///evil.test/x",
            "a\\b/c",
            "Profile",
        ):
            with self.subTest(guide=guide):
                problems, html = self.hosted(guide)

                self.assertEqual(len(problems), 1)
                self.assertNotIn(f'href="{guide}', html)

    def test_the_folder_of_the_host_page_is_percent_encoded(self):
        _, html = self.hosted("how-to.html", "a #b")

        self.assertIn('href="../../a%20%23b/how-to.html"', html)

    def test_outside_a_host_page_an_address_is_no_guide(self):
        files = {**FILES, "flows/sweep.yml": SWEEP.replace("Profile#the-queue", "../profile/")}
        model = self.read(files, repository="acme/tools")

        check_guides(model, None)

        self.assertEqual(len(model.problems), 1)


class WithoutAutomationsTests(SiteCase):
    def test_a_site_without_the_key_has_no_trace_of_them(self):
        site = self.build(FULL_FILES)

        for name, data in self.tree(site).items():
            if not name.startswith("assets/"):
                self.assertNotIn(b"utomation", data, name)
        self.assertFalse(list((site / "assets").glob("automations.*")))

    def test_a_folder_with_no_automation_changes_nothing(self):
        files = {**FILES, "flows/sweep.yml": ""}
        with_key = self.tree(self.build(files))
        (self.root / "agents-atlas.yml").unlink()
        del files["agents-atlas.yml"]

        without = self.tree(self.build(files))

        self.assertEqual(with_key, without)


if __name__ == "__main__":
    unittest.main()
