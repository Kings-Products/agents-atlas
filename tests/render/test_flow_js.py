import tempfile
import unittest
from pathlib import Path

from agents_atlas import read_repository
from agents_atlas.render import SiteOptions, build_site
from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill
from render.chrome import find_chrome, needs_chrome, run_page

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
        if n == 1:
            # A command as long as a box of the drawing takes in one line.
            body += "Run `kit git-prreview-all`.\n"
        files[f"lab/skills/skill-{n}/SKILL.md"] = skill(f"skill-{n}", body=body)
        files[f"lab/skills/skill-{n}/notes.md"] = "Notes.\n"
        # Names of several lengths, so that a narrower box wraps some of them once more.
        for length in (18, 21, 24, 27, 30):
            files[f"lab/skills/skill-{n}/{'r' * length}.md"] = "Notes.\n"
    for n in range(AGENTS):
        files[f"lab/agents/agent-{n}.md"] = agent(f"agent-{n}")
    return files


# Every line is clicked where the pointer would hit it, then opened from the keyboard.
LINES = """
document.querySelector('[data-mentions]').click();
const wires = [...document.querySelectorAll('.yf-wires .yf-wire')];
const card = () => document.querySelector('.yf-map-card');
const entries = () => card().querySelectorAll('.wire-who').length;
out.total = wires.length;
out.unreached = [];
out.keyboard = [];
for (const wire of wires) {
  const path = wire.querySelector('.yf-hit');
  const length = path.getTotalLength();
  let reached = false;
  for (let i = 1; i < 40 && !reached; i++) {
    path.scrollIntoView({ block: 'center' });
    const at = path.getPointAtLength(length * i / 40).matrixTransform(path.getScreenCTM());
    if (at.y < 0 || at.y > innerHeight) window.scrollBy(0, at.y - innerHeight / 2);
    const now = path.getPointAtLength(length * i / 40).matrixTransform(path.getScreenCTM());
    const stack = document.elementsFromPoint(now.x, now.y);
    if (!stack[0] || !stack[0].closest('.yf-wire') || !stack.some((e) => e.closest('.yf-wire') === wire)) continue;
    stack[0].dispatchEvent(new MouseEvent('click',
      { bubbles: true, cancelable: true, detail: 1, clientX: now.x, clientY: now.y }));
    reached = !card().hidden && wire.classList.contains('yf-on');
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
const overlaps = () => [...document.querySelectorAll('.yf-map-draw')].reduce((count, draw) => {
  const boxes = [...draw.querySelectorAll('.yf-node')].map((n) => n.getBoundingClientRect())
    .filter((r) => r.width);
  boxes.forEach((r, i) => boxes.slice(i + 1).forEach((s) => {
    if (Math.min(r.right, s.right) - Math.max(r.left, s.left) > 1
      && Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top) > 1) count++;
  }));
  return count;
}, 0);
out.mentionsHidden = shown('.yf-wires .yf-wire.yf-weak');
document.querySelector('[data-mentions]').click();
out.mentionsShown = shown('.yf-wires .yf-wire.yf-weak');
document.querySelector('[data-files]').click();
await wait(100);
out.open = document.querySelectorAll('.yf-files[open], .node-files[open]').length;
out.overlaps = overlaps();
const find = document.querySelector('[data-flow-q]');
find.value = 'agent-3'; find.dispatchEvent(new Event('input'));
out.filtered = [shown('.yf-node.agent'), shown('[data-graph=bar]')];
out.overlapsFiltered = overlaps();
find.value = 'nothing at all'; find.dispatchEvent(new Event('input'));
out.empty = !document.querySelector('[data-flow-empty]').hidden;
out.said = document.querySelector('[data-flow-said]').textContent;
document.querySelector('[data-flow-clear]').click();
out.cleared = shown('.yf-node.agent');
document.querySelector('[data-flow-plugin=bar]').click();
out.picked = [shown('[data-graph=lab]'), shown('[data-graph=bar]')];
document.querySelector('[data-flow-plugin=""]').click();
out.before = [shown('.yf-map-draw'), shown('.flist')];
document.querySelector('[data-view=list]').click();
out.after = [shown('.yf-map-draw'), shown('.flist')];
"""

ASIDE = """
const draw = () => document.querySelector('[data-graph=lab] .yf-map-draw');
const aside = () => draw().querySelector('.yf-node[data-aside]');
const clipped = () => [...document.querySelectorAll('.yf-node')]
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
out.views = [shown('.yf-map-draw'), shown('.flist')];
out.overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth;
"""


