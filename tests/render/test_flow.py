import dataclasses
import itertools
import re
import unittest
from pathlib import Path
from unittest import mock

from agents_atlas.render import _flow
from helpers import MARKETPLACE, PLUGIN, agent, manifest, marketplace, skill
from render.support import SiteCase, broken_links, html_problems, iter_html, read_page

CONFIG = """\
commands:
  - prefix: kit
    repository: acme/scripts
    folders: {disk: Scripts/Disk}
"""
FILES = {
    "agents-atlas.yml": CONFIG,
    MARKETPLACE: marketplace(
        {"name": "lab", "source": "./lab"},
        {"name": "far", "source": "./far"},
        name="shop",
    ),
    "lab/.claude-plugin/plugin.json": manifest("lab"),
    "lab/skills/brew/SKILL.md": skill(
        "brew",
        "Brews coffee.",
        "## 1. Grind\n\nCall the `grinder` agent. Run `kit disk`.\n\n"
        "## 2. Roast\n\nCall the `far:roaster` agent. See `taste`.\n",
    ),
    "lab/skills/brew/notes.md": "Notes.\n",
    "lab/skills/taste/SKILL.md": skill("taste", "Tastes."),
    "lab/agents/grinder.md": agent("grinder", "Grinds.", extra="model: haiku\n"),
    "far/.claude-plugin/plugin.json": manifest("far"),
    "far/agents/roaster.md": agent("roaster", "Roasts."),
}


def many(skills: int, agents: int = 0) -> dict[str, str]:
    """A lone plugin with that many skills, and agents that the first skill calls."""
    calls = "".join(f"Call the `a{n}` agent.\n" for n in range(agents))
    files = {PLUGIN: manifest("solo")}
    for n in range(skills):
        files[f"skills/s{n}/SKILL.md"] = skill(f"s{n}", body=calls if n == 0 else "Text.\n")
    for n in range(agents):
        files[f"agents/a{n}.md"] = agent(f"a{n}")
    return files


def top_and_height(element) -> tuple[float, float]:
    style = dict(part.split(":") for part in element.attrs["style"].split(";"))
    return float(style["top"][:-2]), float(style["height"][:-2])


class FlowPageTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(FILES)
        self.page = read_page(self.site, "flow.html")
        self.html = (self.site / "flow.html").read_text(encoding="utf-8")

    def graph(self, plugin: str) -> str:
        start = self.html.index(f'data-graph="{plugin}"')
        end = self.html.find("data-graph=", start + 20)
        return self.html[start : end if end > 0 else len(self.html)]

    def labels(self) -> set[str]:
        return {e.attrs["data-w"]: e.attrs["aria-label"] for e in self.wires()}.values()

    def wires(self):
        return self.page.find(None, cls="wire")

    def test_the_site_is_sound_and_every_page_links_the_flow(self):
        self.assertEqual(broken_links(self.site), [])
        for path in iter_html(self.site):
            self.assertEqual(html_problems(path.read_text(encoding="utf-8")), [], path.name)
            parsed = read_page(self.site, path.relative_to(self.site).as_posix())
            self.assertTrue([h for h in parsed.hrefs() if h.endswith("flow.html")], path.name)

    def test_a_block_has_a_column_for_scripts_skills_and_agents(self):
        block = self.graph("lab")

        self.assertEqual(re.findall(r'class="fcol (\w+)"', block), ["scripts", "skills", "agents"])
        self.assertIn("https://github.com/acme/scripts/tree/HEAD/Scripts/Disk", block)
        self.assertIn("from far", block)

    def test_each_line_says_what_it_joins(self):
        self.assertEqual(
            sorted(label.removesuffix(": where it is written") for label in self.labels()),
            [
                "brew calls grinder",
                "brew calls roaster",
                "brew only mentions taste",
                "brew runs kit disk",
            ],
        )

    def test_every_line_of_the_drawing_has_its_entry_in_the_list_and_back(self):
        drawn = {wire.attrs["data-w"] for wire in self.wires()}
        listed = {e.attrs["id"] for e in self.page.find("div", cls="said-body")}

        self.assertEqual(drawn, listed)
        self.assertEqual(len(drawn), 4)

    def test_an_entry_quotes_the_place_and_links_the_line_on_github(self):
        entry = self.page.find("div", cls="said-body")[0]

        self.assertIn("Call the grinder agent", entry.text)
        self.assertIn("skills/brew/SKILL.md:", entry.text)
        self.assertTrue([h for h in self.page.hrefs() if re.search(r"SKILL\.md\?plain=1#L\d+$", h)])

    def test_the_nodes_of_a_column_do_not_overlap(self):
        for column in re.findall(r'<div class="fcol .*?</ul></div>\n', self.html, re.DOTALL):
            found = re.findall(r'data-h="[\d.]+" style="top:([\d.]+)px;height:([\d.]+)px"', column)
            boxes = sorted((float(top), float(height)) for top, height in found)
            for (top, height), (next_top, _) in itertools.pairwise(boxes):
                self.assertLessEqual(top + height, next_top)

    def test_a_skill_page_draws_what_it_calls_with_the_step(self):
        page = read_page(self.site, "skills/brew.html")

        flow = page.find("div", cls="flow")[0].text
        for text in ("grinder", "haiku", "Step 1", "roaster", "from far", "kit disk"):
            self.assertIn(text, flow)
        self.assertEqual(page.sections()[:2], ["flow", "steps"])

    def test_a_skill_that_calls_nothing_has_no_flow_section(self):
        page = read_page(self.site, "skills/taste.html")

        self.assertNotIn("flow", page.ids())

    def test_a_plugin_page_has_the_map_after_how_to_install(self):
        page = read_page(self.site, "plugins/lab.html")

        found = page.sections()
        self.assertEqual(found.index("map"), found.index("install") + 1)
        self.assertTrue(page.find("div", cls="fdraw"))


class OtherPluginTests(SiteCase):
    def lab(self, body: str):
        site = self.build(
            {
                MARKETPLACE: marketplace(
                    {"name": "lab", "source": "./lab"}, {"name": "far", "source": "./far"}
                ),
                "lab/.claude-plugin/plugin.json": manifest("lab"),
                "lab/skills/brew/SKILL.md": skill("brew", body=body),
                "far/.claude-plugin/plugin.json": manifest("far"),
                "far/agents/roaster.md": agent("roaster"),
            }
        )
        return read_page(site, "plugins/lab.html")

    def test_an_item_only_mentioned_is_left_out_of_the_drawing_until_mentions_are_shown(self):
        page = self.lab("See `far:roaster`.\n")

        node = page.find("li", cls="agent")[0]
        self.assertIn("hidden", node.attrs)
        self.assertIn("data-aside", node.attrs)
        self.assertIn("hidden", page.find("div", cls="agents")[0].attrs)
        self.assertIn("hidden", page.find(None, cls="wire")[0].attrs)

    def test_an_item_that_is_called_is_always_drawn(self):
        page = self.lab("Call the `far:roaster` agent.\n\nSee `far:roaster`.\n")

        self.assertNotIn("hidden", page.find("li", cls="agent")[0].attrs)
        self.assertEqual([w for w in page.find(None, cls="wire") if "hidden" in w.attrs], [])

    def test_the_drawing_takes_no_room_for_what_it_hides(self):
        alone = self.lab("Text.\n").find("div", cls="fdraw")[0].attrs["style"]
        aside = self.lab("See `far:roaster`.\n").find("div", cls="fdraw")[0].attrs["style"]

        self.assertEqual(aside, alone)


class NameWrapTests(unittest.TestCase):
    def test_a_long_name_wraps_at_its_hyphens(self):
        self.assertEqual(_flow._wrapped("code-documentation-code-reviewer", 24), 2)
        self.assertEqual(_flow._wrapped("aaaaaaaaaa-bbbbbbbbbb-cccccccccc", 12), 3)

    def test_a_name_with_no_place_to_break_is_cut(self):
        self.assertEqual(_flow._wrapped("a" * 50, 24), 3)


