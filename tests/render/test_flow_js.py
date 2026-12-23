import tempfile
import unittest
from pathlib import Path

from agents_atlas import read_repository
from agents_atlas.render import build_site
from helpers import MARKETPLACE, RepoCase, agent, manifest, marketplace, skill
from render.chrome import find_chrome, run_page

CHROME = find_chrome()
SKILLS, AGENTS = 12, 8
CONFIG = "commands: [{prefix: kit, repository: acme/scripts}]\n"


def dense() -> dict[str, str]:
    """Two plugins; in the first, every skill calls, mentions and runs enough to cross lines."""
    files = {
        "agents-atlas.yml": CONFIG,
        MARKETPLACE: marketplace(
            {"name": "lab", "source": "./lab"}, {"name": "bar", "source": "./bar"}
        ),
        "lab/.claude-plugin/plugin.json": manifest("lab"),
        "bar/.claude-plugin/plugin.json": manifest("bar"),
        "bar/skills/pour/SKILL.md": skill("pour"),
        "bar/agents/a-bartender-with-a-rather-long-hyphenated-name.md": agent(
            "a-bartender-with-a-rather-long-hyphenated-name"
        ),
    }
    for n in range(SKILLS):
        body = "".join(f"Call the `agent-{(n + k) % AGENTS}` agent.\n" for k in range(5))
        body += f"See `agent-{(n + 6) % AGENTS}` and `skill-{(n + 3) % SKILLS}`.\n"
        body += f"Run `kit tool{n % 4}`.\n"
        if n == 0:
            body += "See `bar:a-bartender-with-a-rather-long-hyphenated-name`.\n"
        files[f"lab/skills/skill-{n}/SKILL.md"] = skill(f"skill-{n}", body=body)
        files[f"lab/skills/skill-{n}/notes.md"] = "Notes.\n"
    for n in range(AGENTS):
        files[f"lab/agents/agent-{n}.md"] = agent(f"agent-{n}")
    return files


# Every line is clicked where the pointer would hit it, then opened from the keyboard.
LINES = """
document.querySelector('[data-mentions]').click();
const wires = [...document.querySelectorAll('.wires .wire')];
const card = () => document.querySelector('.wire-card');
const entries = () => card().querySelectorAll('.wire-who').length;
out.total = wires.length;
out.unreached = [];
out.keyboard = [];
for (const wire of wires) {
  const path = wire.querySelector('.hit');
  const length = path.getTotalLength();
  let reached = false;
  for (let i = 1; i < 40 && !reached; i++) {
    path.scrollIntoView({ block: 'center' });
    const at = path.getPointAtLength(length * i / 40).matrixTransform(path.getScreenCTM());
    if (at.y < 0 || at.y > innerHeight) window.scrollBy(0, at.y - innerHeight / 2);
    const now = path.getPointAtLength(length * i / 40).matrixTransform(path.getScreenCTM());
    const stack = document.elementsFromPoint(now.x, now.y);
    if (!stack[0] || !stack[0].closest('.wire') || !stack.some((e) => e.closest('.wire') === wire)) continue;
    stack[0].dispatchEvent(new MouseEvent('click',
      { bubbles: true, cancelable: true, detail: 1, clientX: now.x, clientY: now.y }));
    reached = !card().hidden && wire.classList.contains('on');
  }
  if (!reached) out.unreached.push(wire.getAttribute('aria-label'));
  card().querySelector('button')?.click();
  wire.focus();
  const focused = document.activeElement === wire;
  if (wire.tagName.toLowerCase() === 'a') {
    wire.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 0 }));
  } else {
    wire.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
  }
  if (!focused || card().hidden || entries() !== 1) out.keyboard.push(wire.getAttribute('aria-label'));
  document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
}
out.closed = card().hidden;
"""