# Every drawn line starts and ends on the sides of the boxes it joins, its arrow at its end.
GEOMETRY = """
const ends = () => {
  const wrong = [];
  let count = 0;
  document.querySelectorAll('.yf-map-draw').forEach((draw) => {
    const box = (id) => draw.querySelector(`.yf-node[data-node="${id}"]`).getBoundingClientRect();
    draw.querySelectorAll('.yf-wire').forEach((wire) => {
      if (!wire.getClientRects().length) return;
      const path = wire.querySelector('.yf-ink');
      const at = (length) => path.getPointAtLength(length).matrixTransform(path.getScreenCTM());
      const points = [[at(0), box(wire.dataset.a)], [at(path.getTotalLength()), box(wire.dataset.b)]];
      count++;
      points.forEach(([p, r]) => {
        const side = Math.min(Math.abs(p.x - r.left), Math.abs(p.x - r.right));
        if (side > 6 || p.y < r.top || p.y > r.bottom) wrong.push(wire.getAttribute('aria-label'));
      });
      const tip = wire.querySelector('.yf-tip');
      if (tip) {
        const end = tip.getPointAtLength(tip.getTotalLength() / 2).matrixTransform(tip.getScreenCTM());
        const last = points[1][0];
        if (Math.hypot(end.x - last.x, end.y - last.y) > 1.5) wrong.push(`tip ${wire.getAttribute('aria-label')}`);
      }
    });
  });
  return [count, wrong.slice(0, 5)];
};
const overlaps = () => [...document.querySelectorAll('.yf-map-draw')].reduce((count, draw) => {
  const boxes = [...draw.querySelectorAll('.yf-node')].map((n) => n.getBoundingClientRect())
    .filter((r) => r.width);
  boxes.forEach((r, i) => boxes.slice(i + 1).forEach((s) => {
    if (Math.min(r.right, s.right) - Math.max(r.left, s.left) > 1
      && Math.min(r.bottom, s.bottom) - Math.max(r.top, s.top) > 1) count++;
  }));
  return count;
}, 0);
const shown = (selector) => [...document.querySelectorAll(selector)]
  .filter((e) => e.getClientRects().length).length;
const type = (text) => {
  const find = document.querySelector('[data-flow-q]');
  find.value = text; find.dispatchEvent(new Event('input'));
};
const press = (selector) => document.querySelector(selector).click();
"""

MOVES = (
    GEOMETRY
    + """
out.start = ends();
const headed = () => [...document.querySelectorAll('.yf-mcol')].filter((c) => !c.hidden).every((column) => {
  const label = column.querySelector('.yf-mcol-title').getBoundingClientRect().bottom;
  return [...column.querySelectorAll('.yf-node')].every((n) => n.hidden || n.getBoundingClientRect().top >= label - 1);
});
document.querySelector('[data-graph=lab] .yf-files summary').click();
await wait(100);
out.one = [overlaps(), ...ends()];
out.headed = headed();
const open = document.querySelector('.yf-files[open]').closest('.yf-node');
out.spill = open.scrollHeight - open.clientHeight;
press('[data-files]');
await wait(100);
out.all = [overlaps(), ...ends()];
document.querySelector('main').style.maxWidth = '960px';
window.resized();
await wait(100);
out.watched = window.watched;
out.narrowed = [overlaps(), ...ends()];
out.width = document.querySelector('.yf-map-draw').offsetWidth;
press('[data-files]');
type('agent-3');
await wait(100);
out.filtered = ends();
const kept = () => [shown('[data-graph=lab] .yf-node.skill'), shown('[data-graph=lab] .yf-node.agent')];
out.kept = kept();
type('\u00c1gent-3');
out.accented = kept();
type('skill-7');
out.called = kept();
"""
)

LIST = (
    GEOMETRY
    + """
press('[data-view=list]');
type('agent-3');
const why = () => [...document.querySelectorAll('.why')].filter((e) => e.getClientRects().length)
  .map((e) => e.textContent);
out.rows = [shown('[data-graph=lab] .lrow'), shown('[data-graph=bar]')];
out.why = why();
press('[data-mentions]');
out.withMentions = [shown('[data-graph=lab] .lrow'), why().length];
type('nothing at all');
out.empty = [shown('[data-flow-empty]'), shown('.lrow')];
press('[data-flow-clear]');
out.cleared = [shown('.lrow'), document.querySelector('[data-flow-q]').value];
out.address = location.hash;
"""
)

