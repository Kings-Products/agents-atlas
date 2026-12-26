import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

from agents_atlas.render import SiteOptions, build_site
from agents_atlas.render._wiki import load_guides
from helpers import MARKETPLACE, PLUGIN, agent, manifest, skill
from render.support import FULL_FILES, SiteCase, read_page

_LINK = re.compile(r"(?<!\\)\]\(([^)\s]*)\)")
_FENCE = re.compile(r"^(`{3,}).*?^\1$", re.MULTILINE | re.DOTALL)


HOSTILE_NAME = "a](x.md) <b>"
PACK_BODY = """
# Pack

## 1. Weigh

Call the `weigher` agent and see `label`.

## 2. Seal

Run `kit seal now`.

## Never

- [ ] Never pack wet beans.
- Never stop.
"""
WEIGHER_BODY = """
You weigh.

## Input

- [x] `BEANS`: what to weigh
- anything else

## Output

One weight in grams.

## Never

- Never round up.
"""
GRADER = """---
type: llm
---

Weighs the beans.

1. First it weighs.
2. Then it stops.

- # never a heading

PASS: a weight.
FAIL: no weight.
"""
EVERY_FILES = {
    "agents-atlas.yml": (
        "commands:\n  - prefix: kit\n    repository: acme/scripts\n"
        "    folders: {seal: Scripts/Seal}\n"
    ),
    MARKETPLACE: json.dumps(
        {
            "name": "depot",
            "description": "# All we pack",
            "owner": {"name": "Ada"},
            "plugins": [{"name": "kit", "source": "./kit"}],
        }
    ),
    "kit/.claude-plugin/plugin.json": manifest("kit"),
    "kit/commands/order.md": (
        "---\ndescription: Takes an order.\nargument-hint: '[drink]'\n"
        "allowed-tools: Bash(kit seal:*), Read\n---\n\nRun the `weigher` agent.\n"
    ),
    "kit/skills/pack/SKILL.md": skill(
        "pack", "'Packs. Use when the user says \"# pack *it*\".'", PACK_BODY
    ),
    "kit/skills/pack/guide.md": "Guide.\n",
    "kit/skills/label/SKILL.md": skill("label", "Labels a bag."),
    "kit/skills/ship/SKILL.md": skill("ship", "Ships.", "See `pack` and `weigher`.\n"),
    "kit/skills/odd/SKILL.md": skill(f"'{HOSTILE_NAME}'", "Is odd."),
    "kit/agents/weigher.md": agent(
        "weigher",
        "Weighs.",
        WEIGHER_BODY,
        "model: haiku\ntools: Read, mcp__claude_ai_Gmail__search_threads\n",
    ),
    "kit/evals/pack-first/prompt.md": "---\ndescription: It packs\n---\n\nPack.\n",
    "kit/evals/pack-first/graders/judged.md": GRADER,
    "kit/evals/pack-first/graders/said.md": "---\ntype: regex\npattern: 'a|b'\n---\n",
    "kit/evals/pack-first/graders/odd.md": "---\ntype: exotic\nlevel: 2\n---\n",
}

