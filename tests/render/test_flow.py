import dataclasses
import itertools
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents_atlas.render import _flow
from agents_atlas.render._flow import build_flow_page
from helpers import MARKETPLACE, PLUGIN, agent, manifest, marketplace, skill
from render.support import (
    AGENTS_ONLY_FILES,
    COMMAND_FILES,
    COMMANDS_ONLY_FILES,
    FULL_FILES,
    LOOSE_FILES,
    MIXED_FILES,
    RICH_FILES,
    SKILLS_ONLY_FILES,
    SiteCase,
    broken_links,
    html_problems,
    iter_html,
    read_page,
)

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


def many(skills: int, agents: int = 0, mention: bool = False) -> dict[str, str]:
    """A lone plugin with that many skills, and agents that the first skill calls.

    With `mention`, the first skill also mentions the second, so that there is a line.
    """
    calls = "".join(f"Call the `a{n}` agent.\n" for n in range(agents))
    calls += "See `s1`.\n" if mention else ""
    files = {PLUGIN: manifest("solo")}
    for n in range(skills):
        files[f"skills/s{n}/SKILL.md"] = skill(f"s{n}", body=calls if n == 0 else "Text.\n")
    for n in range(agents):
        files[f"agents/a{n}.md"] = agent(f"a{n}")
    return files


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
        return self.page.find(None, cls="yf-wire")

    def test_the_site_is_sound_and_every_page_links_the_flow(self):
        self.assertEqual(broken_links(self.site), [])
        for path in iter_html(self.site):
            self.assertEqual(html_problems(path.read_text(encoding="utf-8")), [], path.name)
            parsed = read_page(self.site, path.relative_to(self.site).as_posix())
            self.assertTrue([h for h in parsed.hrefs() if h.endswith("flow.html")], path.name)

    def test_a_block_has_a_column_for_scripts_skills_and_agents(self):
        block = self.graph("lab")

        self.assertEqual(
            re.findall(r'class="yf-mcol" data-column="(\w+)"', block),
            ["scripts", "skills", "agents"],
        )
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
        drawn = {wire.attrs["data-said"] for wire in self.wires()}
        listed = {e.attrs["id"] for e in self.page.find("div", cls="said-body")}

        self.assertEqual(drawn, listed)
        self.assertEqual(len(drawn), 4)

    def test_an_entry_quotes_the_place_and_links_the_line_on_github(self):
        entry = self.page.find("div", cls="said-body")[0]

        self.assertIn("Call the grinder agent", entry.text)
        self.assertIn("skills/brew/SKILL.md:", entry.text)
        self.assertTrue([h for h in self.page.hrefs() if re.search(r"SKILL\.md\?plain=1#L\d+$", h)])

    def test_the_nodes_of_a_column_do_not_overlap(self):
        columns = re.findall(r'<div class="yf-mcol" .*?</ul></div>\n', self.html, re.DOTALL)
        self.assertEqual(len(columns), 3)
        for column in columns:
            found = re.findall(r' style="top:([\d.]+)px;height:([\d.]+)px"', column)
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
        self.assertTrue(page.find("div", cls="yf-map-draw"))


class OtherPluginTests(SiteCase):
    def lab(self, body: str):
        """The page of a plugin with one call of its own, so that mentions start hidden."""
        site = self.build(
            {
                MARKETPLACE: marketplace(
                    {"name": "lab", "source": "./lab"}, {"name": "far", "source": "./far"}
                ),
                "lab/.claude-plugin/plugin.json": manifest("lab"),
                "lab/skills/brew/SKILL.md": skill("brew", body=f"Call the `own` agent.\n\n{body}"),
                "lab/agents/own.md": agent("own"),
                "far/.claude-plugin/plugin.json": manifest("far"),
                "far/agents/roaster.md": agent("roaster"),
            }
        )
        return read_page(site, "plugins/lab.html")

    def test_an_item_only_mentioned_is_left_out_of_the_drawing_until_mentions_are_shown(self):
        page = self.lab("See `far:roaster`.\n")

        (node,) = [n for n in page.find("li", cls="agent") if "data-aside" in n.attrs]
        self.assertIn("hidden", node.attrs)
        (wire,) = page.find(None, cls="yf-weak")
        self.assertIn("hidden", wire.attrs)

    def test_an_item_that_is_called_is_always_drawn(self):
        page = self.lab("Call the `far:roaster` agent.\n\nSee `far:roaster`.\n")

        self.assertEqual([n for n in page.find("li", cls="agent") if "hidden" in n.attrs], [])
        self.assertEqual([w for w in page.find(None, cls="yf-wire") if "hidden" in w.attrs], [])

    def test_the_drawing_takes_no_room_for_what_it_hides(self):
        alone = self.lab("Text.\n").find("div", cls="yf-map-draw")[0].attrs["style"]
        aside = self.lab("See `far:roaster`.\n").find("div", cls="yf-map-draw")[0].attrs["style"]

        self.assertEqual(aside, alone)