CARD = (
    GEOMETRY
    + """
const card = () => document.querySelector('.yf-map-card');
/* the card is only there once a line was opened */
const closed = () => !card() || card().hidden;
const wire = document.querySelector('.yf-wires a.yf-wire:not(.yf-weak)');
out.roles = [wire.getAttribute('role'), wire.getAttribute('aria-haspopup')];
let prevented = null;
addEventListener('click', (e) => { prevented = e.defaultPrevented; e.preventDefault(); });
const click = (options) => wire.dispatchEvent(new MouseEvent('click',
  { bubbles: true, cancelable: true, ...options }));
click({ metaKey: true });
out.modified = [prevented, closed()];
click({ ctrlKey: true });
out.control = closed();
wire.focus();
wire.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', bubbles: true, cancelable: true }));
out.space = [closed(), document.activeElement === card().querySelector('button')];
card().querySelector('button').click();
out.button = [closed(), document.activeElement === wire];
click({});
out.copies = [...card().querySelectorAll('[id]')].length;
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
out.escape = [closed(), document.activeElement === wire];
click({});
document.querySelector('h1').click();
out.outside = closed();
click({});
type('skill');
out.filtering = closed();
type('');
/* a point where several lines cross lists every one of them */
press('[data-mentions]');
out.crossing = null;
for (const path of document.querySelectorAll('.yf-wires .yf-wire .yf-hit')) {
  if (out.crossing) break;
  path.scrollIntoView({ block: 'center' });
  for (let i = 1; i < 40 && !out.crossing; i++) {
    const p = path.getPointAtLength(path.getTotalLength() * i / 40).matrixTransform(path.getScreenCTM());
    const found = new Set(document.elementsFromPoint(p.x, p.y).map((e) => e.closest('.yf-wire')).filter(Boolean));
    if (found.size < 3) continue;
    path.dispatchEvent(new MouseEvent('click',
      { bubbles: true, cancelable: true, detail: 1, clientX: p.x, clientY: p.y }));
    out.crossing = [found.size, card().querySelectorAll('.wire-who').length];
  }
}
press('[data-mentions]');
/* a node under the pointer shows its mentions too */
const node = document.querySelector('[data-graph=lab] .yf-node.skill');
out.quiet = shown('.yf-wires .yf-wire.yf-weak');
node.dispatchEvent(new PointerEvent('pointerover', { bubbles: true, pointerType: 'mouse' }));
out.hovered = shown('.yf-wires .yf-wire.yf-weak');
"""
)

STATE = (
    GEOMETRY
    + """
const value = (selector) => document.querySelector(selector)?.value;
const pressed = (selector) => document.querySelector(selector)?.getAttribute('aria-pressed');
const read = () => ({
  q: value('[data-flow-q]'), plugin: value('[data-flow-select]'), list: pressed('[data-view=list]'),
  mentions: pressed('[data-mentions]'), graphs: shown('[data-graph]'),
});
out.loaded = read();
out.injected = document.querySelectorAll('img, b').length;
press('[data-flow-clear]');
const select = document.querySelector('[data-flow-select]');
if (select) { select.value = 'p07'; select.dispatchEvent(new Event('change')); }
type('a b&c');
out.address = location.hash;
out.picked = read();
location.hash = 'plugin=p02';
await wait(100);
out.changed = read();
press('[data-flow-clear]');
out.cleared = read();
"""
)

GAP = """
const note = document.querySelector('.note').getBoundingClientRect();
out.gap = document.querySelector('.fgroups').getBoundingClientRect().top - note.bottom;
"""

WITHOUT_REPOSITORY = """
const wire = document.querySelector('.yf-wires g.yf-wire');
out.attributes = [wire.getAttribute('role'), wire.getAttribute('tabindex')];
wire.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
out.open = !document.querySelector('.yf-map-card').hidden;
"""


def crowd() -> dict[str, str]:
    """More plugins than fit as buttons."""
    names = [f"p{n:02}" for n in range(14)]
    files = {MARKETPLACE: marketplace(*({"name": n, "source": f"./{n}"} for n in names))}
    for name in names:
        files[f"{name}/.claude-plugin/plugin.json"] = manifest(name)
        files[f"{name}/agents/{name}-helper.md"] = agent(f"{name}-helper")
        files[f"{name}/skills/{name}-go/SKILL.md"] = skill(
            f"{name}-go", body=f"See `{name}-helper`.\n"
        )
    return files


def built(case: type[unittest.TestCase], files: dict[str, str], repository: str | None) -> Path:
    source = RepoCase()
    source.setUp()
    case.addClassCleanup(source.doCleanups)
    source.write(files)
    tmp = tempfile.TemporaryDirectory()
    case.addClassCleanup(tmp.cleanup)
    build_site(read_repository(source.root, repository), Path(tmp.name))
    return Path(tmp.name)


def many_skills() -> dict[str, str]:
    return {f"skills/s{n}/SKILL.md": skill(f"s{n}") for n in range(61)}


