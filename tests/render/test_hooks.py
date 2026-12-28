import json

from agents_atlas.render._hooks import hook_rows, matched, moment_phrase
from agents_atlas.render._links import PageLinks
from helpers import PLUGIN, manifest, skill
from render.support import SiteCase, html_problems, read_page, search_data

PAGE = "plugins/demo.html"
RUN = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/check.py"'


def files(*handlers: dict, event: str = "PreToolUse", matcher: str = "Bash", **extra) -> dict:
    """A plugin with hooks on one event."""
    value = {event: [{"matcher": matcher, "hooks": list(handlers)}]}
    return {
        PLUGIN: manifest(),
        "hooks/hooks.json": json.dumps({"hooks": value}),
        "hooks/check.py": "",
        **extra,
    }


def command(text: str = RUN, **extra) -> dict:
    return {"type": "command", "command": text, **extra}


class MatcherTests(SiteCase):
    def test_names_are_split(self):
        self.assertEqual(matched("PreToolUse", "Edit|Write, Read"), ["Edit", "Write", "Read"])

    def test_a_pattern_is_kept_whole(self):
        self.assertEqual(matched("PreToolUse", "mcp__.*|Read"), ["mcp__.*|Read"])

    def test_an_event_that_ignores_its_matcher_shows_none(self):
        self.assertEqual(matched("Stop", "Bash"), [])

    def test_the_sentence_names_the_tools(self):
        said = moment_phrase("PostToolUse", ["Edit", "Write"], "Edit|Write")

        self.assertEqual(said, "After Edit or Write runs")


class RowTests(SiteCase):
    def rows(self, value: dict) -> list:
        repository = {PLUGIN: manifest(), "hooks/hooks.json": json.dumps({"hooks": value})}
        ctx = self.context(repository)
        plugin = ctx.model.plugins[0]
        links = PageLinks(ctx.pages, PAGE)
        return hook_rows(ctx, links, plugin, ctx.hooks_of(plugin))

    def test_different_commands_with_conditions_stay_apart(self):
        handlers = [command("a", **{"if": "Bash(a)"}), command("b", **{"if": "Bash(b)"})]

        rows = self.rows({"PreToolUse": [{"hooks": handlers}]})

        self.assertEqual([row.run.text for row in rows], ["a", "b"])

    def test_equal_hooks_without_a_condition_stay_two(self):
        rows = self.rows({"Stop": [{"hooks": [command("a"), command("a")]}]})

        self.assertEqual(len(rows), 2)

    def test_equal_conditions_are_not_said_to_be_one_hook_each(self):
        handler = command("a", **{"if": "Bash(a)"})

        rows = self.rows({"PreToolUse": [{"hooks": [handler, handler]}]})

        self.assertEqual(rows[0].how, ["2 hooks"])

    def test_the_rows_of_an_event_are_together(self):
        stop = {"hooks": [command("a")]}
        start = {"hooks": [command("b")]}
        repository = {"Stop": [stop], "SessionStart": [start]}
        front = "hooks:\n  Stop:\n    - hooks:\n        - type: command\n          command: c\n"
        text = skill().replace("---\n\n", f"{front}---\n\n", 1)
        ctx = self.context(
            {
                PLUGIN: manifest(),
                "hooks/hooks.json": json.dumps({"hooks": repository}),
                "skills/brew/SKILL.md": text,
            }
        )
        plugin = ctx.model.plugins[0]

        rows = hook_rows(ctx, PageLinks(ctx.pages, PAGE), plugin, ctx.hooks_of(plugin))

        self.assertEqual([row.event for row in rows], ["Stop", "Stop", "SessionStart"])

    def test_two_that_read_the_same_are_told_apart(self):
        value = {
            "Stop": [
                {
                    "hooks": [
                        command('bash "${CLAUDE_PLUGIN_ROOT}/a/run.sh"'),
                        command('bash "${CLAUDE_PLUGIN_ROOT}/b/run.sh"'),
                        command(f"{'x' * 70} {'y' * 70}"),
                        command(f"{'x' * 70}z{'y' * 70}"),
                        {"type": "prompt", "prompt": "Check the first."},
                        {"type": "prompt", "prompt": "Check the second."},
                    ]
                }
            ]
        }

        texts = [row.run.text for row in self.rows(value)]

        self.assertEqual(len(set(texts)), 6, texts)

    def test_a_long_command_that_tells_two_apart_is_still_short(self):
        long = "bash gone.sh " + "--opt val " * 300

        rows = self.rows({"Stop": [{"hooks": [command(f"{long}1"), command("bash gone.sh 2")]}]})

        self.assertLess(max(len(row.run.text) for row in rows), 80)

    def test_a_site_of_hooks_alone_says_nothing_of_calls(self):
        site = self.build(files(command()))

        self.assertNotIn("Only mentions", read_page(site, "flow.html").text())
        self.assertNotIn("What calls what", (site / "llms.txt").read_text(encoding="utf-8"))