def mentioning(mentions: int, calls: int = 1) -> dict[str, str]:
    """A lone plugin whose first skill calls some agents and only mentions others."""
    body = "".join(f"Call the `a{n}` agent.\n" for n in range(calls))
    body += "".join(f"See `m{n}`.\n" for n in range(mentions))
    files = {PLUGIN: manifest("solo"), "skills/brew/SKILL.md": skill("brew", body=body)}
    for name in [f"a{n}" for n in range(calls)] + [f"m{n}" for n in range(mentions)]:
        files[f"agents/{name}.md"] = agent(name)
    return files


def starts_shown(page) -> bool:
    """Whether the page opens with its mentions shown: the class, the button and the lines agree."""
    (body,) = page.find("body")
    (button,) = [b for b in page.find("button") if "data-mentions" in b.attrs]
    shown = "flow-mentions" in body.classes
    lines = page.find(None, cls="yf-weak")
    agree = button.attrs["aria-pressed"] == str(shown).lower()
    if not agree or any("hidden" in line.attrs for line in lines) == shown:
        raise AssertionError((body.attrs, button.attrs, [line.attrs for line in lines]))
    return shown


class MentionStartTests(SiteCase):
    def pages(self, files: dict[str, str], plugin: str = "solo"):
        site = self.build(files)
        return read_page(site, "flow.html"), read_page(site, f"plugins/{plugin}.html")

    def test_mentions_start_shown_when_calls_are_under_a_fifth_of_the_lines(self):
        flow, plugin = self.pages(mentioning(mentions=5))

        self.assertEqual((starts_shown(flow), starts_shown(plugin)), (True, True))

    def test_mentions_start_hidden_when_calls_are_a_fifth_of_the_lines(self):
        files = mentioning(mentions=4)
        files["skills/brew/SKILL.md"] += "See `far:x`.\n"

        flow, plugin = self.pages(files)

        (body,) = flow.find("body")
        self.assertNotIn("flow-mentions", body.classes)
        (body,) = plugin.find("body")
        self.assertNotIn("flow-mentions", body.classes)
        for page in (flow, plugin):
            (button,) = [b for b in page.find("button") if "data-mentions" in b.attrs]
            self.assertEqual(button.attrs["aria-pressed"], "false")

    def test_every_call_of_an_item_counts(self):
        flow, _ = self.pages(mentioning(mentions=8, calls=2))

        (body,) = flow.find("body")
        self.assertNotIn("flow-mentions", body.classes)

    def test_a_script_does_not_count_as_a_call(self):
        files = {
            "agents-atlas.yml": CONFIG,
            PLUGIN: manifest("solo"),
            "skills/brew/SKILL.md": skill("brew", body="Run `kit disk`. See `taste`.\n"),
            "skills/taste/SKILL.md": skill("taste"),
        }

        flow, _ = self.pages(files)

        self.assertTrue(starts_shown(flow))

    def test_each_map_decides_by_its_own_plugin(self):
        files = {
            MARKETPLACE: marketplace(
                {"name": "busy", "source": "./busy"}, {"name": "talk", "source": "./talk"}
            ),
            "busy/.claude-plugin/plugin.json": manifest("busy"),
            "busy/skills/go/SKILL.md": skill(
                "go", body="".join(f"Call the `a{n}` agent.\n" for n in range(3))
            ),
            **{f"busy/agents/a{n}.md": agent(f"a{n}") for n in range(3)},
            "talk/.claude-plugin/plugin.json": manifest("talk"),
            "talk/skills/say/SKILL.md": skill("say", body="See `hear`.\n"),
            "talk/skills/hear/SKILL.md": skill("hear"),
        }
        site = self.build(files)

        found = {
            page: "flow-mentions" in read_page(site, page).find("body")[0].classes
            for page in ("flow.html", "plugins/busy.html", "plugins/talk.html")
        }

        self.assertEqual(
            found,
            {"flow.html": False, "plugins/busy.html": False, "plugins/talk.html": True},
        )

    def test_an_item_only_mentioned_from_outside_is_drawn_from_the_start(self):
        site = self.build(
            {
                MARKETPLACE: marketplace(
                    {"name": "lab", "source": "./lab"}, {"name": "far", "source": "./far"}
                ),
                "lab/.claude-plugin/plugin.json": manifest("lab"),
                "lab/skills/brew/SKILL.md": skill("brew", body="See `far:roaster`.\n"),
                "far/.claude-plugin/plugin.json": manifest("far"),
                "far/agents/roaster.md": agent("roaster"),
            }
        )
        page = read_page(site, "plugins/lab.html")

        (node,) = page.find("li", cls="agent")
        self.assertIn("data-aside", node.attrs)
        self.assertNotIn("hidden", node.attrs)
        self.assertNotIn("hidden", page.find("div", data_column="agents")[0].attrs)

    def test_the_sentence_of_no_calls_stays_when_mentions_start_shown(self):
        flow, _ = self.pages(mentioning(mentions=2, calls=0))

        self.assertTrue(starts_shown(flow))
        self.assertIn("No skill or agent calls another one or a script.", flow.text())


