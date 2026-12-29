import re
import unittest

from helpers import PLUGIN, manifest
from render.chrome import find_chrome, needs_chrome, run_page
from render.support import SiteCase

CHROME = find_chrome()
FLOW = """
name: A
cards:
  a: {passes: {b: <b>bold</b>, c: far}, steps: [one, two]}
  b: {needs: a}
  c: {needs: [a, b]}
"""
FILES = {
    PLUGIN: manifest(),
    "agents-atlas.yml": "automations: {path: flows}\n",
    "flows/a.yml": FLOW,
}

DRAWING = """
const graph = document.querySelector('.yf-graph');
out.paths = graph.querySelectorAll('.yf-edges path').length;
const marks = [...graph.querySelectorAll('button.yf-mark')];
out.marks = marks.map((mark) => mark.getAttribute('aria-label'));
marks[0].click();
const pop = document.querySelector('.yf-pop');
out.pop = [pop.hidden, pop.querySelector('li').textContent.trim(), pop.querySelectorAll('b').length];
document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
out.closed = [pop.hidden, document.activeElement === marks[0]];
const head = graph.querySelector('button.yf-head');
const steps = document.getElementById(head.getAttribute('aria-controls'));
const all = document.querySelector('[data-yf-all]');
out.open = [head.getAttribute('aria-expanded'), steps.hidden, all.textContent];
head.click();
out.shut = [head.getAttribute('aria-expanded'), steps.hidden, all.textContent];
out.highlight = [graph.classList.contains('has-hl'), graph.querySelectorAll('path.hl').length];
all.click();
out.again = [steps.hidden, all.textContent];
const percent = document.querySelector('.yf-pct');
document.querySelector('[data-yf-zoom=in]').click();
out.in = [percent.textContent, graph.style.transform];
document.querySelector('[data-yf-zoom=out]').click();
out.out = percent.textContent;
"""
NARROW = """
const graph = document.querySelector('.yf-graph');
out.display = getComputedStyle(graph).display;
out.marks = graph.querySelectorAll('.yf-mark').length;
out.said = getComputedStyle(graph.querySelector('.yf-links')).display;
out.wide = document.documentElement.scrollWidth <= innerWidth;
"""