# Headless Chrome draws one frame, so a change of size is never observed: the test reports it.
OBSERVER = """window.ResizeObserver = class {
  constructor(callback) { window.resized = callback; }
  observe(node) { window.watched = node.tagName; }
};"""


@needs_chrome
class StateBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.crowd = built(cls, crowd(), "acme/tools")
        cls.bare = built(cls, dense(), None)

    def run_on(self, site: Path, script: str, **options) -> dict:
        out = run_page(CHROME, site / "flow.html", script, **options)
        self.assertNotIn("error", out)
        return out

    def test_the_address_brings_the_choices_back(self):
        out = self.run_on(
            self.crowd,
            STATE,
            first_script="history.replaceState(null, '', '#q=p03&plugin=p03&view=list&mentions=0')",
            width=1440,
        )

        self.assertEqual(
            out["loaded"],
            {"q": "p03", "plugin": "p03", "list": "true", "mentions": "false", "graphs": 1},
        )
        self.assertEqual(out["address"], "#q=a+b%26c&plugin=p07&view=list&mentions=0")
        self.assertEqual(out["picked"]["plugin"], "p07")
        self.assertEqual((out["cleared"]["plugin"], out["cleared"]["graphs"]), ("", 14))
        self.assertEqual(
            out["changed"],
            {"q": "", "plugin": "p02", "list": "false", "mentions": "true", "graphs": 1},
        )

    def test_a_hostile_address_changes_nothing(self):
        address = "#q=%3Cimg%20src%3Dx%3E&plugin=%22%5D%5B&view=__proto__&mentions=%&q2=%E0%A4"
        out = self.run_on(
            self.crowd, STATE, first_script=f"history.replaceState(null, '', '{address}')"
        )

        self.assertEqual(out["injected"], 0)
        self.assertEqual(
            out["loaded"],
            {"q": "<img src=x>", "plugin": "", "list": "false", "mentions": "true", "graphs": 0},
        )

    def test_an_address_naming_no_plugin_shows_every_plugin(self):
        out = self.run_on(
            self.crowd, STATE, first_script="history.replaceState(null, '', '#plugin=nothing')"
        )

        self.assertEqual((out["loaded"]["plugin"], out["loaded"]["graphs"]), ("", 14))

    def test_the_filter_from_the_address_is_cut_short(self):
        out = self.run_on(
            self.crowd, STATE, first_script=f"history.replaceState(null, '', '#q={'a' * 300}')"
        )

        self.assertEqual(out["loaded"]["q"], "a" * 200)

    def test_a_note_keeps_its_distance_from_the_blocks(self):
        out = self.run_on(self.crowd, GAP)

        self.assertGreaterEqual(out["gap"], 12)

    def test_the_address_shows_the_mentions_of_a_page_that_starts_without_them(self):
        pressed = (
            "out.pressed = document.querySelector('[data-mentions]').getAttribute('aria-pressed');"
        )
        for site, asked, expected in (
            (self.bare, "1", "true"),
            (self.bare, "constructor", "false"),
            (self.bare, "2", "false"),
            (self.crowd, "constructor", "true"),
            (self.crowd, "2", "true"),
        ):
            with self.subTest(asked=asked, starts=site is self.crowd):
                address = f"history.replaceState(null, '', '#mentions={asked}')"

                out = self.run_on(site, pressed, first_script=address)

                self.assertEqual(out["pressed"], expected)

    def test_without_a_repository_the_script_makes_the_lines_buttons(self):
        out = self.run_on(self.bare, WITHOUT_REPOSITORY, width=1440)

        self.assertEqual(out["attributes"], ["button", "0"])
        self.assertTrue(out["open"])


# The narrowest windows that draw: every column in view, names whole, lines on their boxes.
FITS = (
    GEOMETRY
    + """
const state = () => ({
  sideways: [...document.querySelectorAll('.yf-map-scroll')].filter((s) => s.scrollWidth > s.clientWidth + 1).length,
  outside: [...document.querySelectorAll('.yf-node, .yf-mcol-title')].filter((n) => {
    if (!n.getClientRects().length) return false;
    const r = n.getBoundingClientRect(), all = n.closest('.yf-map-scroll').getBoundingClientRect();
    return r.left < all.left - 1 || r.right > all.right + 1 || n.scrollWidth > n.clientWidth + 1;
  }).map((n) => n.textContent.trim()).slice(0, 5),
  spilled: [...document.querySelectorAll('.yf-node')]
    .filter((n) => n.getClientRects().length && n.scrollHeight > n.clientHeight + 1)
    .map((n) => n.textContent.trim()).slice(0, 5),
  overlaps: overlaps(),
  ends: ends(),
  lines: [...document.querySelectorAll('.yf-wires .yf-hit')].filter((p) => p.getClientRects().length)
    .filter((p) => {
      const box = p.getBoundingClientRect(), all = p.closest('.yf-map-scroll').getBoundingClientRect();
      return box.left < all.left - 1 || box.right > all.right + 1;
    }).length,
});
out.width = document.querySelector('.yf-map-draw').clientWidth;
out.states = [state()];
press('[data-mentions]');
out.states.push(state());
press('[data-files]');
await wait(100);
out.states.push(state());
press('[data-mentions]');
out.states.push(state());
"""
)