class UnlinkedTests(SiteCase):
    def site(self) -> Path:
        return self.build(
            {
                "agents-atlas.yml": CONFIG,
                MARKETPLACE: marketplace(
                    {"name": "lab", "source": "./lab"},
                    {"name": "far", "source": "./far"},
                    {"name": "calm", "source": "./calm"},
                ),
                "lab/.claude-plugin/plugin.json": manifest("lab"),
                "lab/skills/brew/SKILL.md": skill(
                    "brew", body="Call the `busy` agent. See `told`. Call the `far:used` agent.\n"
                ),
                "lab/skills/disk/SKILL.md": skill("disk", body="Run `kit disk`.\n"),
                "lab/skills/alone/SKILL.md": skill("alone"),
                "lab/skills/alone/notes.md": "Notes.\n",
                "lab/agents/busy.md": agent("busy"),
                "lab/agents/told.md": agent("told"),
                "lab/agents/idle.md": agent("idle"),
                "far/.claude-plugin/plugin.json": manifest("far"),
                "far/agents/used.md": agent("used"),
                "calm/.claude-plugin/plugin.json": manifest("calm"),
                "calm/skills/nap/SKILL.md": skill("nap"),
                "calm/agents/rest.md": agent("rest"),
            }
        )

    def names(self, page, tag: str, cls: str) -> list[str]:
        return sorted(e.text.split()[0] for e in page.find(tag, cls=cls))

    def lone(self, path: Path, plugin: str) -> tuple[list[str], str]:
        """The items listed in the rows and the fold of one plugin of the Flow page."""
        html = path.read_text(encoding="utf-8")
        start = html.index(f'data-graph="{plugin}"')
        end = html.find("data-graph=", start + 20)
        block = html[start : end if end > 0 else len(html)]
        rows = re.findall(r'<li class="lrow".*?<span>([\w-]+)</span>', block)
        fold = re.search(r'<li class="lone">.*?</details>', block, re.DOTALL)
        return sorted(rows), fold.group(0) if fold else ""

    def folded(self, fold: str) -> list[str]:
        return sorted(re.findall(r'<li data-text="[^"]*"><a [^>]*>.*?<span>([\w-]+)</span>', fold))

    def test_only_items_with_no_call_mention_or_script_are_folded(self):
        flow = self.site() / "flow.html"

        rows, fold = self.lone(flow, "lab")

        self.assertEqual(rows, ["brew", "busy", "disk", "told"])
        self.assertEqual(self.folded(fold), ["alone", "idle"])
        self.assertIn("2</span> with no links", fold)

    def test_an_item_called_from_another_plugin_keeps_its_row(self):
        rows, fold = self.lone(self.site() / "flow.html", "far")

        self.assertEqual((rows, fold), (["used"], ""))

    def test_a_plugin_with_no_link_at_all_lists_only_the_fold(self):
        site = self.site()

        rows, fold = self.lone(site / "flow.html", "calm")
        page = read_page(site, "plugins/calm.html")

        self.assertEqual((rows, self.folded(fold)), ([], ["nap", "rest"]))
        self.assertEqual(page.find("li", cls="lrow"), [])
        self.assertEqual(len(page.find("li", cls="lone")), 1)

    def test_the_fold_counts_and_links_each_name(self):
        site = self.site()
        page = read_page(site, "plugins/lab.html")

        (lone,) = page.find("li", cls="lone")
        self.assertIn("2 with no links", " ".join(lone.text.split()))
        self.assertEqual(broken_links(site), [])
        self.assertIn("../agents/idle.html", page.hrefs())

    def test_a_fold_starts_open_only_up_to_a_few_names(self):
        for count, starts_open in ((5, True), (6, False)):
            with self.subTest(count=count):
                page = read_page(self.build(many(skills=count)), "plugins/solo.html")

                self.assertIn(f"{count} with no links", page.text())
                (details,) = page.find("details")
                self.assertEqual("open" in details.attrs, starts_open)

    def test_the_files_of_a_folded_skill_are_still_found_and_opened(self):
        page = read_page(self.site(), "flow.html")

        self.assertTrue([b for b in page.find("button") if "data-files" in b.attrs])
        texts = [e.attrs["data-text"] for e in page.find("li") if "data-text" in e.attrs]
        self.assertIn("lab alone notes.md", texts)


class RowSentenceTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(
            {
                PLUGIN: manifest("solo"),
                "skills/brew/SKILL.md": skill("brew", body="Call the `busy` agent. See `told`.\n"),
                "skills/pour/SKILL.md": skill("pour", body="See `told`, `heard` and `both`.\n"),
                "skills/heard/SKILL.md": skill("heard"),
                "skills/asked/SKILL.md": skill("asked", "Called by the brew skill."),
                "agents/busy.md": agent("busy"),
                "agents/told.md": agent("told"),
                "agents/both.md": agent("both", body="See `busy`.\n"),
            }
        )
        page = read_page(self.site, "flow.html")
        self.rows = {
            r.text.split()[0]: " ".join(r.text.split()) for r in page.find("li", cls="lrow")
        }
        self.hrefs = page.hrefs()

    def test_an_item_only_mentioned_says_by_how_many(self):
        self.assertEqual(self.rows["told"], "told Mentioned by 2")
        self.assertEqual(self.rows["heard"], "heard Mentioned by 1")
        self.assertIn("agents/told.html#used-by", self.hrefs)
        self.assertIn("skills/heard.html#used-by", self.hrefs)

    def test_a_row_that_mentions_and_is_mentioned_says_it_calls_nothing(self):
        self.assertTrue(self.rows["both"].startswith("both Calls nothing Only mentions"))
        self.assertNotIn("Mentioned by", self.rows["both"])

    def test_a_skill_only_called_says_by_how_many(self):
        self.assertEqual(self.rows["asked"], "asked Called by 1")
        self.assertIn("skills/asked.html#used-by", self.hrefs)

    def test_each_count_links_a_section_that_exists(self):
        self.assertEqual(broken_links(self.site), [])

    def test_the_sentence_is_marked_to_go_when_the_mentions_of_the_row_are_shown(self):
        page = read_page(self.site, "flow.html")

        marked = page.find("p", cls="calls-none")

        self.assertEqual(
            sorted(p.text for p in marked), ["Calls no agent or script", "Calls nothing"]
        )


class LinelessTests(SiteCase):
    def site(self) -> Path:
        return self.build(
            {
                MARKETPLACE: marketplace(
                    {"name": "lab", "source": "./lab"},
                    {"name": "calm", "source": "./calm"},
                    {"name": "far", "source": "./far"},
                ),
                "lab/.claude-plugin/plugin.json": manifest("lab"),
                "lab/skills/brew/SKILL.md": skill("brew", body="Call the `far:used` agent.\n"),
                "calm/.claude-plugin/plugin.json": manifest("calm"),
                "calm/skills/nap/SKILL.md": skill("nap"),
                "calm/skills/nap/notes.md": "Notes.\n",
                "far/.claude-plugin/plugin.json": manifest("far"),
                "far/agents/used.md": agent("used"),
            }
        )

    def test_a_plugin_with_no_line_has_no_drawing_only_its_list(self):
        site = self.site()

        for name in ("calm", "far"):
            page = read_page(site, f"plugins/{name}.html")
            self.assertEqual(page.find("div", cls="yf-map-draw"), [], name)
            (listed,) = page.find("ul", cls="flist")
            self.assertIn("only", listed.classes, name)
            self.assertEqual([b for b in page.find("button") if "data-view" in b.attrs], [])
            self.assertEqual(page.find("ul", cls="legend"), [])

    def test_a_plugin_with_a_line_keeps_its_drawing(self):
        page = read_page(self.site(), "plugins/lab.html")

        self.assertEqual(len(page.find("div", cls="yf-map-draw")), 1)
        self.assertTrue([b for b in page.find("button") if "data-view" in b.attrs])

    def test_the_flow_page_offers_the_views_only_when_something_is_drawn(self):
        page = read_page(self.site(), "flow.html")

        self.assertTrue([b for b in page.find("button") if "data-view" in b.attrs])

    def test_a_flow_page_with_no_line_at_all_offers_no_views(self):
        page = read_page(self.build(many(skills=2)), "flow.html")

        self.assertEqual([b for b in page.find("button") if "data-view" in b.attrs], [])

    def test_no_line_is_not_reported_as_too_big(self):
        page = read_page(self.build(many(skills=_flow.MAX_COLUMN + 1)), "flow.html")

        self.assertNotIn("Too big to draw", page.text())

    def test_the_button_of_the_files_is_there_only_when_a_list_of_them_is(self):
        page = read_page(self.site(), "flow.html")

        self.assertEqual([b for b in page.find("button") if "data-files" in b.attrs], [])