# The distance, in the pixels of the graph, from each end of a line to the card it should touch.
ENDS = """
const graph = document.querySelector('.yf-graph');
const ends = () => {
  const scale = Number(document.querySelector('.yf-pct').textContent.slice(0, -1)) / 100;
  const box = graph.getBoundingClientRect();
  const rect = (number) => graph.querySelector(`.yf-card[data-card="${number}"]`).getBoundingClientRect();
  return Math.max(...[...graph.querySelectorAll('.yf-edges path')].flatMap((path) => {
    const a = path.getPointAtLength(0), b = path.getPointAtLength(path.getTotalLength());
    const from = rect(path.dataset.from), to = rect(path.dataset.to);
    return [Math.abs(a.x - (from.right - box.left) / scale), Math.abs(b.x - (to.left - box.left) / scale),
            Math.abs(a.y - (from.top - box.top) / scale - 20), Math.abs(b.y - (to.top - box.top) / scale - 20)];
  }));
};
"""
# Headless Chrome under virtual time does not report a resize, so the test does it itself.
OBSERVER = """
window.watched = [];
window.ResizeObserver = class {
  constructor(report) { this.report = report; }
  observe(element) { window.watched.push([element, this.report]); }
};
"""
REDRAW = (
    ENDS
    + """
await document.fonts.ready;
await wait(100);
out.first = ends() < 1.5;
const zoom = document.querySelector('[data-yf-zoom=in]');
zoom.click(); zoom.click(); zoom.click();
const mark = graph.querySelector('button.yf-mark');
mark.focus();
document.querySelector('[data-yf-all]').click();
out.kept = mark.isConnected;
window.watched.filter(([element]) => element === graph).forEach(([, report]) => report());
out.zoomed = [document.querySelector('.yf-pct').textContent, ends() < 1.5];
out.redrawn = !mark.isConnected;
out.focus = document.activeElement.matches('button.yf-mark') && document.activeElement.getAttribute('aria-label') === mark.getAttribute('aria-label');
"""
)
LANES = """
const graph = document.querySelector('.yf-graph');
const box = graph.getBoundingClientRect();
const cards = [...graph.querySelectorAll('.yf-card')].map((c) => c.getBoundingClientRect());
out.behind = [...graph.querySelectorAll('.yf-edges path')].filter((path) => {
  const length = path.getTotalLength();
  for (let at = 0; at < length; at += 2) {
    const p = path.getPointAtLength(at);
    if (cards.some((c) => p.x > c.left - box.left + 1 && p.x < c.right - box.left - 1
      && p.y > c.top - box.top + 1 && p.y < c.bottom - box.top - 1)) return true;
  }
  return false;
}).length;
const marks = [...graph.querySelectorAll('.yf-mark')].map((m) => m.getBoundingClientRect());
out.marks = marks.length;
out.collide = marks.filter((a, i) => marks.slice(i + 1).some((b) => Math.hypot(a.x - b.x, a.y - b.y) < 17)).length;
out.pad = graph.style.getPropertyValue('--yf-pad');
"""
LEAVE = """
const graph = document.querySelector('.yf-graph');
graph.querySelector('.yf-head').focus();
out.inside = graph.classList.contains('has-hl');
document.querySelector('[data-yf-zoom=in]').focus();
out.left = graph.classList.contains('has-hl');
const view = document.querySelector('.yf-view');
graph.querySelector('button.yf-mark').click();
const pop = document.querySelector('.yf-pop');
out.open = !pop.hidden;
view.scrollLeft = 120;
// Headless Chrome under virtual time does not always draw the frame that would send it.
view.dispatchEvent(new Event('scroll'));
await wait(100);
out.scrolled = [view.scrollLeft, pop.hidden];
document.querySelector('[data-yf-zoom=fit]').click();
await wait(100);
out.fit = [view.scrollWidth <= view.clientWidth + 2, document.querySelector('.yf-pct').textContent !== '100%'];
"""
# The rules of print are applied to the screen, so that their effect can be read.
PRINT = """
document.querySelector('[data-yf-all]').click();
for (const sheet of document.styleSheets) {
  for (const rule of sheet.cssRules) {
    if (rule.media && rule.media.mediaText === 'print') rule.media.mediaText = 'screen';
  }
}
await wait(300);
const shown = (selector) => getComputedStyle(document.querySelector(selector)).display !== 'none';
out.hidden = ['.yf-edges', '.yf-zoom-tools', '#cards', '.yf-legend .yf-drawn'].filter(shown);
out.shown = ['.yf-links', '.yf-steps'].filter(shown);
"""
STILL = """
const shown = (selector) => getComputedStyle(document.querySelector(selector)).display !== 'none';
out.links = shown('.yf-links');
out.tools = shown('.yf-zoom-tools');
out.lines = [...document.querySelectorAll('.yf-legend .yf-drawn')].filter((e) => e.offsetParent).length;
"""
NARROW_LIST = """
out.list = getComputedStyle(document.querySelector('#cards')).display;
location.hash = 'cg-card-1';
out.anchor = document.getElementById('cg-card-1').getBoundingClientRect().height > 0;
"""


BETWEEN = """
const graph = document.querySelector('.yf-graph');
out.display = getComputedStyle(graph).display;
out.marks = graph.querySelectorAll('.yf-mark').length;
"""
THEMED = """
const style = (selector) => getComputedStyle(document.querySelector(selector));
out.card = style('.yf-card').borderTopColor;
out.line = style('.yf-edges path').stroke;
"""


def long_flow(cards: int, needs: str) -> str:
    """A chain of cards where `needs` says which earlier ones each one also needs."""
    text = "name: A\ncards:\n  c0: {passes: v, steps: [one]}\n"
    for number in range(1, cards):
        wanted = range(number) if needs == "all" else [number - 1]
        listed = ", ".join(f"c{other}" for other in wanted)
        text += f"  c{number}: {{needs: [{listed}], passes: v, steps: [one]}}\n"
    return text