EXPECTED = (
    ("llms.txt", "> \\# All we pack"),
    ("llms.txt", "- [Home](index.md): Every plugin with its commands, skills and agents."),
    ("llms.txt", "- [a\\](x.md) \\<b>](skills/a-x.md-b.md): Skill. Is odd."),
    ("flow.md", "  - [Mentioned by 1](skills/label.md)"),
    ("flow.md", "  - Calls no agent or script"),
    (
        "flow.md",
        "  - Called by [order](commands/order.md) (command), [pack](skills/pack.md) (skill)",
    ),
    (
        "flow.md",
        "  - Files: [`guide.md`](https://github.com/acme/tools/blob/HEAD/kit/skills/pack/guide.md)",
    ),
    ("flow.md", "With no call, mention or script: [a\\](x.md) \\<b>](skills/a-x.md-b.md) (skill)."),
    ("commands/order.md", "After the name: `[drink]`"),
    ("commands/order.md", "## Tools it may use without asking\n\n- `Bash(kit seal:*)`\n- `Read`"),
    ("skills/pack.md", "## Ask for it like this\n\n- \\# pack \\*it\\*"),
    (
        "skills/pack.md",
        "- [weigher](../agents/weigher.md) (agent), model: haiku, in Step 1, Weigh: Weighs.",
    ),
    (
        "skills/pack.md",
        "- script `kit seal` of [acme/scripts](https://github.com/acme/scripts/tree/HEAD/Scripts/Seal), a script outside this repository",
    ),
    (
        "skills/pack.md",
        "| Email | Reads and writes email | [weigher](../agents/weigher.md) (agent) |",
    ),
    (
        "skills/pack.md",
        "folder [`Scripts/Seal`](https://github.com/acme/scripts/tree/HEAD/Scripts/Seal)\n  Run `kit seal now`.",
    ),
    ("skills/pack.md", "## What it never does\n\n- [ ] Never pack wet beans.\n- Never stop."),
    ("skills/pack.md", "## Files (1)\n\n- `skills/pack/`\n  - [`guide.md`]"),
    ("skills/pack.md", "1. First it weighs.\n2. Then it stops."),
    ("skills/pack.md", "- \\# never a heading\n\n**PASS** : a weight.\n\n**FAIL** : no weight."),
    (
        "skills/pack.md",
        "`exotic` check\n\n- `level: 2`\n\nThe final message matches a pattern\n\n`a|b`",
    ),
    ("skills/pack.md", "## Used by (1)\n\nMentioned by:\n\n- [ship](../skills/ship.md) (skill)"),
    ("agents/weigher.md", "Only mentioned by:\n\n- [ship](../skills/ship.md) (skill)"),
    (
        "agents/weigher.md",
        "Check the items that call it first: [order](../commands/order.md) (command), [pack](../skills/pack.md) (skill).",
    ),
    ("agents/weigher.md", "Then what mentions those items: [ship](../skills/ship.md) (skill)."),
    ("agents/weigher.md", "## What it receives\n\n- [x] `BEANS`: what to weigh\n- anything else"),
    ("agents/weigher.md", "## What it returns\n\nOne weight in grams."),
    ("agents/weigher.md", "- Email (Reads and writes email): `search_threads`"),
    ("plugins/kit.md", "  - Uses [weigher](../agents/weigher.md) (agent), script `kit seal` of"),
    (
        "plugins/kit.md",
        "## Agents (1)\n\n- [weigher](../agents/weigher.md): Weighs.\n  - Model: haiku. Called by [order]",
    ),
    (
        "plugins/kit.md",
        "## Permissions\n\nWhat its agents can reach, from the tools each one declares.\n\n| Service | What for | Agents |",
    ),
)


def copies(site: Path) -> list[Path]:
    return sorted([*site.rglob("*.md"), site / "llms.txt", site / "llms-full.txt"])


def links(text: str) -> list[str]:
    """The addresses of the links of a Markdown text, its code blocks aside."""
    return _LINK.findall(_FENCE.sub("", text))


def missing(site: Path) -> list[str]:
    """The relative links of the text files that lead nowhere."""
    return [
        f"{source.relative_to(site)}: {href}"
        for source in copies(site)
        for href in links(source.read_text(encoding="utf-8"))
        if "://" not in href and not (source.parent / unquote(href.partition("#")[0])).is_file()
    ]


def text_of(site: Path, path: str) -> str:
    return (site / path).read_text(encoding="utf-8")