class AnyRepositoryTests(SiteCase):
    def flow(self, files: dict[str, str]):
        site = self.build(files)
        for path in iter_html(site):
            self.assertEqual(html_problems(path.read_text(encoding="utf-8")), [], path.name)
        return read_page(site, "flow.html")

    def columns(self, page) -> list[str]:
        return [c.attrs["data-column"] for c in page.find("div", cls="yf-mcol")]

    def test_a_plugin_with_only_skills_has_one_column(self):
        page = self.flow(many(skills=2, mention=True))

        self.assertEqual(self.columns(page), ["skills"])
        self.assertIn("No skill or agent calls another one or a script.", page.text())
        lines = page.find(None, cls="yf-wire")
        self.assertEqual([line for line in lines if "yf-weak" not in line.classes], [])

    def test_a_plugin_with_only_agents_has_one_column(self):
        files = {"agents/a.md": agent("a", body="See `b-b`.\n"), "agents/b.md": agent("b-b")}

        page = self.flow({PLUGIN: manifest("solo"), **files})

        self.assertEqual(self.columns(page), ["agents"])

    def test_a_repository_with_nothing_to_draw_says_so(self):
        page = self.flow({PLUGIN: manifest("solo")})

        self.assertIn("There is no skill or agent to draw.", page.text())
        self.assertEqual(page.find("div", cls="fgroup"), [])

    def test_a_column_longer_than_can_be_followed_is_only_listed(self):
        page = self.flow(many(skills=_flow.MAX_COLUMN + 1, mention=True))

        self.assertIn("Too big to draw", page.text())
        self.assertEqual(page.find("div", cls="yf-map-draw"), [])
        self.assertIn(f"{_flow.MAX_COLUMN - 1} with no links", page.text())

    def test_a_column_at_the_limit_is_still_drawn(self):
        page = self.flow(many(skills=_flow.MAX_COLUMN, mention=True))

        self.assertEqual(len(page.find("li", cls="yf-node")), _flow.MAX_COLUMN)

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
                "skills/s/SKILL.md": skill("'<b x=1>'", body="Call the `a-a` agent.\n"),
                "agents/a-a.md": agent("a-a"),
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
        w.attrs["data-said"]: w.attrs["aria-label"].removesuffix(": where it is written")
        for w in page.find(None, cls="yf-wire")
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
            for w in self.page.find("a", cls="yf-wire")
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
        for block in re.findall(r'<a class="yf-wire.*?</a>', self.html(), re.DOTALL):
            tip = re.search(r'class="yf-tip" d="M([\d.]+) [\d.]+L([\d.]+) ', block)
            if "yf-wire yf-weak" in block:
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
            for w in page.find(None, cls="yf-wire")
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

        weak = ["yf-weak" in w.classes for w in page.find(None, cls="yf-wire")]
        self.assertEqual(weak, [True, False, False, False])

    def test_the_files_of_a_skill_are_linked_and_found_by_the_filter(self):
        page = read_page(self.build(FILES), "flow.html")

        base = "https://github.com/acme/tools/blob/HEAD/lab/skills/brew/notes.md"
        self.assertIn(base, page.hrefs())
        for tag, cls in (("li", "yf-node"), ("li", "lrow")):
            texts = [e.attrs["data-text"] for e in page.find(tag, cls=cls)]
            self.assertTrue([t for t in texts if "brew" in t and "notes.md" in t], cls)

    def test_scripts_are_announced_and_their_column_named_after_the_repository(self):
        page = read_page(self.build(FILES), "flow.html")

        self.assertTrue(page.find("li", cls="lg-out"))
        self.assertIn("acme/scripts", page.find("p", cls="yf-mcol-title")[0].text)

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
        self.assertEqual(sorted(self.rows), ["brew", "busy", "named"])
        self.assertIn("Called by brew", " ".join(self.rows["busy"].text.split()))
        self.assertIn("Calls nothing", self.rows["named"].text)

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

                self.assertEqual(bool(page.find("div", cls="yf-map-draw")), drawn)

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

        (wire,) = page.find(None, cls="yf-wire")
        self.assertEqual(
            wire.attrs["aria-label"], "review (skill) calls review (agent): where it is written"
        )