TOOLS = """
const shown = (selector) => [...document.querySelectorAll(selector)]
  .filter((e) => e.getClientRects().length).length;
const overlaps = () => [...document.querySelectorAll('.fdraw')].reduce((count, draw) => {
  const boxes = [...draw.querySelectorAll('.fnode')].map((n) => n.getBoundingClientRect())
    .filter((r) => r.width);
  boxes.forEach((r, i) => boxes.slice(i + 1).forEach((s) => {
    if (Math.min(r.right, s.right) - Math.max(r.left, s.left) > 1
      && Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top) > 1) count++;
  }));
  return count;
}, 0);
out.mentionsHidden = shown('.wires .wire.mentions');
document.querySelector('[data-mentions]').click();
out.mentionsShown = shown('.wires .wire.mentions');
document.querySelector('[data-files]').click();
await wait(100);
out.open = document.querySelectorAll('.node-files[open]').length;
out.overlaps = overlaps();
const find = document.querySelector('[data-flow-q]');
find.value = 'agent-3'; find.dispatchEvent(new Event('input'));
out.filtered = [shown('.fnode.agent'), shown('[data-graph=bar]')];
out.overlapsFiltered = overlaps();
find.value = 'nothing at all'; find.dispatchEvent(new Event('input'));
out.empty = !document.querySelector('[data-flow-empty]').hidden;
out.said = document.querySelector('[data-flow-said]').textContent;
document.querySelector('[data-flow-clear]').click();
out.cleared = shown('.fnode.agent');
document.querySelector('[data-flow-plugin=bar]').click();
out.picked = [shown('[data-graph=lab]'), shown('[data-graph=bar]')];
document.querySelector('[data-flow-plugin=""]').click();
out.before = [shown('.fdraw'), shown('.flist')];
document.querySelector('[data-view=list]').click();
out.after = [shown('.fdraw'), shown('.flist')];
"""

ASIDE = """
const draw = () => document.querySelector('[data-graph=lab] .fdraw');
const aside = () => draw().querySelector('.fnode[data-aside]');
const clipped = () => [...document.querySelectorAll('.fnode')]
  .filter((n) => n.getClientRects().length && n.scrollHeight > n.clientHeight + 1)
  .map((n) => `${n.textContent.trim()} ${n.scrollHeight} ${n.clientHeight} ${n.offsetWidth}`);
const state = () => [aside().getClientRects().length, draw().offsetHeight];
out.start = state();
document.querySelector('[data-mentions]').click();
out.shown = state();
out.clipped = clipped();
document.querySelector('[data-mentions]').click();
out.back = state();
const find = document.querySelector('[data-flow-q]');
find.value = 'bartender'; find.dispatchEvent(new Event('input'));
out.filtered = aside().getClientRects().length;
"""

NARROW = """
const shown = (selector) => [...document.querySelectorAll(selector)]
  .filter((e) => e.getClientRects().length).length;
out.views = [shown('.fdraw'), shown('.flist')];
out.overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;
"""


@unittest.skipUnless(CHROME, "no Chrome on this machine")
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = RepoCase()
        case.setUp()
        cls.addClassCleanup(case.doCleanups)
        case.write(dense())
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name)
        build_site(read_repository(case.root, "acme/tools"), cls.site)

    def run_on(self, page: str, script: str, **options) -> dict:
        out = run_page(CHROME, self.site / page, script, **options)
        self.assertNotIn("error", out)
        return out

    def test_every_line_of_a_dense_drawing_is_reached_by_mouse_and_by_keyboard(self):
        for width in (1200, 1920):
            with self.subTest(width=width):
                out = self.run_on("flow.html", LINES, width=width, height=1200)

                self.assertGreater(out["total"], 80)
                self.assertEqual(out["unreached"], [])
                self.assertEqual(out["keyboard"], [])
                self.assertTrue(out["closed"])

    def test_the_tools_of_the_page_change_what_is_shown(self):
        out = self.run_on("flow.html", TOOLS, width=1440, height=1000)

        self.assertEqual(out["mentionsHidden"], 0)
        self.assertGreater(out["mentionsShown"], 0)
        self.assertEqual(out["open"], 2 * SKILLS)
        self.assertEqual((out["overlaps"], out["overlapsFiltered"]), (0, 0))
        self.assertEqual(out["filtered"][1], 0)
        self.assertTrue(out["empty"])
        self.assertEqual(out["said"], "Nothing in the drawing matches.")
        self.assertEqual(out["cleared"], AGENTS + 2)
        self.assertEqual(out["picked"], [0, 1])
        self.assertEqual(out["before"][0], 2)
        self.assertEqual(out["after"], [0, 2])

    def test_another_plugin_that_is_only_mentioned_comes_and_goes_with_the_mentions(self):
        out = self.run_on("flow.html", ASIDE, width=1200, height=900)

        self.assertEqual((out["start"][0], out["shown"][0], out["back"][0]), (0, 1, 0))
        self.assertGreaterEqual(out["shown"][1], out["start"][1])
        self.assertEqual(out["back"][1], out["start"][1])
        self.assertEqual(out["clipped"], [])
        self.assertEqual(out["filtered"], 0)

    def test_a_narrow_window_shows_the_list_without_scrolling_sideways(self):
        out = self.run_on("flow.html", NARROW, width=600, height=900)

        self.assertEqual(out["views"], [0, 2])
        self.assertEqual(out["overflow"], 0)


if __name__ == "__main__":
    unittest.main()