class AnyRepositoryTests(SiteCase):
    def flow(self, files: dict[str, str]):
        site = self.build(files)
        for path in iter_html(site):
            self.assertEqual(html_problems(path.read_text(encoding="utf-8")), [], path.name)
        return read_page(site, "flow.html")

    def columns(self, page) -> list[str]:
        return [next(iter(c.classes - {"fcol"})) for c in page.find("div", cls="fcol")]

    def test_a_plugin_with_only_skills_has_one_column(self):
        page = self.flow(many(skills=2))

        self.assertEqual(self.columns(page), ["skills"])
        self.assertIn("No skill or agent calls another one or a script.", page.text())
        self.assertEqual(page.find(None, cls="wire"), [])
        self.assertEqual([b for b in page.find("button") if "data-mentions" in b.attrs], [])

    def test_a_plugin_with_only_agents_has_one_column(self):
        page = self.flow({PLUGIN: manifest("solo"), "agents/a.md": agent("a")})

        self.assertEqual(self.columns(page), ["agents"])

    def test_a_repository_with_nothing_to_draw_says_so(self):
        page = self.flow({PLUGIN: manifest("solo")})

        self.assertIn("There is no skill or agent to draw.", page.text())
        self.assertEqual(page.find("div", cls="fgroup"), [])

    def test_a_column_longer_than_can_be_followed_is_only_listed(self):
        page = self.flow(many(skills=_flow.MAX_COLUMN + 1))

        self.assertIn("Too big to draw", page.text())
        self.assertEqual(page.find("div", cls="fdraw"), [])
        self.assertEqual(len(page.find("li", cls="lrow")), _flow.MAX_COLUMN + 1)

    def test_a_column_at_the_limit_is_still_drawn(self):
        page = self.flow(many(skills=_flow.MAX_COLUMN))

        self.assertEqual(len(page.find("li", cls="fnode")), _flow.MAX_COLUMN)

    def test_more_lines_than_can_be_followed_are_only_listed(self):
        with mock.patch.object(_flow, "MAX_LINES", 2):
            page = self.flow(many(skills=1, agents=3))

        self.assertIn("3 lines), so it is only listed.", page.text())
        self.assertEqual(len(page.find("div", cls="said-body")), 3)

    def test_many_plugins_are_chosen_from_a_list_instead_of_buttons(self):
        names = [f"p{n}" for n in range(_flow.MAX_PLUGIN_CHIPS + 1)]
        files = {MARKETPLACE: marketplace(*({"name": n, "source": f"./{n}"} for n in names))}
        for name in names:
            files[f"{name}/.claude-plugin/plugin.json"] = manifest(name)
            files[f"{name}/agents/a.md"] = agent("a")

        page = self.flow(files)

        self.assertEqual(len(page.find("option")), len(names) + 1)
        self.assertEqual([b for b in page.find("button") if "data-flow-plugin" in b.attrs], [])

    def test_names_of_any_characters_are_text_in_the_drawing(self):
        page = self.flow(
            {
                PLUGIN: manifest("solo"),
                "skills/s/SKILL.md": skill("'<b x=1>'", body="Text.\n"),
                "agents/a.md": agent("'\"><img src=x>'"),
            }
        )

        self.assertEqual((page.find("b"), page.find("img")), ([], []))
        self.assertIn("<b x=1>", page.text())


def line_of(path: str, text: str) -> int:
    return next(n for n, line in enumerate(FILES[path].splitlines(), 1) if text in line)


def entries(page) -> dict[str, str]:
    """The text of each entry of the list, by what its line says."""
    labels = {
        w.attrs["data-w"]: w.attrs["aria-label"].removesuffix(": where it is written")
        for w in page.find(None, cls="wire")
    }
    return {labels[e.attrs["id"]]: e.text for e in page.find("div", cls="said-body")}


class LineTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.page_site = self.build(FILES)
        self.page = read_page(self.page_site, "flow.html")

    def test_each_kind_of_line_links_the_exact_place(self):
        base = "https://github.com/acme/tools/blob/HEAD/lab/skills/brew/SKILL.md?plain=1#L"
        expected = {
            "brew calls grinder": "Call the `grinder`",
            "brew calls roaster": "far:roaster",
            "brew only mentions taste": "See `taste`",
            "brew runs kit disk": "kit disk",
        }
        found = {
            w.attrs["aria-label"].removesuffix(": where it is written"): w.attrs["href"]
            for w in self.page.find("a", cls="wire")
        }

        self.assertEqual(
            found,
            {
                label: f"{base}{line_of('lab/skills/brew/SKILL.md', text)}"
                for label, text in expected.items()
            },
        )

    def test_an_entry_says_the_step_the_plugin_and_the_file(self):
        found = entries(self.page)

        self.assertIn("in step 1", found["brew calls grinder"])
        self.assertIn("in step 2", found["brew calls roaster"])
        line = line_of("lab/skills/brew/SKILL.md", "far:roaster")
        self.assertIn(f"skills/brew/SKILL.md:{line}", found["brew calls roaster"])
        targets = [e.text for e in self.page.find("span", cls="said-target")]
        self.assertIn("roasterfrom farstep 2, Roast", [" ".join(t.split()) for t in targets])

    def test_lines_that_only_mention_have_no_arrow_and_arrows_point_at_the_target(self):
        for wire in re.findall(r'class="wire (\w+)".*?</a>', self.html(), re.DOTALL):
            self.assertIn(wire, ("calls", "mentions", "script"))
        for block in re.findall(r'<a class="wire .*?</a>', self.html(), re.DOTALL):
            tip = re.search(r'class="tip" d="M([\d.]+) [\d.]+L([\d.]+) ', block)
            if "wire mentions" in block:
                self.assertIsNone(tip)
                continue
            start, end = map(
                float, re.search(r'data-x="([\d.]+) .*? ([\d.]+) -?1"', block).groups()
            )
            before, at = map(float, tip.groups())
            self.assertEqual(at, end)
            # The arrow comes from the side the line comes from.
            self.assertEqual(before < at, start < end)

    def html(self) -> str:
        return (Path(self.page_site) / "flow.html").read_text(encoding="utf-8")

    def test_the_button_counts_the_mentions(self):
        (button,) = [b for b in self.page.find("button") if "data-mentions" in b.attrs]

        self.assertEqual(button.text.split()[-1], "1")