class WireMarkupTests(SiteCase):
    def test_without_a_script_no_line_is_a_button(self):
        for repository, tag in (("acme/tools", "a"), (None, "g")):
            with self.subTest(repository=repository):
                page = read_page(self.build(FILES, repository=repository), "flow.html")

                wires = page.find(None, cls="yf-wire")
                self.assertEqual({w.tag for w in wires}, {tag})
                for wire in wires:
                    self.assertNotIn("role", wire.attrs)
                    self.assertNotIn("tabindex", wire.attrs)

    def test_a_page_with_a_drawing_loads_its_scripts_and_sheets(self):
        site = self.build(FILES)

        for name, assets in (("flow.html", "assets/"), ("plugins/lab.html", "../assets/")):
            with self.subTest(page=name):
                hrefs = read_page(site, name).hrefs()
                wanted = ("site.css", "cardgraph.css", "maps.css", "cardgraph.js", "flow.js")
                found = [h for h in hrefs if h.removeprefix(assets) in wanted]
                self.assertEqual(found, [assets + asset for asset in wanted])
        for name in ("index.html", "skills/brew.html", "agents/grinder.html"):
            with self.subTest(page=name):
                hrefs = read_page(site, name).hrefs()
                self.assertEqual([h for h in hrefs if "cardgraph" in h or "maps.css" in h], [])

    def test_a_page_without_a_drawing_loads_no_library(self):
        site = self.build(many(skills=2))

        for name in ("flow.html", "plugins/solo.html", "skills/s0.html", "index.html"):
            with self.subTest(page=name):
                hrefs = read_page(site, name).hrefs()
                self.assertEqual([h for h in hrefs if "cardgraph" in h or "maps.css" in h], [])
        found = [*(site / "assets").glob("cardgraph.*"), *(site / "assets").glob("maps.css")]
        self.assertEqual(found, [])


def boxes(html: str, kind: str) -> list[str]:
    """The markup of each box of that kind in the drawings of a page."""
    parts = html.split('<li class="yf-node ')[1:]
    return [part for part in parts if part.startswith(kind)]


class DrawnBoxTests(SiteCase):
    def test_a_script_box_links_its_folder_and_names_the_repository(self):
        site = self.build(FILES)

        [box] = boxes((site / "flow.html").read_text(encoding="utf-8"), "script")

        self.assertIn(
            'href="https://github.com/acme/scripts/tree/HEAD/Scripts/Disk" title="acme/scripts"',
            box,
        )

    def test_a_box_of_another_plugin_says_so_and_lists_no_files(self):
        brew = FILES["lab/skills/brew/SKILL.md"] + "\nUse the `far:pour` skill.\n"
        files = {
            **FILES,
            "lab/skills/brew/SKILL.md": brew,
            "far/skills/pour/SKILL.md": skill("pour"),
            "far/skills/pour/recipe.md": "Recipe.\n",
        }
        html = (self.build(files) / "plugins/lab.html").read_text(encoding="utf-8")

        [box] = [box for box in boxes(html, "skill") if ">pour</span>" in box]

        self.assertIn("from far", box)
        self.assertNotIn("recipe.md", box)

    def test_the_boxes_of_pages_keep_their_links_under_any_base_url(self):
        hooks = '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "a.py"}]}]}}'
        files = {**FILES, "lab/hooks/hooks.json": hooks}
        for base in ("//cdn.example.com/atlas", "https://x.org/my docs"):
            site = self.build(files, base_url=base)
            for name, kinds in (
                ("flow.html", ("skill", "agent", "hook")),
                ("plugins/lab.html", ("skill", "agent")),
            ):
                html = (site / name).read_text(encoding="utf-8")
                for kind in kinds:
                    with self.subTest(base=base, page=name, kind=kind):
                        found = boxes(html, kind)

                        self.assertTrue(found)
                        for box in found:
                            self.assertIn(f'<a class="yf-ref" href="{base}/', box)

    def test_a_drawing_starts_with_the_mentions_its_page_starts_with(self):
        site = self.build(many(skills=2, mention=True))

        for name in ("flow.html", "plugins/solo.html"):
            with self.subTest(page=name):
                [drawn] = read_page(site, name).find("div", cls="yf-map")

                self.assertIn("yf-weak-shown", drawn.attrs["class"])

    def test_a_drawing_has_no_legend_nor_toggle_of_its_own(self):
        html = (self.build(FILES) / "flow.html").read_text(encoding="utf-8")

        self.assertIn("yf-weak", html)
        self.assertNotIn("data-yf-weak", html)
        self.assertNotIn("yf-legend", html)

    def test_a_drawing_is_not_marked_as_having_a_list_of_the_library(self):
        # The sheet of the library hides a drawing so marked on paper and in narrow windows.
        html = (self.build(FILES) / "flow.html").read_text(encoding="utf-8")

        self.assertIn("yf-map-draw", html)
        self.assertNotIn("data-listed", html)