class PluginPageTests(SiteCase):
    def page(self, repository: dict):
        return read_page(self.build(repository), PAGE)

    def test_hooks_have_a_section_with_the_event_and_the_script(self):
        page = self.page(files(command()))

        self.assertIn("hooks", page.sections())
        text = page.text()
        self.assertIn("Before a tool runs PreToolUse Bash check.py", text)
        link = "https://github.com/acme/tools/blob/HEAD/hooks/check.py"
        self.assertIn(link, page.hrefs())

    def test_hooks_that_differ_only_in_their_condition_are_one_row(self):
        page = self.page(files(command(**{"if": "Bash(git *)"}), command(**{"if": "Bash(gt *)"})))

        self.assertIn("2 hooks, one for each condition", page.text())

    def test_the_text_of_a_hook_is_escaped(self):
        site = self.build(
            files(command("echo '<img src=x>'", statusMessage="<b>x</b>"), matcher="<i>")
        )

        html = (site / PAGE).read_text(encoding="utf-8")

        for tag in ("<img src=x>", "<b>x</b>", "<i>"):
            self.assertNotIn(tag, html)
        self.assertEqual(html_problems(html), [])

    def test_no_page_holds_the_value_of_a_header(self):
        handler = {"type": "http", "url": "https://example.test", "headers": {"A": "s3cret"}}

        site = self.build(files(handler))

        for name, content in self.tree(site).items():
            self.assertNotIn(b"s3cret", content, name)

    def test_the_hooks_of_a_skill_are_on_its_page_and_counted_in_the_plugin(self):
        front = "hooks:\n  Stop:\n    - hooks:\n        - type: command\n          command: a\n"
        text = skill().replace("---\n\n", f"{front}---\n\n", 1)

        site = self.build({PLUGIN: manifest(), "skills/brew/SKILL.md": text})

        self.assertIn("hooks", read_page(site, "skills/brew.html").sections())
        self.assertIn("Only while brew is active", read_page(site, PAGE).text())


class SiteTests(SiteCase):
    def test_home_counts_them(self):
        page = read_page(self.build(files(command())), "index.html")

        self.assertIn("1 hook", page.text())
        self.assertIn(f"{PAGE}#hooks", page.hrefs())

    def test_search_finds_an_event(self):
        entries = [e for e in search_data(self.build(files(command()))) if e["k"] == "hook"]

        self.assertEqual([(e["n"], e["u"]) for e in entries], [("PreToolUse", f"{PAGE}#hooks")])

    def test_the_markdown_copies_have_them(self):
        site = self.build(files(command()))

        for name in ("plugins/demo.md", "flow.md", "llms-full.txt"):
            self.assertIn("check.py", (site / name).read_text(encoding="utf-8"), name)

    def test_a_site_without_hooks_says_nothing_of_them(self):
        site = self.build({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})

        for name, content in self.tree(site).items():
            if name.endswith((".html", ".md", ".txt")):
                self.assertNotIn(b"hook", content.lower(), name)