class CopiesTests(SiteCase):
    def test_every_page_but_the_legend_has_a_copy_and_every_link_of_them_leads_somewhere(self):
        site = self.build(FULL_FILES)

        pages = {p.relative_to(site).with_suffix("") for p in site.rglob("*.html")}
        found = {p.relative_to(site).with_suffix("") for p in site.rglob("*.md")}
        self.assertEqual(pages - found, {Path("icons")})
        self.assertEqual(found - pages, set())
        self.assertEqual(missing(site), [])

    def test_llms_txt_names_the_site_and_lists_every_copy_under_its_plugin(self):
        site = self.build(FULL_FILES)

        index = text_of(site, "llms.txt")
        self.assertTrue(index.startswith("# shop\n\n[All pages in one file](llms-full.txt), "))
        self.assertIn("[GitHub repository](https://github.com/acme/tools).", index)
        self.assertIn("## cafe\n\n- [cafe](plugins/cafe.md): Coffee.\n", index)
        self.assertIn("- [taste](skills/taste.md): Skill. Tastes what was brewed.\n", index)
        listed = sorted(href for href in links(index) if href.endswith(".md"))
        written = sorted(p.relative_to(site).as_posix() for p in site.rglob("*.md"))
        self.assertEqual(listed, written)

    def test_the_description_of_the_marketplace_opens_llms_txt(self):
        files = {
            MARKETPLACE: json.dumps(
                {"name": "shop", "description": "All we <sell>.", "plugins": []}
            )
        }

        site = self.build(files)

        self.assertTrue(text_of(site, "llms.txt").startswith("# shop\n\n> All we \\<sell>.\n\n"))

    def test_llms_full_holds_the_pages_in_the_order_of_llms_txt(self):
        site = self.build(FULL_FILES)

        full = text_of(site, "llms-full.txt")
        order = [href for href in links(text_of(site, "llms.txt")) if href.endswith(".md")]
        titles = [text_of(site, path).split("\n", 1)[0] for path in order]
        found = re.findall(r"^# .*", _FENCE.sub("", full), re.MULTILINE)
        self.assertEqual(found, titles)
        self.assertIn("[taste](skills/taste.md)", full)

    def test_the_copies_say_what_the_pages_say(self):
        site = self.build(FULL_FILES)

        brew = text_of(site, "skills/cafe.brew.md")
        for said in (
            "- Plugin: [cafe](../plugins/cafe.md) (plugin)",
            "## Ask for it like this\n\n- make coffee",
            "- Step 1: Grind (calls [grinder](../agents/cafe.grinder.md) (agent))",
            "Claude calls a skill",
            "```\nMake me a coffee.\n```",
            "#### 1. Grind\n\nCall the [`grinder`](../agents/cafe.grinder.md) agent.",
        ):
            with self.subTest(said=said):
                self.assertIn(said, brew)

    def test_the_copy_of_flow_lists_the_relations_as_text(self):
        site = self.build(FULL_FILES)

        flow = text_of(site, "flow.md")

        self.assertIn(
            "- [brew](skills/cafe.brew.md) (skill)\n"
            "  - calls [grinder](agents/cafe.grinder.md) (agent) in step 1, Grind\n",
            flow,
        )

    def test_text_of_the_repository_cannot_break_the_page(self):
        hostile = "# H\n\n<img src=x onerror=y>\n\n```\nnever closed\n"
        files = {
            PLUGIN: manifest(description="'<b>bold</b> | [x](javascript:y)'"),
            "skills/brew/SKILL.md": skill(description='"# <i>Brews</i>"', body=hostile),
            "agents/grinder.md": agent(extra="tools: Read\n"),
        }

        site = self.build(files)

        for path in copies(site):
            with self.subTest(path=path.name):
                text = _FENCE.sub("", path.read_text(encoding="utf-8"))
                self.assertEqual(re.findall(r"(?<!\\)<", text), [])
                self.assertNotRegex(text, r"(?<!\\)\]\(javascript:")
        self.assertTrue(text_of(site, "skills/brew.md").endswith("```\nnever closed\n```\n"))

    def test_links_take_the_base_url(self):
        site = self.build(FULL_FILES, base_url="https://docs.test/atlas/")

        self.assertIn("(https://docs.test/atlas/skills/taste.md)", text_of(site, "llms.txt"))
        self.assertIn("(https://docs.test/atlas/plugins/cafe.md)", text_of(site, "skills/taste.md"))
        page = read_page(site, "skills/taste.html")
        [describedby] = page.find("link", rel="describedby")
        self.assertEqual(describedby.attrs["href"], "https://docs.test/atlas/llms.txt")

    def test_a_base_url_cannot_close_a_link(self):
        site = self.build(FULL_FILES, base_url="https://docs.test/a (b)")

        self.assertIn("(https://docs.test/a%20%28b%29/flow.md)", text_of(site, "llms.txt"))

    def test_the_same_input_gives_the_same_files(self):
        first = self.tree(self.build(FULL_FILES))

        second = self.tree(self.build(FULL_FILES))

        self.assertEqual(first, second)

    def test_guides_have_their_copies(self):
        wiki = self.tmp / "wiki"
        self.write(
            {
                "Home.md": "# Home\n\nThe start.\n\n## The rules\n\nText.\n",
                "Install.md": "Run [[Home]] and [it](Home#the-rules), ask [brew](taste).\n\n![d](d.png)\n",
            },
            wiki,
        )
        (wiki / "d.png").write_bytes(b"\x89PNG\r\n\x1a\nimage")
        model = self.read(FULL_FILES, repository="acme/tools")

        site = self.build_model(model, guides=load_guides(self.root, None, wiki))

        install = text_of(site, "guides/Install.md")
        self.assertIn("[Home](../guides/Home.md) and [it](../guides/Home.md)", install)
        self.assertIn("[brew](../skills/taste.md)", install)
        self.assertIn("![d](../guides/files/d.png)", install)
        self.assertIn("## Guides\n\n- [Guides](guides/index.md)", text_of(site, "llms.txt"))
        self.assertEqual(missing(site), [])

    def test_an_attached_page_is_in_the_copy_of_the_item_where_the_page_shows_it(self):
        wiki = self.tmp / "wiki"
        self.write(
            {
                "Cups.md": "# Cups *here*\n\n## Sizes\n\n[home](Home) [me](Cups#sizes)\n",
                "Home.md": "[cups](Cups#sizes)\n",
            },
            wiki,
        )
        self.write({"agents-atlas.yml": "guides: {path: unused, attach: {taste: Cups}}\n"})
        model = self.read(FULL_FILES)
        guides = load_guides(self.root, None, wiki, model.plugins)

        site = self.build_model(model, guides=guides)

        copy = text_of(site, "skills/taste.md")
        section = "## Cups here\n\n### Sizes\n\n[home](../guides/Home.md) [me](../skills/taste.md)"
        self.assertIn(section, copy)
        self.assertLess(copy.index(section), copy.index("## Instructions"))
        self.assertIn("[cups](../skills/taste.md)", text_of(site, "guides/Home.md"))
        self.assertIn("### Sizes", text_of(site, "llms-full.txt"))
        self.assertEqual(missing(site), [])

        site = self.build_model(model, guides=guides, llms=False)

        self.assertEqual(list(site.rglob("*.md")), [])