class SkillFolderFlowTests(SiteCase):
    def flow(self, files):
        ctx = self.context(files)
        return build_flow_page(ctx, ctx.links("flow.html"))

    def test_each_folder_is_a_block_that_counts_skills_only(self):
        page = self.flow(MIXED_FILES)

        self.assertEqual([block.counts for block in page.blocks][1:], ["2 skills", "1 skill"])
        self.assertEqual([ref.kind for ref in page.plugins], ["plugin", "folder", "folder"])

    def test_the_filter_over_folders_alone_is_named_after_them(self):
        self.assertEqual(self.flow(LOOSE_FILES).filter_name, "Skill folder")

    def test_the_filter_over_plugins_and_folders_names_both(self):
        self.assertEqual(self.flow(MIXED_FILES).filter_name, "Plugin or skill folder")

    def test_the_filter_over_plugins_alone_keeps_its_name(self):
        self.assertEqual(self.flow(FULL_FILES).filter_name, "Plugin")

    def test_the_words_and_icons_follow_the_number_and_kind_of_groups(self):
        def folders(number):
            paths = "".join(f"  - {{path: g{n}}}\n" for n in range(number))
            skills = {f"g{n}/s{n}/SKILL.md": skill(f"s{n}") for n in range(number)}
            return {"agents-atlas.yml": f"skills:\n{paths}", **skills}

        def build(files):
            self.root = Path(tempfile.mkdtemp(dir=self.tmp))
            return self.build(files)

        plugin = {
            MARKETPLACE: marketplace({"name": "solo", "source": "./solo"}, name="shop"),
            "solo/.claude-plugin/plugin.json": manifest("solo"),
            "solo/skills/brew/SKILL.md": skill(),
        }
        many = _flow.MAX_PLUGIN_CHIPS + 1
        cases = [
            ({}, "Skill folder", "All skill folders", "folder", "Skill folders"),
            (
                plugin,
                "Plugin or skill folder",
                "All plugins and skill folders",
                "plugin",
                "Contents",
            ),
        ]
        for extra, name, every, icon, label in cases:
            with self.subTest(name=name):
                site = build({**folders(many), **extra})
                flow = (site / "flow.html").read_text(encoding="utf-8")
                select = re.search(r'<label class="field select">.*?</label>', flow, re.S)[0]
                home = read_page(site, "index.html")

                self.assertIn(f'<use href="#i-{icon}"/>', select)
                self.assertIn(f'<span class="sr">{name}</span>', select)
                self.assertIn(f'<option value="">{every}</option>', select)
                self.assertEqual(home.find("p", cls="label")[0].text, label)
                totals = " ".join(home.find("ul", cls="totals")[0].text.split())
                self.assertIn(f"{many} skill folders", totals)

        site = build(folders(1))
        few = read_page(site, "flow.html")
        totals = read_page(site, "index.html").find("ul", cls="totals")[0].text.split()
        self.assertEqual(totals[:3], ["1", "skill", "folder"])
        self.assertEqual(few.find("button", data_flow_plugin="g0"), [])

        flow = (build(folders(2)) / "flow.html").read_text(encoding="utf-8")
        chip = re.search(r'<button[^>]*data-flow-plugin="g0"[^>]*>.*?</button>', flow, re.S)[0]
        self.assertIn('<use href="#i-folder"/>', chip)


class AgentsOnlyDrawingTests(SiteCase):
    def drawing(self, files: dict[str, str], count: int = 12):
        # Each agent mentions the next, and some of them stand far apart.
        agents = {
            f"agents/step-{n}.md": agent(f"step-{n}", body=f"See `step-{(n + 1) % count}`.\n")
            for n in range(count)
        }
        site = self.build({PLUGIN: manifest("solo"), **agents, **files})
        return read_page(site, "plugins/solo.html")

    def reach(self, page) -> list[float]:
        """How far right of its end each line goes, in the units of the drawing."""
        lines = [e.attrs["data-x"].split()[:2] for e in page.find(cls="yf-wire")]
        return [float(control) - float(end) for end, control in lines]

    def test_agents_alone_stand_at_the_left_with_their_lines_spread_to_the_right(self):
        page = self.drawing({})

        (column,) = page.find("div", cls="yf-mcol")
        self.assertIn("--yf-left:6.729%", column.attrs["style"])
        self.assertIn("--yf-narrow-left:3.288%", column.attrs["style"])
        self.assertGreater(max(self.reach(page)), 300)

    def test_a_line_between_agents_very_far_apart_reaches_no_further_than_the_cap(self):
        page = self.drawing({}, count=24)

        self.assertEqual(max(self.reach(page)), 600)

    def test_beside_skills_the_agents_stay_at_the_right(self):
        page = self.drawing({"skills/s/SKILL.md": skill("s", body="Call the `step-0` agent.\n")})

        _, column = page.find("div", cls="yf-mcol")
        self.assertIn("--yf-left:68.972%", column.attrs["style"])


