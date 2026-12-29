import json

from agents_atlas.render._hook_flow import MAX_COLUMN
from helpers import PLUGIN, manifest, skill
from render.support import SiteCase, read_page


def files(value: dict, **extra: str) -> dict:
    return {PLUGIN: manifest(), "hooks/hooks.json": json.dumps({"hooks": value}), **extra}


def on(*commands: str) -> list[dict]:
    return [{"hooks": [{"type": "command", "command": c} for c in commands]}]


class HookFlowTests(SiteCase):
    def flow(self, repository: dict):
        return read_page(self.build(repository), "flow.html")

    def nodes(self, page, kind: str) -> int:
        return len(page.find("li", kind))

    def test_each_hook_goes_from_what_happens_to_what_it_runs(self):
        page = self.flow(files({"Stop": on("a.py"), "SessionStart": on("a.py")}))

        counted = [self.nodes(page, kind) for kind in ("moment", "hook", "script")]
        self.assertEqual(counted, [2, 2, 1])
        self.assertEqual(len(page.find("g", "wire")), 4)

    def test_a_hook_with_no_script_still_has_a_path(self):
        value = {"Stop": [{"hooks": [{"type": "prompt", "prompt": "Ask the grinder."}]}]}

        page = self.flow(files(value))

        self.assertIn("A prompt to a model", page.text())
        self.assertEqual(len(page.find("g", "wire")), 2)

    def test_hooks_have_a_block_of_their_own_beside_the_items(self):
        page = self.flow(files({"Stop": on("a.py")}, **{"skills/brew/SKILL.md": skill()}))

        self.assertIn("Hooks of demo", page.text())

    def test_the_same_name_in_two_folders_is_two_boxes(self):
        commands = [f'bash "${{CLAUDE_PLUGIN_ROOT}}/{name}/run.sh"' for name in "ab"]

        page = self.flow(files({"Stop": on(*commands)}))

        self.assertEqual(self.nodes(page, "script"), 2)

    def test_one_sentence_with_two_conditions_is_two_boxes(self):
        handlers = [{"type": "command", "command": c, "if": f"Bash({c})"} for c in "ab"]

        page = self.flow(files({"PreToolUse": [{"matcher": "Bash", "hooks": handlers}]}))

        self.assertEqual(self.nodes(page, "moment"), 2)

    def test_a_pattern_is_written_below_the_sentence(self):
        page = self.flow(files({"PreToolUse": [{"matcher": "mcp__.*", **on("a.py")[0]}]}))

        self.assertIn("matcher mcp__.*", page.text())

    def test_too_many_hooks_are_only_listed(self):
        commands = [f"s{number}.py" for number in range(MAX_COLUMN + 1)]

        page = self.flow(files({"Stop": on(*commands)}))

        self.assertIn("only listed", page.text())
        self.assertEqual(page.find("g", "wire"), [])