# A drawing just too narrow to be laid out as usual, next to the narrowest one that is. Were its
# boxes wider, or the page shorter, a scrollbar could flip between the two without end.
CROSSING = (
    GEOMETRY
    + """
const rooms = document.querySelectorAll('.yf-map-scroll');
const measure = async (width) => {
  rooms.forEach((room) => { room.style.width = `${width}px`; });
  window.resized();
  document.querySelector('main').style.paddingRight = `${width % 7}px`;
  window.resized();
  await wait(100);
  return {
    boxes: [...document.querySelectorAll('.yf-mcol')].map((c) => c.getBoundingClientRect().width),
    heights: [...document.querySelectorAll('.yf-map-draw')].map((d) => d.offsetHeight),
  };
};
press('[data-files]');
press('[data-mentions]');
const usual = await measure(900), narrow = await measure(899);
out.columns = usual.boxes.length;
out.wider = narrow.boxes.filter((w, i) => w > usual.boxes[i] + 0.5).length;
out.shorter = narrow.heights.filter((h, i) => h < usual.heights[i] - 0.5).length;
out.gutter = getComputedStyle(document.documentElement).scrollbarGutter;
"""
)

# Far narrower than any window gives: the lines inside a column still do not leave the drawing.
SQUEEZED = (
    GEOMETRY
    + """
document.querySelectorAll('.yf-map-scroll').forEach((room) => { room.style.width = '600px'; });
const paths = [...document.querySelectorAll('.yf-wires .yf-wire .yf-ink')].filter((p) => p.getClientRects().length);
out.lines = paths.length;
out.outside = paths.filter((path) => {
  const line = path.getBoundingClientRect(), draw = path.closest('.yf-map-draw').getBoundingClientRect();
  return line.left < draw.left - 0.5 || line.right > draw.right + 0.5;
}).length;
document.documentElement.classList.remove('js');
out.withoutScript = [shown('.yf-map-draw'), shown('.flist') > 0];
"""
)

# Only a change of width places the boxes again: a height that changes must not.
SAME_WIDTH = """
const graph = document.querySelector('[data-graph]');
graph.hidden = true;
window.resized();
await wait(100);
out.same = graph.hidden;
document.querySelector('main').style.maxWidth = '960px';
window.resized();
await wait(100);
out.changed = graph.hidden;
"""

ANCHOR = (
    GEOMETRY
    + """
location.hash = 'map';
await wait(100);
press('[data-view=drawing]');
out.pressed = location.hash;
press('[data-mentions]');
out.chosen = location.hash;
location.hash = 'map';
await wait(100);
out.followed = [location.hash, document.querySelector('[data-mentions]').getAttribute('aria-pressed')];
"""
)


def fan() -> dict[str, str]:
    """Two columns, with mentions from one end of each to the other."""
    files = {PLUGIN: manifest("solo")}
    for n in range(12):
        far = 11 - n
        files[f"skills/s-{n}/SKILL.md"] = skill(f"s-{n}", body=f"See `s-{far}`.\n")
        files[f"agents/a-{n}.md"] = agent(f"a-{n}", body=f"See `a-{far}`.\n")
    return files


@needs_chrome
class NarrowBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dense = built(cls, dense(), "acme/tools")
        cls.fan = built(cls, fan(), "acme/tools")

    def run_on(self, page: Path, script: str, **options) -> dict:
        out = run_page(CHROME, page, script, before_site_script=OBSERVER, **options)
        self.assertNotIn("error", out)
        return out

    def test_a_narrower_drawing_is_never_shorter_than_the_usual_one(self):
        out = self.run_on(self.dense / "flow.html", CROSSING, width=1280, height=720)

        self.assertGreater(out["columns"], 2)
        self.assertEqual((out["wider"], out["shorter"]), (0, 0))
        self.assertEqual(out["gutter"], "stable")

    def test_a_squeezed_drawing_keeps_its_lines_and_needs_the_script(self):
        out = self.run_on(self.fan / "flow.html", SQUEEZED, width=1280)

        self.assertGreater(out["lines"], 15)
        self.assertEqual(out["outside"], 0)
        self.assertEqual(out["withoutScript"], [0, True])

    def test_boxes_are_placed_again_only_for_another_width(self):
        out = self.run_on(self.dense / "flow.html", SAME_WIDTH, width=1440)

        self.assertEqual((out["same"], out["changed"]), (True, False))

    def test_an_anchor_of_a_plugin_page_is_neither_removed_nor_read_as_a_filter(self):
        out = self.run_on(self.dense / "plugins/lab.html", ANCHOR, width=1440)

        self.assertEqual(out["pressed"], "#map")
        self.assertEqual(out["chosen"], "#mentions=1")
        self.assertEqual(out["followed"], ["#map", "true"])