class DrawingTests(SiteCase):
    def wires(self, files: dict[str, str]) -> dict[str, tuple[list[float], str]]:
        """The horizontal positions and the path of each line, by what it says."""
        page = read_page(self.build(files), "flow.html")
        return {
            w.attrs["aria-label"].removesuffix(": where it is written"): (
                [float(n) for n in w.attrs["data-x"].split()],
                w.attrs["data-o"],
            )
            for w in page.find(None, cls="wire")
        }

    def test_a_line_inside_a_column_leaves_it_to_the_outside(self):
        found = self.wires(
            {
                PLUGIN: manifest("solo"),
                "skills/brew/SKILL.md": skill("brew", body="See `taste-it`.\n"),
                "skills/taste-it/SKILL.md": skill("taste-it"),
                "agents/a.md": agent("a-one", body="See `b-two`.\n"),
                "agents/b.md": agent("b-two"),
            }
        )

        (x1, c1, *_), _ = found["brew only mentions taste-it"]
        self.assertLess(c1, x1)
        (x1, c1, *_), _ = found["a-one only mentions b-two"]
        self.assertGreater(c1, x1)

    def test_lines_that_reach_the_same_box_end_apart(self):
        found = self.wires(
            {
                PLUGIN: manifest("solo"),
                "skills/s1/SKILL.md": skill("s1", body="Call the `a` agent.\n"),
                "skills/s2/SKILL.md": skill("s2", body="Call the `a` agent.\n"),
                "agents/a.md": agent("a"),
            }
        )

        ends = {offsets.split()[1] for _, offsets in found.values()}
        self.assertEqual(len(ends), 2)

    def test_lines_that_only_mention_are_drawn_under_the_calls(self):
        page = read_page(self.build(FILES), "flow.html")

        kinds = [" ".join(w.classes - {"wire"}) for w in page.find(None, cls="wire")]
        self.assertEqual(kinds[0], "mentions")
        self.assertNotIn("mentions", kinds[1:])

    def test_the_files_of_a_skill_are_linked_and_found_by_the_filter(self):
        page = read_page(self.build(FILES), "flow.html")

        base = "https://github.com/acme/tools/blob/HEAD/lab/skills/brew/notes.md"
        self.assertIn(base, page.hrefs())
        for tag, cls in (("li", "fnode"), ("li", "lrow")):
            texts = [e.attrs["data-text"] for e in page.find(tag, cls=cls)]
            self.assertTrue([t for t in texts if "brew" in t and "notes.md" in t], cls)

    def test_scripts_are_announced_and_their_column_named_after_the_repository(self):
        page = read_page(self.build(FILES), "flow.html")

        self.assertTrue(page.find("li", cls="lg-out"))
        self.assertIn("acme/scripts", page.find("span", cls="outside-repo")[0].text)

    def test_scripts_of_several_repositories_share_a_column_with_no_one_name(self):
        config = (
            "commands: [{prefix: kit, repository: acme/scripts}, "
            "{prefix: box, repository: acme/boxes}]\n"
        )
        page = read_page(
            self.build(
                {
                    "agents-atlas.yml": config,
                    PLUGIN: manifest("solo"),
                    "skills/s/SKILL.md": skill("s", body="Run `kit a` and `box b`.\n"),
                }
            ),
            "flow.html",
        )

        self.assertIn("Scripts of other repositories", page.text())

    def test_the_select_of_plugins_is_not_refilled_by_the_browser(self):
        names = [f"p{n}" for n in range(_flow.MAX_PLUGIN_CHIPS + 1)]
        files = {MARKETPLACE: marketplace(*({"name": n, "source": f"./{n}"} for n in names))}
        for name in names:
            files[f"{name}/.claude-plugin/plugin.json"] = manifest(name)
            files[f"{name}/agents/a.md"] = agent("a")

        (select,) = read_page(self.build(files), "flow.html").find("select")

        self.assertEqual(select.attrs["autocomplete"], "off")


class CrossRepositoryTests(SiteCase):
    def test_a_declared_call_quotes_and_links_the_file_of_the_target(self):
        model = self.read(
            {
                MARKETPLACE: marketplace(
                    {"name": "lab", "source": "./lab"}, {"name": "far", "source": "./far"}
                ),
                "lab/.claude-plugin/plugin.json": manifest("lab"),
                "lab/skills/brew/SKILL.md": skill("brew", "Uses far:roaster.", body="Text.\n"),
                "far/.claude-plugin/plugin.json": manifest("far"),
                "far/agents/roaster.md": agent("roaster", "Called by the lab:brew skill."),
            },
            repository="acme/tools",
        )
        plugins = tuple(
            dataclasses.replace(p, repository="other/place", external=True)
            if p.name == "far"
            else p
            for p in model.plugins
        )
        site = self.build_model(dataclasses.replace(model, plugins=plugins))
        expected = "https://github.com/other/place/blob/HEAD/far/agents/roaster.md?plain=1#L3"

        for page in ("flow.html", "agents/roaster.html", "skills/brew.html", "plugins/lab.html"):
            with self.subTest(page=page):
                found = read_page(site, page)
                wrong = [h for h in found.hrefs() if "acme/tools" in h and "roaster.md" in h]
                self.assertEqual(wrong, [])
        self.assertIn(expected, read_page(site, "flow.html").hrefs())
        self.assertIn(expected, read_page(site, "agents/roaster.html").hrefs())
        self.assertIn("agents/roaster.md:3", read_page(site, "flow.html").text())