class EverySectionTests(SiteCase):
    def test_each_section_is_written_in_the_copy(self):
        site = self.build(EVERY_FILES)

        for path, lines in EXPECTED:
            with self.subTest(path=path, lines=lines):
                self.assertIn(lines, text_of(site, path))
        self.assertEqual(missing(site), [])

    def test_limits_and_inputs_with_no_list_are_written_as_paragraphs(self):
        body = (
            "## Input\n\n| Name |\n|---|\n| # beans |\n\n## Never\n\n| Rule |\n|---|\n| # stop |\n"
        )
        files = {PLUGIN: manifest(), "agents/grinder.md": agent(body=body)}

        site = self.build(files)

        copy = text_of(site, "agents/grinder.md")
        self.assertIn("## What it receives\n\n- \\# beans\n", copy)
        self.assertIn("## What it never does\n\n- \\# stop\n", copy)

    def test_an_agent_that_calls_nothing_says_so_on_flow(self):
        files = {
            PLUGIN: manifest(),
            "agents/grinder.md": agent(body="Ask the `taster` agent.\n"),
            "agents/taster.md": agent("taster"),
        }

        site = self.build(files)

        self.assertIn("(agent)\n  - Calls nothing\n  - only mentions", text_of(site, "flow.md"))

    def test_a_plugin_too_big_to_draw_says_so(self):
        with patch("agents_atlas.render._flow.MAX_LINES", 0):
            site = self.build(FULL_FILES)

        self.assertIn("Too big to draw so that it can be read", text_of(site, "flow.md"))

    def test_a_site_of_folders_names_only_what_it_has(self):
        site = self.build({".claude/skills/brew/SKILL.md": skill()})

        self.assertIn(
            "- [Home](index.md): Every skill folder with its skills.\n", text_of(site, "llms.txt")
        )

    def test_deep_emphasis_does_not_stop_the_build(self):
        deep = "*" * 2000 + "x" + "*" * 2000
        files = {PLUGIN: manifest(), "skills/brew/SKILL.md": skill(body=f"{deep}\n")}

        site = self.build(files)

        self.assertIn("x", text_of(site, "skills/brew.md"))
        self.assertTrue((site / "skills" / "brew.html").is_file())


class PagesTests(SiteCase):
    def test_every_page_points_at_its_text(self):
        site = self.build(FULL_FILES)

        page = read_page(site, "skills/taste.html")

        [describedby] = page.find("link", rel="describedby")
        [alternate] = page.find("link", rel="alternate")
        self.assertEqual(describedby.attrs["href"], "../llms.txt")
        self.assertEqual(
            (alternate.attrs["type"], alternate.attrs["href"]), ("text/markdown", "taste.md")
        )
        [line] = page.find("p", "ai-line")
        self.assertEqual(
            line.text, "Reading with an AI? This page as Markdown · All pages in one file"
        )
        self.assertIn("../llms-full.txt", page.hrefs())

    def test_the_legend_of_icons_has_no_copy_to_point_at(self):
        site = self.build(FULL_FILES)

        page = read_page(site, "icons.html")

        self.assertEqual(page.find("p", "ai-line"), [])
        self.assertEqual(page.find("link", rel="alternate"), [])
        self.assertEqual(len(page.find("link", rel="describedby")), 1)


class SwitchTests(SiteCase):
    def test_turned_off_the_site_has_no_trace_of_its_text(self):
        site = self.build(FULL_FILES, llms=False)

        self.assertEqual([p for p in copies(site) if p.exists()], [])
        self.assertFalse((site / "assets" / "llms.css").exists())
        for path, data in self.tree(site).items():
            if path.endswith(".html"):
                for trace in (b"llms", b'describedby" href', b"ai-line", b"text/markdown"):
                    self.assertNotIn(trace, data, path)

    def test_turning_it_off_removes_the_files_of_the_build_before(self):
        model = self.read(FULL_FILES, repository="acme/tools")
        site = self.build_model(model)

        build_site(model, site, SiteOptions(llms=False), self.root.name)

        self.assertEqual([p for p in copies(site) if p.exists()], [])


if __name__ == "__main__":
    unittest.main()