def quiet() -> dict[str, str]:
    """Plugins with mentions and no call, and items with no link: two among mentions, one alone."""
    return {
        MARKETPLACE: marketplace(
            {"name": "lab", "source": "./lab"},
            {"name": "calm", "source": "./calm"},
            {"name": "far", "source": "./far"},
            {"name": "big", "source": "./big"},
        ),
        "lab/.claude-plugin/plugin.json": manifest("lab"),
        "lab/skills/brew/SKILL.md": skill("brew", body="See `taste` and `far:roaster`.\n"),
        "lab/skills/taste/SKILL.md": skill("taste"),
        "lab/skills/idle/SKILL.md": skill("idle"),
        "lab/skills/idle/steam.md": "Notes.\n",
        "lab/agents/sleeper.md": agent("sleeper"),
        "calm/.claude-plugin/plugin.json": manifest("calm"),
        "calm/agents/napper.md": agent("napper"),
        "far/.claude-plugin/plugin.json": manifest("far"),
        "far/agents/roaster.md": agent("roaster"),
        "big/.claude-plugin/plugin.json": manifest("big"),
        **{f"big/agents/big-{n}.md": agent(f"big-{n}") for n in range(6)},
    }


ROWS = (
    GEOMETRY
    + """
const view = () => [
  [...document.querySelectorAll('.calls-none')].filter((e) => e.getClientRects().length).length,
  shown('.flist'), shown('.yf-map-draw'),
];
out.drawing = view();
press('[data-view=list]');
out.withMentions = view();
press('[data-mentions]');
out.without = view();
document.documentElement.classList.remove('js');
out.noScript = view()[0];
"""
)

START = (
    GEOMETRY
    + """
const state = () => [
  document.querySelector('[data-mentions]').getAttribute('aria-pressed'),
  shown('.yf-wires .yf-wire.yf-weak'), shown('[data-graph=lab] .yf-node[data-aside]'),
];
out.start = state();
out.ends = ends();
out.address = location.hash;
press('[data-mentions]');
out.off = state();
out.chosen = location.hash;
press('[data-mentions]');
out.on = state();
out.back = location.hash;
"""
)

LONE = (
    GEOMETRY
    + """
press('[data-view=list]');
const folds = () => [...document.querySelectorAll('.lone details')].map((d) => d.open);
const names = () => [...document.querySelectorAll('.lone li')]
  .filter((e) => e.checkVisibility()).map((e) => e.textContent.trim());
const count = () => [...document.querySelectorAll('.lone [data-count]')].map((e) => e.textContent);
const state = () => ({
  folds: folds(), names: names(), count: count(), shownFolds: shown('.lone'), graphs: shown('[data-graph]'),
});
const click = (i) => document.querySelectorAll('.lone summary')[i].click();
out.start = state();
type('steam');
out.file = state();
press('[data-mentions]');
out.toggled = state();
press('[data-mentions]');
type('brew');
out.row = state();
type('big-3');
out.closedFold = state();
type('nothing at all');
out.empty = [shown('[data-flow-empty]'), shown('.lone')];
type('');
out.cleared = state();
type('idle');
click(0);
press('[data-mentions]');
out.shut = folds();
type('idl');
out.typed = folds();
click(0);
type('');
out.keptShut = folds();
click(2);
type('big-2');
type('');
out.keptOpen = folds();
"""
)