class ListRowTests(SiteCase):
    def setUp(self):
        super().setUp()
        site = self.build(
            {
                PLUGIN: manifest("solo"),
                "skills/brew/SKILL.md": skill("brew", body="Call the `busy` agent.\n"),
                "agents/busy.md": agent("busy"),
                "agents/idle.md": agent("idle"),
                "agents/named.md": agent("named", body="See `brew`.\n"),
            }
        )
        page = read_page(site, "flow.html")
        self.rows = {r.text.split()[0]: r for r in page.find("li", cls="lrow")}

    def test_every_agent_has_a_row_that_says_who_calls_it(self):
        self.assertEqual(sorted(self.rows), ["brew", "busy", "idle", "named"])
        self.assertIn("Called by brew", " ".join(self.rows["busy"].text.split()))
        self.assertIn("Calls nothing", self.rows["idle"].text)

    def test_a_row_with_only_mentions_is_shown_without_them(self):
        self.assertIn("Calls nothing", self.rows["named"].text)
        self.assertNotIn("only-mentions", self.rows["named"].classes)

    def test_the_filter_text_has_the_callers_and_not_the_mentions(self):
        self.assertEqual(self.rows["busy"].attrs["data-text"], "solo busy brew")
        self.assertEqual(self.rows["named"].attrs["data-text"], "solo named")


class LimitTests(SiteCase):
    def test_the_limit_of_lines_is_the_last_that_is_drawn(self):
        for limit, drawn in ((3, True), (2, False)):
            with self.subTest(limit=limit), mock.patch.object(_flow, "MAX_LINES", limit):
                page = read_page(self.build(many(skills=1, agents=3)), "flow.html")

                self.assertEqual(bool(page.find("div", cls="fdraw")), drawn)

    def test_as_many_plugins_as_fit_are_buttons(self):
        names = [f"p{n}" for n in range(_flow.MAX_PLUGIN_CHIPS)]
        files = {MARKETPLACE: marketplace(*({"name": n, "source": f"./{n}"} for n in names))}
        for name in names:
            files[f"{name}/.claude-plugin/plugin.json"] = manifest(name)
            files[f"{name}/agents/a.md"] = agent("a")

        page = read_page(self.build(files), "flow.html")

        self.assertEqual(page.find("select"), [])
        chips = [b for b in page.find("button") if "data-flow-plugin" in b.attrs]
        self.assertEqual(len(chips), len(names) + 1)


class SharedNameTests(SiteCase):
    def test_a_name_of_both_a_skill_and_an_agent_says_which_on_its_lines(self):
        page = read_page(
            self.build(
                {
                    PLUGIN: manifest("solo"),
                    "skills/review/SKILL.md": skill("review", body="Call the `review` agent.\n"),
                    "agents/review.md": agent("review", "Called by the review skill."),
                }
            ),
            "flow.html",
        )

        (wire,) = page.find(None, cls="wire")
        self.assertEqual(
            wire.attrs["aria-label"], "review (skill) calls review (agent): where it is written"
        )


class WireMarkupTests(SiteCase):
    def test_without_a_script_no_line_is_a_button(self):
        for repository, tag in (("acme/tools", "a"), (None, "g")):
            with self.subTest(repository=repository):
                page = read_page(self.build(FILES, repository=repository), "flow.html")

                wires = page.find(None, cls="wire")
                self.assertEqual({w.tag for w in wires}, {tag})
                for wire in wires:
                    self.assertNotIn("role", wire.attrs)
                    self.assertNotIn("tabindex", wire.attrs)

    def test_the_plugin_page_loads_the_script_of_the_drawings(self):
        site = self.build(FILES)

        self.assertIn("../assets/flow.js", read_page(site, "plugins/lab.html").hrefs())


if __name__ == "__main__":
    unittest.main()