class FlowWithoutOneKindTests(SiteCase):
    def header(self, files):
        (head,) = read_page(self.build(files), "flow.html").find("header", cls="fhead")
        return head

    def assert_legends(self, files, there, gone):
        site = self.build(files)
        for path in ("flow.html", "plugins/solo.html"):
            with self.subTest(path=path):
                for legend in read_page(site, path).find("ul", cls="legend"):
                    self.assertIn(there, legend.text)
                    self.assertNotIn(gone, legend.text)
        self.assertEqual(len(read_page(site, "flow.html").find("ul", cls="legend")), 1)

    def test_a_flow_with_nothing_to_draw_has_no_legend(self):
        site = self.build({MARKETPLACE: marketplace(name="bare")})

        page = read_page(site, "flow.html")

        self.assertIn("There is no skill or agent to draw.", page.text())
        self.assertEqual(page.find("ul", cls="legend"), [])
        self.assertEqual([e for e in page.find("input") if "data-flow-q" in e.attrs], [])
        self.assertNotIn("Click a name", page.text())

    def test_a_header_without_agents_counts_the_skills_only(self):
        self.assertIn("solo2 skills", self.header(SKILLS_ONLY_FILES).text)
        self.assertNotIn("agent", self.header(SKILLS_ONLY_FILES).text)

    def test_a_header_without_skills_counts_the_agents_only(self):
        self.assertIn("solo1 agent", self.header(AGENTS_ONLY_FILES).text)
        self.assertNotIn("skill", self.header(AGENTS_ONLY_FILES).text)

    def test_the_legends_of_a_site_without_agents_name_none(self):
        self.assert_legends(SKILLS_ONLY_FILES, "Skill", "Agent")

    def test_the_legends_of_a_site_without_skills_name_none(self):
        self.assert_legends(AGENTS_ONLY_FILES, "Agent", "Skill")


class CommandFlowTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(COMMAND_FILES)
        self.page = read_page(self.site, "flow.html")

    def test_commands_come_first_in_the_column_of_the_skills_which_says_so(self):
        column = self.page.find("div", cls="yf-mcol")[1]
        kinds = [
            "command" if "command" in node.classes else "skill"
            for node in self.page.find("li", cls="yf-node")
            if node.classes & {"command", "skill"}
        ]

        self.assertIn("Commands and skills", column.text)
        self.assertEqual(kinds, ["command", "skill"])
        self.assertIn("CommandSkillAgent", self.page.find("ul", cls="legend")[0].text)

    def test_the_counts_and_the_words_name_commands(self):
        self.assertIn("1 command, 1 skill, 2 agents", self.page.text())
        self.assertIn("Which command or skill calls which agent", self.page.text())

    def test_a_column_of_commands_alone_is_named_after_them(self):
        files = {
            PLUGIN: manifest("cafe"),
            "commands/go.md": "Run the `grinder` agent.\n",
            "agents/grinder.md": agent("grinder"),
        }
        (self.root / "skills/brew/SKILL.md").unlink()
        (self.root / "commands/order.md").unlink()
        (self.root / "agents/idle.md").unlink()

        page = read_page(self.build(files), "plugins/cafe.html")

        titles = [e.text.strip() for e in page.find("p", cls="yf-mcol-title")]
        self.assertIn("Commands", titles)

    def test_the_flow_of_a_command_starts_with_its_own_kind(self):
        page = read_page(self.site, "commands/order.html")

        start = page.find("div", cls="node")[0]
        self.assertEqual(start.classes, {"node", "command"})


class FlowLeadTests(SiteCase):
    def lead(self, files):
        return read_page(self.build(files), "flow.html").find("p", cls="lead")[0].text

    def test_a_site_of_only_commands_does_not_name_agents(self):
        self.assertTrue(self.lead(COMMANDS_ONLY_FILES).startswith("What calls what."))

    def test_a_site_of_only_skills_does_not_name_agents(self):
        self.assertTrue(self.lead(SKILLS_ONLY_FILES).startswith("What calls what."))

    def test_a_site_with_agents_says_who_calls_them(self):
        self.assertTrue(
            self.lead(MIXED_FILES).startswith("Which skill calls which agent."),
        )

    def test_the_filter_box_calls_the_commands_of_other_repositories_scripts(self):
        page = read_page(self.build(RICH_FILES), "flow.html")

        box = next(e for e in page.find("input") if "data-flow-q" in e.attrs)
        self.assertEqual(box.attrs["placeholder"], "Filter by name, script or file")


if __name__ == "__main__":
    unittest.main()