@needs_chrome
class QuietBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = built(cls, quiet(), "acme/tools")

    def run_on(self, script: str, **options) -> dict:
        out = run_page(CHROME, self.site / "flow.html", script, **options)
        self.assertNotIn("error", out)
        return out

    def test_mentions_that_start_shown_can_be_turned_off_and_back(self):
        out = self.run_on(START, width=1440, height=900)

        self.assertEqual(out["start"], ["true", 2, 1])
        self.assertEqual(out["ends"], [2, []])
        self.assertEqual(out["address"], "")
        self.assertEqual((out["off"], out["chosen"]), (["false", 0, 0], "#mentions=0"))
        self.assertEqual((out["on"], out["back"]), (["true", 2, 1], ""))

    def test_a_row_drops_the_sentence_while_its_mentions_are_shown(self):
        out = self.run_on(ROWS, width=1440, height=900)

        # The drawing view lists only the two plugins that have no line.
        self.assertEqual(out["drawing"], [0, 3, 1])
        self.assertEqual(out["withMentions"], [0, 4, 0])
        self.assertEqual(out["without"], [1, 4, 0])
        self.assertEqual(out["noScript"], 0)

    def test_the_filter_finds_and_opens_the_items_with_no_link(self):
        out = self.run_on(LONE, width=1440, height=900)

        start = {
            "folds": [True, True, False],
            "names": ["idle", "sleeper", "napper"],
            "count": ["2", "1", "6"],
            "shownFolds": 3,
            "graphs": 4,
        }
        self.assertEqual(out["start"], start)
        self.assertEqual(out["file"]["names"], ["idle"])
        self.assertEqual((out["file"]["shownFolds"], out["file"]["graphs"]), (1, 1))
        self.assertEqual(out["file"]["count"][0], "1")
        self.assertEqual(out["toggled"], out["file"])
        self.assertEqual(out["row"]["shownFolds"], 0)
        self.assertEqual(out["closedFold"]["names"], ["big-3"])
        self.assertEqual(out["closedFold"]["folds"], [True, True, True])
        self.assertEqual(out["empty"], [1, 0])
        self.assertEqual(out["cleared"], start)

    def test_a_fold_the_person_closed_or_opened_stays_so(self):
        out = self.run_on(LONE, width=1440, height=900)

        # Toggling the mentions does not open it again, a new filter does.
        self.assertEqual((out["shut"][0], out["typed"][0]), (False, True))
        # Closed, opened and closed by the last click before the filter was cleared.
        self.assertEqual(out["keptShut"], [False, True, False])
        self.assertEqual(out["keptOpen"], [False, True, True])


@needs_chrome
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
        # The plugin with no line has no box, so only the agent of its that is mentioned is drawn.
        self.assertEqual(out["cleared"], AGENTS + 1)
        self.assertEqual(out["picked"], [0, 1])
        self.assertEqual(out["before"], [1, 1])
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

    def test_the_whole_drawing_fits_the_narrowest_windows_that_draw(self):
        for width in (1101, 1200, 1280):
            with self.subTest(width=width):
                out = self.run_on("flow.html", FITS, width=width, height=1000)

                self.assertGreater(out["width"], 600)
                for state in out["states"]:
                    count, wrong = state.pop("ends")
                    self.assertGreater(count, 30)
                    self.assertEqual(wrong, [])
                    self.assertEqual(
                        state,
                        {"sideways": 0, "outside": [], "spilled": [], "overlaps": 0, "lines": 0},
                    )

    def test_lines_stay_on_their_boxes_when_boxes_move(self):
        out = self.run_on("flow.html", MOVES, before_site_script=OBSERVER, width=1920, height=1000)

        self.assertEqual(out["watched"], "MAIN")

        overlapping, count, wrong = out["one"]
        self.assertEqual((overlapping, wrong), (0, []))
        self.assertTrue(out["headed"])
        # The box of the open list grew to hold it.
        self.assertLessEqual(out["spill"], 1)
        for moment in ("start", "filtered"):
            count, wrong = out[moment]
            self.assertGreater(count, 8, moment)
            self.assertEqual(wrong, [], moment)
        for moment in ("all", "narrowed"):
            overlapping, count, wrong = out[moment]
            self.assertEqual((overlapping, wrong), (0, []), moment)
            self.assertGreater(count, 50, moment)
        self.assertLess(out["width"], 960)
        # The nine skills that call agent-3 stay with it.
        self.assertEqual(out["kept"], [9, 1])
        self.assertEqual(out["accented"], [9, 1])
        # And the five agents that skill-7 calls stay with it.
        self.assertEqual(out["called"], [1, 5])

    def test_the_list_is_filtered_and_says_why_a_row_stays(self):
        out = self.run_on("flow.html", LIST, width=1440, height=900)

        # Nine callers, one skill that only mentions it and the agent itself.
        self.assertEqual(out["rows"], [11, 0])
        self.assertEqual(out["why"], ["Matches agent-3, which it only mentions"])
        self.assertEqual(out["withMentions"], [11, 0])
        self.assertEqual(out["empty"], [1, 0])
        # The skill of the other plugin has no link: it is in the fold, not in a row.
        self.assertEqual(out["cleared"], [SKILLS + AGENTS + 1, ""])
        self.assertEqual(out["address"], "#view=list&mentions=1")

    def test_the_card_of_a_line(self):
        out = self.run_on("flow.html", CARD, width=1440, height=900)

        self.assertEqual(out["roles"], ["button", "dialog"])
        self.assertEqual(out["modified"], [False, True])
        self.assertTrue(out["control"])
        self.assertEqual(out["space"], [False, True])
        self.assertEqual(out["button"], [True, True])
        self.assertEqual(out["copies"], 0)
        self.assertEqual(out["escape"], [True, True])
        self.assertTrue(out["outside"])
        self.assertTrue(out["filtering"])
        self.assertGreaterEqual(out["crossing"][0], 3)
        self.assertEqual(out["crossing"][0], out["crossing"][1])
        self.assertEqual(out["quiet"], 0)
        self.assertGreater(out["hovered"], 0)

    def test_a_drawing_that_is_only_listed_shows_the_list(self):
        site = built(type(self), {PLUGIN: manifest("solo"), **many_skills()}, "acme/tools")

        out = run_page(CHROME, site / "flow.html", NARROW, width=1440)

        self.assertEqual(out["views"], [0, 1])

    def test_without_javascript_the_list_and_the_mentions_are_there(self):
        script = """
document.documentElement.classList.remove('js');
const shown = (selector) => [...document.querySelectorAll(selector)]
  .filter((e) => e.getClientRects().length).length;
out.shown = [shown('.flist'), shown('.lm'), shown('.lrow'), shown('.js-only')];
"""
        out = self.run_on("flow.html", script, width=1440)

        flists, mentions, rows, tools = out["shown"]
        self.assertEqual((flists, rows, tools), (2, SKILLS + AGENTS + 1, 0))
        self.assertGreater(mentions, 0)