@needs_chrome
class AutomationDrawingTests(SiteCase):
    def on_flow(self, flow: str, script: str, width: int = 1400, first: str = "") -> dict:
        page = self.build({**FILES, "flows/a.yml": flow}) / "automations/a.html"
        found = run_page(CHROME, page, script, width=width, first_script=first)
        self.assertNotIn("error", found)
        return found

    def test_lines_meet_their_cards_after_a_redraw_at_another_zoom(self):
        found = self.on_flow(FLOW, REDRAW, first=OBSERVER)

        self.assertEqual(
            found,
            {
                "first": True,
                "kept": True,
                "zoomed": ["130%", True],
                "redrawn": True,
                "focus": True,
            },
        )

    def test_many_lines_past_columns_stay_off_the_cards_and_their_markers_apart(self):
        found = self.on_flow(long_flow(8, "all"), LANES)

        self.assertEqual((found["behind"], found["marks"], found["collide"]), (0, 28, 0))

    def test_markers_of_lines_that_cross_are_kept_apart(self):
        flow = "name: A\ncards: {a: {passes: v}, b: {passes: v}, c: {needs: b}, d: {needs: a}}\n"

        found = self.on_flow(flow, LANES)

        self.assertEqual((found["marks"], found["collide"]), (2, 0))

    def test_lines_over_the_same_columns_take_a_lane_each(self):
        flow = "name: A\ncards: {a: {}, b: {needs: a}, c: {needs: [a, b]}, d: {needs: [b, c]}}\n"

        self.assertEqual(self.on_flow(flow, LANES)["pad"], "68px")

    def test_leaving_the_graph_scrolling_and_fit(self):
        found = self.on_flow(long_flow(7, "one"), LEAVE, 1200)

        self.assertEqual((found["inside"], found["left"]), (True, False))
        self.assertEqual((found["open"], found["scrolled"]), (True, [120, True]))
        self.assertEqual(found["fit"], [True, True])

    def test_print_shows_one_column_with_everything_in_words(self):
        found = self.on_flow(FLOW, PRINT)

        self.assertEqual(found, {"hidden": [], "shown": [".yf-links", ".yf-steps"]})

    def test_without_the_script_the_cards_say_what_the_lines_would(self):
        page = self.build(FILES) / "automations/a.html"
        source = re.sub(r"<script[^>]*src=[^>]*></script>", "", page.read_text(encoding="utf-8"))
        page.write_text(source, encoding="utf-8")

        found = run_page(CHROME, page, STILL)

        self.assertEqual(found, {"links": True, "tools": False, "lines": 0})

    def test_a_narrow_window_shows_the_cards_once_and_keeps_their_anchors(self):
        found = self.on_flow(FLOW, NARROW_LIST, 500)

        self.assertEqual(found, {"list": "none", "anchor": True})

    def test_a_drawing_narrower_than_the_stacking_width_stays_a_graph_in_a_wider_window(self):
        found = self.on_flow(FLOW, BETWEEN, 760)

        self.assertEqual(found, {"display": "grid", "marks": 2})

    def test_a_custom_style_still_colours_the_drawing_with_the_cg_tokens(self):
        self.write({"theme.css": ":root { --cg-strong: rgb(1, 2, 3); }"}, self.tmp / "style")
        page = self.build(FILES, style=self.tmp / "style/theme.css") / "automations/a.html"

        found = run_page(CHROME, page, THEMED)

        self.assertEqual(found, {"card": "rgb(1, 2, 3)", "line": "rgb(1, 2, 3)"})

    def run_on_page(self, script: str, width: int) -> dict:
        page = self.build(FILES) / "automations/a.html"
        found = run_page(CHROME, page, script, width=width)
        self.assertNotIn("error", found)
        return found

    def test_edges_popover_cards_highlight_and_zoom(self):
        found = self.run_on_page(DRAWING, 1400)

        self.assertEqual(found["paths"], 3)
        self.assertEqual(found["marks"], ["a passes to b: <b>bold</b>", "a passes to c: far"])
        self.assertEqual(found["pop"], [False, "<b>bold</b>", 0])
        self.assertEqual(found["closed"], [True, True])
        self.assertEqual(found["open"], ["true", False, "Collapse all"])
        self.assertEqual(found["shut"], ["false", True, "Expand all"])
        self.assertEqual(found["highlight"], [True, 2])
        self.assertEqual(found["again"], [False, "Collapse all"])
        self.assertEqual(found["in"], ["110%", "scale(1.1)"])
        self.assertEqual(found["out"], "100%")

    def test_a_narrow_window_stacks_the_cards_and_writes_what_the_lines_say(self):
        found = self.run_on_page(NARROW, 500)

        self.assertEqual(found, {"display": "block", "marks": 0, "said": "block", "wide": True})


if __name__ == "__main__":
    unittest.main()