if __name__ == "__main__":
    unittest.main()


# What the theme of the drawings and the sheet of a hosted page change, as the browser computes it.
THEME = """
const style = (selector) => getComputedStyle(document.querySelector(selector));
const probe = document.body.appendChild(document.createElement('span'));
probe.style.color = 'var(--agent)';
out.agent = [style('.yf-node.agent .yf-ref').color, getComputedStyle(probe).color];
out.frame = style('.yf-map').borderTopWidth;
out.moment = style('.yf-node.moment').overflow;
out.map = document.querySelector('.yf-map').clientWidth;
out.min = style('.yf-map-draw').minWidth;
"""


@needs_chrome
class DrawingThemeTests(RepoCase):
    def setUp(self):
        super().setUp()
        hooks = '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "a.py"}]}]}}'
        self.write(dense() | {"lab/hooks/hooks.json": hooks})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.site = Path(tmp.name).resolve()

    def themed(self, width: int) -> dict:
        out = run_page(CHROME, self.site / "flow.html", THEME, width=width)
        self.assertNotIn("error", out)
        return out

    def test_the_drawing_takes_the_look_of_the_site(self):
        build_site(read_repository(self.root), self.site)

        out = self.themed(1150)

        self.assertEqual(out["agent"][0], out["agent"][1])
        self.assertEqual(out["frame"], "0px")
        self.assertEqual(out["moment"], "visible")
        self.assertLess(out["map"], 900)
        self.assertEqual(out["min"], "0px")

    def test_in_a_host_page_a_narrow_column_scrolls_the_drawing(self):
        host = self.site / "index.html"
        host.write_text(
            "<!DOCTYPE html><html><head><title>Docs</title></head>"
            "<body><!-- agents-atlas:content --></body></html>",
            encoding="utf-8",
        )
        build_site(read_repository(self.root), self.site, SiteOptions(host_page=host))

        out = self.themed(600)

        self.assertEqual(out["min"], "660px")


PICK = """
const shown = (selector) => [...document.querySelectorAll(selector)]
  .filter((e) => e.getClientRects().length).length;
document.querySelector('[data-flow-plugin=bar]').click();
out.picked = [shown('[data-of=lab]'), shown('[data-of=bar]')];
"""


@needs_chrome
class HookFilterTests(RepoCase):
    def test_picking_a_plugin_keeps_its_hooks_with_it(self):
        hooks = '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "a.py"}]}]}}'
        files = dense() | {"lab/hooks/hooks.json": hooks, "bar/hooks/hooks.json": hooks}
        self.write(files)
        with tempfile.TemporaryDirectory() as tmp:
            build_site(read_repository(self.root), Path(tmp))

            found = run_page(CHROME, Path(tmp) / "flow.html", PICK)

        self.assertEqual(found["picked"], [0, 1])
