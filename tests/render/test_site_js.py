import http.server
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import quote

from agents_atlas import read_repository
from agents_atlas.render import SiteOptions, build_site
from agents_atlas.render._flow import MAX_PLUGIN_CHIPS
from agents_atlas.render._wiki import read_guides
from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill
from render.chrome import find_chrome, needs_chrome, run_page
from render.support import FULL_FILES, SKILLS_ONLY_FILES, Page, SiteCase

CHROME = find_chrome()

HOME_SCRIPT = """
const shown = () => [...document.querySelectorAll('[data-row]')]
  .filter((row) => row.offsetParent !== null).map((row) => row.dataset.row);
out.start = shown();
const find = document.querySelector('[data-find]');
find.value = 'beer'; find.dispatchEvent(new Event('input'));
out.found = shown();
document.querySelector('[data-clear]').click();
out.cleared = shown();
document.querySelector('[data-filter-toggle]').click();
document.querySelector('[data-pick=kind][data-value=agent]').click();
out.agents = shown();
document.querySelector('[data-pick=kind][data-value=""]').click();
document.querySelector('[data-acc-btn]').click();
out.opened = shown().length;
const cards = document.querySelector('.view input[value=cards]');
cards.click();
out.cards = cards.checked;
out.kept = localStorage.getItem('agents-atlas-view');
const input = document.querySelector('[data-search]');
input.value = 'taste'; input.dispatchEvent(new Event('input'));
out.hits = [...document.querySelectorAll('#hits [role=option]')].map((a) => a.getAttribute('href'));
"""

ITEM_SCRIPT = """
const fold = () => document.querySelector('#files details').open;
out.start = fold();
document.querySelector('.rail a[href="#files"]').click();
await wait(100);
out.afterLink = fold();
const before = document.documentElement.dataset.theme;
document.querySelector('[data-theme-btn]').click();
out.themes = [before, document.documentElement.dataset.theme];
document.querySelector('[data-tree]').click();
out.tree = document.querySelectorAll('.tree a.ref').length;
"""


GUIDE_SCRIPT = """
const input = document.querySelector('[data-search]');
input.value = 'grinding'; input.dispatchEvent(new Event('input'));
out.hits = [...document.querySelectorAll('#hits [role=option]')].map((a) => a.textContent);
out.icon = document.querySelector('#hits use').getAttribute('href');
const columns = getComputedStyle(document.querySelector('.guide-cards')).gridTemplateColumns;
out.columns = columns.split(' ').length;
"""


@needs_chrome
class GuideBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = RepoCase()
        case.setUp()
        cls.addClassCleanup(case.doCleanups)
        case.write(FULL_FILES)
        case.write({"Setup.md": "Start here.\n\n## Grinding\n", "Use.md": "Use.\n"}, case.tmp / "w")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name)
        guides = read_guides(case.tmp / "w")
        build_site(read_repository(case.root, "acme/tools"), cls.site, SiteOptions(guides=guides))

    def test_the_search_finds_a_guide_by_a_heading_and_cards_fit_the_width(self):
        for width, columns in ((1400, 2), (500, 1)):
            with self.subTest(width=width):
                out = run_page(CHROME, self.site / "index.html", GUIDE_SCRIPT, width=width)

                self.assertNotIn("error", out)
                self.assertEqual(out["hits"], ["SetupGuideStart here."])
                self.assertEqual((out["icon"], out["columns"]), ("#i-guide", columns))


PHONE_WIDTHS = (320, 375, 390)
LONG = "Supercalifragilisticexpialidocious" * 3
WORD_TABLE = (
    "| Setting | What it does |\n|---|---|\n"
    f"| disableAutomaticUpdatesEverywhere | {'Some text. ' * 20}|\n"
)
# Each page in a frame of the width of a phone, because a headless window has a larger minimum.
# A box that scrolls sideways, such as a wide table, may hold what passes the edge.
PHONE_SCRIPT = """
const scrolls = (node) => node && node !== node.ownerDocument.body
  && (/auto|scroll/.test(getComputedStyle(node).overflowX) || scrolls(node.parentElement));
out.selects = 0;
out.wide = [];
out.split = [];
for (const width of WIDTHS) for (const page of PAGES) {
  const frame = document.createElement('iframe');
  frame.style.cssText = `border:0;height:800px;width:${width}px`;
  const loaded = new Promise((resolve) => { frame.onload = resolve; });
  frame.src = page;
  document.body.appendChild(frame);
  await loaded;
  const doc = frame.contentDocument;
  doc.querySelectorAll('[data-acc-btn], [data-filter-toggle], [data-menu]')
    .forEach((button) => button.click());
  doc.querySelectorAll('details').forEach((fold) => { fold.open = true; });
  const root = doc.documentElement;
  const past = [...doc.body.querySelectorAll('a, button, input, select, summary, .field, p, h1')]
    .filter((node) => !node.closest('.sr, .skip') && !scrolls(node.parentElement))
    .filter((node) => node.checkVisibility())
    .filter((node) => node.getBoundingClientRect().right > root.clientWidth + 0.5);
  if (past.length || root.scrollWidth > root.clientWidth) {
    out.wide.push([width, page, root.scrollWidth, past.slice(0, 3).map((node) => node.outerHTML.slice(0, 80))]);
  }
  for (const node of doc.querySelectorAll('.md td:first-child, #models .legend-ex .muted')) {
    const text = doc.createRange();
    text.selectNodeContents(node);
    if (text.getClientRects().length > 1) out.split.push([width, page, node.textContent]);
  }
  out.selects += doc.querySelectorAll('[data-flow-select]').length;
  frame.remove();
}
"""


def long_names(plugins: int) -> dict[str, str]:
    """A repository of `plugins` plugins whose names and texts have no place to break."""
    names = [f"{LONG}{number}" for number in range(plugins)]
    files = {MARKETPLACE: marketplace(*({"name": n, "source": f"./{n}"} for n in names))}
    for name in names:
        files[f"{name}/.claude-plugin/plugin.json"] = manifest(name)
        # A plugin reaches the Flow page, and its filter, only with something to draw.
        files[f"{name}/skills/taste/SKILL.md"] = skill("taste")
    first = names[0]
    body = f"# Brew\n\n## 1. {LONG}\n\nCall the `{LONG}` agent.\n\n## Never\n\n- Never {LONG}.\n"
    files[f"{first}/skills/brew/SKILL.md"] = skill(LONG, f"{LONG} {LONG}.", body)
    files[f"{first}/agents/grinder.md"] = agent(
        LONG, f"{LONG}.", f"You grind.\n\n## Input\n\n- `{LONG}`: {LONG}\n", f"model: {LONG}\n"
    )
    files[f"{first}/agents/packer.md"] = agent(
        "packer", extra="model: claude-sonnet-4-5-20250929\n"
    )
    return files


@needs_chrome
class PhoneBrowserTests(unittest.TestCase):
    def measure(self, plugins: int) -> dict:
        case = RepoCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.write(long_names(plugins))
        case.write(
            {"Setup.md": f"# {LONG}\n\nStart.\n\n{WORD_TABLE}", "Use.md": "Use.\n"}, case.tmp / "w"
        )
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        site = Path(tmp.name)
        guides = read_guides(case.tmp / "w")
        build_site(read_repository(case.root, "acme/tools"), site, SiteOptions(guides=guides))
        pages = ["index.html", "flow.html", "icons.html", "guides/index.html", "guides/Setup.html"]
        for folder in ("plugins", "skills", "agents"):
            found = sorted((site / folder).glob("*.html"))[0]
            pages.append(quote(f"{folder}/{found.name}"))
        script = f"const WIDTHS = {list(PHONE_WIDTHS)}; const PAGES = {json.dumps(pages)};"
        out = run_page(CHROME, site / "icons.html", script + PHONE_SCRIPT)
        self.assertNotIn("error", out)
        return out

    def test_the_plugin_select_of_long_names_leaves_every_page_within_a_phone(self):
        out = self.measure(MAX_PLUGIN_CHIPS + 1)

        self.assertEqual(out["selects"], len(PHONE_WIDTHS))
        self.assertEqual(out["wide"], [])
        self.assertEqual(out["split"], [])

    def test_the_plugin_chips_of_long_names_leave_every_page_within_a_phone(self):
        out = self.measure(2)

        self.assertEqual(out["selects"], 0)
        self.assertEqual(out["wide"], [])


# More rows than a list shows whole: 25 skills, and 3 agents that stay as they are. Beside them,
# a plugin with as many rows as a list shows whole, and one with one more.
LONG_FILES = {
    MARKETPLACE: marketplace(
        {"name": "big", "source": "./big"},
        {"name": "even", "source": "./even"},
        {"name": "odd", "source": "./odd"},
    ),
    "big/.claude-plugin/plugin.json": manifest("big"),
    "even/.claude-plugin/plugin.json": manifest("even"),
    "odd/.claude-plugin/plugin.json": manifest("odd"),
    **{f"big/agents/helper-{n}.md": agent(f"helper-{n}") for n in range(3)},
    **{
        f"big/skills/step-{n:02}/SKILL.md": skill(
            f"step-{n:02}", f"Does step {n:02}.", f"Call the `helper-{n % 3}` agent."
        )
        for n in range(25)
    },
    "big/skills/step-22/SKILL.md": skill(
        "step-22", "Does step 22. Use when the user mentions zebras.", "Call the `helper-1` agent."
    ),
    **{f"even/skills/item-{n:02}/SKILL.md": skill(f"item-{n:02}") for n in range(20)},
    **{f"odd/skills/part-{n:02}/SKILL.md": skill(f"part-{n:02}") for n in range(21)},
}

LIST_SCRIPT = """
const named = (selector) => [...document.querySelectorAll(selector)]
  .filter((a) => a.checkVisibility()).map((a) => a.textContent.trim());
const rows = () => named('#skills tbody tr td:first-child > .ref');
const button = document.querySelector('#skills .more');
const state = () => [rows().length, button.textContent, button.getAttribute('aria-expanded')];
out.start = state();
out.controls = button.getAttribute('aria-controls') === document.querySelector('#skills tbody').id;
button.click();
out.all = state();
out.focus = document.activeElement.textContent.trim();
button.click();
out.again = state();
const field = document.querySelector('#skills input');
const found = document.querySelector('#skills [role=status]');
const type = (text) => { field.value = text; field.dispatchEvent(new Event('input')); };
type('zebras');
out.described = [rows(), found.textContent, button.checkVisibility()];
type('STEP 2');
out.named = rows().length;
type('nothing of the kind');
out.none = [rows(), found.textContent, document.querySelector('#skills table').checkVisibility()];
found.querySelector('[data-clear]').click();
out.cleared = [...state(), found.textContent, document.activeElement === field];
out.agents = [named('#agents tbody tr td:first-child > .ref').length,
  document.querySelectorAll('#agents :is(input, .more)').length];
document.querySelector('[data-view=list]').click();
const map = document.querySelector('#map .flist');
out.map = [named('#map .lrow > .ref').length, map.querySelector('.more button').textContent];
map.querySelector('.more button').click();
out.mapAll = named('#map .lrow > .ref').length;
"""

TREE_SCRIPT = """
const links = () => [...document.querySelectorAll('.tree ul a')]
  .filter((a) => a.checkVisibility()).map((a) => a.textContent.trim());
out.start = links();
out.buttons = [...document.querySelectorAll('.tree .more button')].map((b) => b.textContent);
document.querySelector('.tree .more button').click();
out.all = links().length;
"""

# Every button of the sidebar, with the list it says it controls.
BUTTONS_SCRIPT = """
document.querySelectorAll('[data-tree][aria-expanded=false]').forEach((b) => b.click());
const buttons = [...document.querySelectorAll('.tree .more button')];
const ids = buttons.map((b) => b.getAttribute('aria-controls'));
out.unique = new Set(ids).size === ids.length
  && ids.every((id) => document.querySelectorAll(`#${id}`).length === 1);
out.lists = ids.map((id) => {
  const links = [...document.getElementById(id).querySelectorAll('a')];
  return [links[0].textContent.trim(), links.length];
});
out.names = buttons.map((b) => [b.textContent, b.getAttribute('aria-label')]);
buttons[0].click();
out.open = [buttons[0].textContent, buttons[0].getAttribute('aria-label')];
"""

# The button mostly below the window, so that the first row it adds is out of view; then the end
# of the whole list in view, so that the start of it is not.
SCROLL_SCRIPT = """
const button = document.querySelector('#skills .more');
window.scrollBy(0, button.getBoundingClientRect().top - innerHeight + 5);
const before = scrollY;
button.click();
out.moved = scrollY - before;
button.scrollIntoView({ block: 'center' });
button.click();
const box = button.getBoundingClientRect();
out.seen = box.top >= 0 && box.bottom <= innerHeight;
"""

# Headless Chrome prints no page to read back, so the sheet's own media rules are made to apply as
# they do on paper: those for the screen no longer do, those for print do.
PRINT_SCRIPT = """
const apply = (rules) => [...rules].forEach((rule) => {
  if (rule.media) {
    if (rule.media.mediaText === 'screen') rule.media.mediaText = 'not all';
    else if (rule.media.mediaText === 'print') rule.media.mediaText = 'all';
  }
  if (rule.cssRules) apply(rule.cssRules);
});
const count = () => [
  [...document.querySelectorAll('#skills tbody tr')].filter((r) => r.checkVisibility()).length,
  [...document.querySelectorAll('.more, .list-find')].filter((n) => n.checkVisibility()).length,
];
out.screen = count();
[...document.styleSheets].forEach((sheet) => apply(sheet.cssRules));
out.paper = count();
"""

# In a frame of the size of a phone, where the menu starts closed.
PHONE_MENU_SCRIPT = """
const frame = document.createElement('iframe');
frame.style.cssText = 'border:0;width:390px;height:600px';
const loaded = new Promise((resolve) => { frame.onload = resolve; });
frame.src = 'step-22.html';
document.body.appendChild(frame);
await loaded;
const doc = frame.contentDocument;
doc.querySelector('[data-menu]').click();
const nav = doc.querySelector('.side nav:last-child').getBoundingClientRect();
const here = doc.querySelector('.tree [aria-current]').getBoundingClientRect();
out.seen = here.top >= nav.top && here.bottom <= Math.min(nav.bottom, 600);
"""


@needs_chrome
class LongListBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = RepoCase()
        case.setUp()
        cls.addClassCleanup(case.doCleanups)
        case.write(LONG_FILES)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name)
        build_site(read_repository(case.root, "acme/tools"), cls.site)

    def run_on(self, page: str, script: str, height: int = 800) -> dict:
        out = run_page(CHROME, self.site / page, script, height=height)
        self.assertNotIn("error", out)
        return out

    def test_a_long_list_starts_short_and_its_button_shows_the_rest(self):
        out = self.run_on("plugins/big.html", LIST_SCRIPT)

        self.assertEqual(out["start"], [10, "Show all 25", "false"])
        self.assertEqual(out["all"], [25, "Show first 10", "true"])
        self.assertEqual((out["focus"], out["controls"]), ("step-10", True))
        self.assertEqual(out["again"], out["start"])

    def test_the_filter_of_a_long_list_looks_at_every_row_by_name_and_description(self):
        out = self.run_on("plugins/big.html", LIST_SCRIPT)

        self.assertEqual(out["described"], [["step-22"], "1 of 25 shown. Clear", False])
        self.assertEqual(out["named"], 7)
        self.assertEqual(out["none"], [[], "Nothing matches. Clear", False])
        self.assertEqual(out["cleared"], [10, "Show all 25", "false", "", True])

    def test_a_short_list_beside_a_long_one_stays_whole(self):
        out = self.run_on("plugins/big.html", LIST_SCRIPT)

        self.assertEqual(out["agents"], [3, 0])

    def test_a_list_of_twenty_has_no_controls(self):
        script = "out.n = document.querySelectorAll('.more, .list-find, .over').length;"

        out = self.run_on("plugins/even.html", script)

        self.assertEqual(out["n"], 0)

    def test_a_list_of_twenty_one_starts_short(self):
        script = "out.label = document.querySelector('#skills .more').textContent;"

        out = self.run_on("plugins/odd.html", script)

        self.assertEqual(out["label"], "Show all 21")

    def test_showing_all_does_not_scroll_and_showing_less_keeps_the_button_in_view(self):
        out = self.run_on("plugins/big.html", SCROLL_SCRIPT, height=400)

        self.assertEqual((out["moved"], out["seen"]), (0, True))

    def test_on_paper_a_long_list_has_every_row_and_no_control(self):
        out = self.run_on("plugins/big.html", PRINT_SCRIPT)

        self.assertEqual(out["screen"][0], 10)
        self.assertEqual(out["paper"], [25, 0])

    def test_each_button_of_the_sidebar_names_its_kind_and_controls_its_own_list(self):
        out = self.run_on("skills/step-22.html", BUTTONS_SCRIPT)

        self.assertTrue(out["unique"])
        self.assertEqual(out["lists"], [["step-00", 25], ["part-00", 21]])
        self.assertEqual(
            out["names"],
            [["Show all 25", "Show all 25 skills"], ["Show all 21", "Show all 21 skills"]],
        )
        self.assertEqual(out["open"], ["Show first 10", "Show first 10 skills"])

    def test_the_list_of_the_map_starts_short_too(self):
        out = self.run_on("plugins/big.html", LIST_SCRIPT)

        self.assertEqual(out["map"], [10, "Show all 28"])
        self.assertEqual(out["mapAll"], 28)

    def test_the_sidebar_shortens_a_long_group_and_keeps_the_current_page(self):
        out = self.run_on("skills/step-22.html", TREE_SCRIPT)

        first = [f"step-{n:02}" for n in range(10)]
        helpers = [f"helper-{n}" for n in range(3)]
        self.assertEqual(out["start"], [*first, "step-22", *helpers])
        self.assertEqual(out["buttons"], ["Show all 25"])
        self.assertEqual(out["all"], 28)

    def test_a_plugin_opened_in_the_sidebar_is_shortened_too(self):
        script = "document.querySelector('[data-tree]').click();" + TREE_SCRIPT

        out = self.run_on("plugins/even.html", script)

        self.assertEqual(out["buttons"], ["Show all 25"])

    def test_opening_the_menu_of_a_phone_shows_the_current_page(self):
        out = self.run_on("skills/step-22.html", PHONE_MENU_SCRIPT)

        self.assertTrue(out["seen"])

    def test_without_scripts_every_row_is_there_and_no_control(self):
        text = (self.site / "plugins/big.html").read_text(encoding="utf-8")
        page = Page(text)

        [skills] = page.find("section", id="skills")
        self.assertEqual(len(set(re.findall(r"step-\d\d", skills.text))), 25)
        for cls in ("more", "over", "list-find"):
            self.assertEqual(page.find(cls=cls), [], cls)


@needs_chrome
class EmptyPluginBrowserTests(SiteCase):
    def test_the_note_of_an_empty_plugin_stands_apart_from_its_facts(self):
        site = self.build(
            {
                MARKETPLACE: marketplace({"name": "bare", "source": "./bare"}),
                "bare/.claude-plugin/plugin.json": manifest("bare", version="1.0.0"),
            }
        )
        script = (
            "out.gap = document.querySelector('.note').getBoundingClientRect().top"
            " - document.querySelector('.facts').getBoundingClientRect().bottom;"
        )

        out = run_page(CHROME, site / "plugins/bare.html", script)

        self.assertGreaterEqual(out["gap"], 20)


@needs_chrome
class CallBrowserTests(SiteCase):
    def test_how_to_call_a_command_fills_the_width_of_the_other_copy_boxes(self):
        site = self.build({PLUGIN: manifest("solo"), "commands/go.md": skill("go")})
        script = (
            "const box = document.querySelector('.call > .copy');"
            "out.widths = [box.offsetWidth, box.parentElement.offsetWidth,"
            " parseFloat(getComputedStyle(box).maxWidth)];"
        )

        out = run_page(CHROME, site / "commands/go.html", script)

        box, room, widest = out["widths"]
        self.assertEqual(box, min(room, widest))


@needs_chrome
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = RepoCase()
        case.setUp()
        cls.addClassCleanup(case.doCleanups)
        case.write(FULL_FILES)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name)
        build_site(read_repository(case.root, "acme/tools"), cls.site)

    def run_on(self, page: str, script: str) -> dict:
        out = run_page(CHROME, self.site / page, script)
        self.assertNotIn("error", out)
        return out

    def test_search_filter_and_views_work_on_home(self):
        out = self.run_on("index.html", HOME_SCRIPT)

        self.assertEqual(out["start"], [])
        self.assertEqual(out["found"], ["skills/bar.brew.html"])
        self.assertEqual(out["cleared"], [])
        self.assertEqual(out["agents"], ["agents/cafe.grinder.html", "agents/bar.grinder.html"])
        self.assertGreater(out["opened"], 0)
        self.assertEqual((out["cards"], out["kept"]), (True, "cards"))
        self.assertIn("skills/taste.html", out["hits"])

    def test_a_folded_section_starts_closed_and_opens_from_the_index(self):
        out = self.run_on("skills/cafe.brew.html", ITEM_SCRIPT)

        self.assertEqual((out["start"], out["afterLink"]), (False, True))
        self.assertEqual(out["themes"], ["dark", "light"])
        self.assertGreater(out["tree"], 0)


STALE_SCRIPT = """
out.rows = document.querySelectorAll('[data-row]:not([hidden])').length;
out.nothing = !document.querySelector('[data-empty]').hidden;
out.address = location.hash;
"""


@needs_chrome
class StaleAddressBrowserTests(SiteCase):
    def test_a_filter_with_no_chip_is_ignored(self):
        site = self.build(SKILLS_ONLY_FILES)

        out = run_page(
            CHROME,
            site / "index.html",
            STALE_SCRIPT,
            before_site_script="location.hash = 'kind=agent&access=Gone'",
        )

        self.assertEqual(out, {"rows": 2, "nothing": False, "address": ""})


HOSTILE_NAME = "<img src=x>bad"
LONG_MODEL = "a-model-with-an-extremely-long-identifier-" * 3
TASKS = (
    "## Cup\n\n- [x] Run `a --very-long-option=with-a-value` and **keep** the"
    " [notes](https://a.test) of every single pour.\n- [ ] open\n\nSee the `Crème` skill.\n"
)
HOSTILE_FILES = {
    PLUGIN: manifest("evil", description="<img src=x> all"),
    "skills/bad/SKILL.md": skill(f"'{HOSTILE_NAME}'", "'<img src=x> said'", TASKS),
    "skills/bad/notes.md": "n\n",
    "skills/creme/SKILL.md": skill("Crème", "Whips.", "## 1. Go\n\nCall the `<b>worse` agent.\n"),
    "agents/worse.md": agent(
        "'<b>worse'", "'<b>x</b>'", extra=f'model: {LONG_MODEL}\ntools: mcp__od"d__go\n'
    ),
    "evals/creme/prompt.md": "---\ndescription: It whips\n---\n\nWhip.\n",
}

SEARCH_SCRIPT = """
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const input = $('[data-search]'), hits = $('#hits');
const type = (value) => { input.value = value; input.dispatchEvent(new Event('input')); };
const key = (target, name) => target.dispatchEvent(
  new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }));
const names = () => $$('#hits [role=option] .ref > span').map((e) => e.textContent);
type('bad'); out.names = names();
type('<img src=x>zzz'); out.echo = hits.textContent.includes('<img src=x>zzz');
type('said'); out.summary = hits.textContent.includes('<img src=x> said');
type('creme'); out.accents = names();
out.injected = $$('#hits img, #hits b').length;
let went = null;
hits.addEventListener('click', (e) => {
  went = e.target.closest('a').getAttribute('href'); e.preventDefault(); });
key(input, 'Enter'); out.enter = went;
type('bad'); key(input, 'Tab'); out.closedByTab = hits.hidden;
input.blur(); key(document.body, '/'); out.slash = document.activeElement === input;
$$('[data-tree]').forEach((b) => b.click());
out.tree = $$('.tree a.ref > span').map((e) => e.textContent);
out.injected += $$('.tree img, .tree b').length;
"""

HOME_STATE_SCRIPT = """
const $ = (s) => document.querySelector(s);
const shown = () => [...document.querySelectorAll('[data-row]:not([hidden])')]
  .map((r) => r.dataset.row);
const find = $('[data-find]');
out.loaded = [find.value, shown()];
find.value = ''; find.dispatchEvent(new Event('input'));
const access = [...document.querySelectorAll('[data-pick=access]')]
  .find((b) => b.dataset.value === 'od"d');
access.click();
out.access = shown();
out.address = location.hash;
find.value = 'zzzz'; find.dispatchEvent(new Event('input'));
out.none = $('[data-found]').textContent;
$('[data-theme-btn]').click();
out.kept = localStorage.getItem('agents-atlas-theme') === document.documentElement.dataset.theme;
"""

COPY_SCRIPT = """
// The real clipboard answers in its own time, which a headless run does not wait for.
Object.defineProperty(navigator, 'clipboard', { value: { writeText: async () => {} } });
const button = document.createElement('button');
button.dataset.copy = 'x';
button.setAttribute('aria-label', 'Copy it');
document.body.append(button);
button.click();
await wait(100);
out.label = button.getAttribute('aria-label');
out.said = [...document.querySelectorAll('[role=status]')].map((e) => e.textContent).join('');
await wait(1700);
out.restored = [button.textContent, button.getAttribute('aria-label')];
"""

HASH_SCRIPT = """
const open = (id) => document.querySelector(`#${id} details.fold`).open;
out.loaded = open('files');
out.before = open('mentions');
location.hash = 'mentions';
await wait(100);
out.after = open('mentions');
"""

SMALL_SCRIPT = """
const $ = (s) => document.querySelector(s);
const shown = (s) => Boolean($(s) && $(s).getClientRects().length);
out.small = [shown('.burger'), shown('.side-body')];
$('[data-menu]').click();
out.opened = shown('.side-body');
document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
out.escaped = shown('.side-body');
out.focused = document.activeElement === $('[data-menu]');
document.documentElement.classList.remove('js');
out.noScript = ['.side-body', '.side-nav a', '.acc-body', '.finder', '.burger'].map(shown);
"""

WIDTH_SCRIPT = """
out.overflow = {};
out.rail = [];
for (const page of PAGES) {
  const frame = document.createElement('iframe');
  frame.style.cssText = 'width:390px;height:800px;border:0';
  await new Promise((done) => { frame.onload = done; frame.src = page; document.body.append(frame); });
  const doc = frame.contentDocument.documentElement;
  out.overflow[page] = doc.scrollWidth - doc.clientWidth;
  const rail = frame.contentDocument.querySelector('.rail');
  if (rail) out.rail.push(rail.getClientRects().length);
  frame.remove();
}
"""


# Every task box is on the line of its item, in the place of the marker.
BOXES = """
document.querySelectorAll('details').forEach((d) => { d.open = true; });
const boxes = [...document.querySelectorAll('.box')].filter((b) => b.getClientRects().length);
out.sections = [...new Set(boxes.map((b) => b.closest('section').id))].sort();
out.astray = boxes.filter((box) => {
  const owner = box.closest('.task');
  const b = box.getBoundingClientRect(), item = owner.getBoundingClientRect();
  const text = item.left + parseFloat(getComputedStyle(owner).paddingLeft);
  return !(b.right <= text + 1 && b.left >= item.left - 26
    && b.top >= item.top - 1 && b.bottom <= item.top + 30);
}).map((b) => b.closest('.task').textContent.trim());
const count = (id) => document.querySelectorAll(`#${id} .box`).length;
out.boxes = ['never', 'receives', 'instructions'].map(count);
out.marks = ['never', 'receives']
  .filter((id) => /\\[[ x]\\]/.test(document.getElementById(id).textContent));
"""

LISTS = """- [ ] top `code` and [link](https://example.com)
- never do
    - [ ] nested never
- [x] **mode**: done already
"""
TASKS = {
    PLUGIN: manifest("solo"),
    "agents/a.md": agent("a", body=f"## Never\n\n{LISTS}\n## Inputs\n\n{LISTS}"),
    "skills/plain/SKILL.md": skill("plain", "One sentence.", body="Text.\n"),
    "skills/other/SKILL.md": skill("other", body="See `plain`.\n"),
}

SPACE = """
const first = document.querySelector('.doc-body > .facts + section');
out.first = [first.classList.contains('folded'), getComputedStyle(first).marginTop];
"""

HEIGHT = """
const page = document.documentElement;
const status = [...document.querySelectorAll('.sr[role=status]')];
const height = page.scrollHeight;
status.forEach((node) => node.remove());
out.extra = [status.length, height - page.scrollHeight];
"""


@needs_chrome
class LayoutBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = RepoCase()
        case.setUp()
        cls.addClassCleanup(case.doCleanups)
        case.write(TASKS)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name)
        build_site(read_repository(case.root, "acme/tools"), cls.site)

    def run_on(self, page: str, script: str, **options) -> dict:
        out = run_page(CHROME, self.site / page, script, **options)
        self.assertNotIn("error", out)
        return out

    def test_the_box_of_a_task_stays_by_its_item_in_every_section(self):
        for width in (500, 1400):
            with self.subTest(width=width):
                out = self.run_on("agents/a.html", BOXES, width=width)

                self.assertEqual(out["sections"], ["instructions", "never", "receives"])
                self.assertEqual(out["astray"], [])
                # Both lists of the file, in each place that shows them.
                self.assertEqual(out["boxes"], [3, 3, 6])
                self.assertEqual(out["marks"], [])

    def test_a_folded_section_right_after_the_facts_keeps_its_distance(self):
        out = self.run_on("skills/plain.html", SPACE, width=1400)

        self.assertEqual(out["first"], [True, "48px"])

    def test_the_status_of_the_copy_buttons_adds_no_height(self):
        out = self.run_on("icons.html", HEIGHT, width=1200, height=900)

        self.assertEqual(out["extra"], [1, 0])


@needs_chrome
class HostileBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = RepoCase()
        case.setUp()
        cls.addClassCleanup(case.doCleanups)
        case.write(HOSTILE_FILES)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name)
        build_site(read_repository(case.root, "acme/tools"), cls.site)

    def run_on(self, page: str, script: str, **options) -> dict:
        out = run_page(CHROME, self.site / page, script, **options)
        self.assertNotIn("error", out)
        return out

    def skill_page(self, start: str) -> str:
        (found,) = list((self.site / "skills").glob(f"{start}*.html"))
        return f"skills/{found.name}"

    def test_search_and_tree_show_names_as_text_and_work_from_the_keyboard(self):
        out = self.run_on("index.html", SEARCH_SCRIPT)

        self.assertEqual(out["injected"], 0)
        self.assertIn(HOSTILE_NAME, out["names"])
        self.assertTrue(out["echo"])
        self.assertTrue(out["summary"])
        self.assertEqual(out["accents"][0], "Crème")
        self.assertIn("Cr%C3%A8me.html", out["enter"])
        self.assertTrue(out["closedByTab"])
        self.assertTrue(out["slash"])
        self.assertIn("<b>worse", out["tree"])

    def test_home_keeps_its_choices_in_the_address_and_says_what_it_found(self):
        out = self.run_on(
            "index.html",
            HOME_STATE_SCRIPT,
            before_site_script="history.replaceState(null, '', '#q=whips')",
        )

        self.assertEqual(out["loaded"], ["whips", ["skills/Crème.html"]])
        self.assertEqual(len(out["access"]), 2)
        self.assertIn("access=od%22d", out["address"])
        self.assertIn("Nothing matches.", out["none"])
        self.assertTrue(out["kept"])

    def test_the_kept_theme_is_applied_before_the_page_is_drawn(self):
        out = self.run_on(
            "index.html",
            "out.theme = document.documentElement.dataset.theme;",
            first_script="localStorage.setItem('agents-atlas-theme', 'light')",
        )

        self.assertEqual(out["theme"], "light")

    def test_a_copy_button_tells_screen_readers_it_copied(self):
        out = self.run_on("index.html", COPY_SCRIPT)

        self.assertIsNone(out["label"])
        self.assertEqual(out["said"], "Copied")
        self.assertEqual(out["restored"], ["Copy", "Copy it"])

    def test_a_folded_section_opens_for_the_address_and_when_it_changes(self):
        out = self.run_on(
            self.skill_page("img"), HASH_SCRIPT, before_site_script="location.hash = 'files'"
        )

        self.assertEqual((out["loaded"], out["before"], out["after"]), (True, False, True))

    def test_a_small_window_has_a_menu_and_without_javascript_shows_it(self):
        out = self.run_on("index.html", SMALL_SCRIPT, width=500, height=900)

        self.assertEqual(out["small"], [True, False])
        self.assertEqual((out["opened"], out["escaped"]), (True, False))
        self.assertTrue(out["focused"])
        self.assertEqual(out["noScript"], [True, True, True, False, False])

    def test_no_page_scrolls_sideways_on_a_phone(self):
        pages = sorted(
            p.relative_to(self.site).as_posix()
            for p in self.site.rglob("*/*.html")
            if not p.name.startswith("smoke-")
        )
        script = WIDTH_SCRIPT.replace("PAGES", json.dumps([quote(p) for p in pages]))

        out = self.run_on("index.html", script)

        self.assertEqual({page: n for page, n in out["overflow"].items() if n}, {})
        self.assertEqual(set(out["rail"]), {0})


COMMAND_TREE_SCRIPT = """
document.querySelector('[data-tree]').click();
out.labels = [...document.querySelectorAll('.tree-label')].map((l) => l.textContent.trim());
out.items = [...document.querySelectorAll('.tree a.ref')].map((a) => a.className);
"""
COMMAND_FILTER_SCRIPT = """
document.querySelector('[data-filter-toggle]').click();
document.querySelector('[data-pick=kind][data-value=command]').click();
out.shown = [...document.querySelectorAll('[data-row]')]
  .filter((row) => row.offsetParent !== null).map((row) => row.dataset.row);
"""


@needs_chrome
class CommandBrowserTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(
            {
                MARKETPLACE: marketplace(
                    {"name": "cafe", "source": "./cafe"}, {"name": "far", "source": "./far"}
                ),
                "cafe/.claude-plugin/plugin.json": manifest("cafe"),
                "cafe/commands/order.md": "x",
                "cafe/skills/brew/SKILL.md": skill("brew"),
                "far/.claude-plugin/plugin.json": manifest("far"),
                "far/agents/grinder.md": agent(),
            }
        )

    def test_the_sidebar_fills_in_the_commands_of_another_plugin_first(self):
        out = run_page(CHROME, self.site / "plugins/far.html", COMMAND_TREE_SCRIPT)

        self.assertNotIn("error", out)
        self.assertEqual(out["labels"][:2], ["Commands 1", "Skills 1"])
        self.assertIn("ref command", out["items"])

    def test_the_filter_of_home_keeps_the_commands(self):
        out = run_page(CHROME, self.site / "index.html", COMMAND_FILTER_SCRIPT)

        self.assertNotIn("error", out)
        self.assertEqual(out["shown"], ["commands/order.html"])


HOST_PAGE = """<!DOCTYPE html>
<html><head><style>
ul li { list-style: square; margin-left: 30px; }
code { border: 3px solid red; }
input { box-shadow: 0 0 5px red; }
body { white-space: pre; font-family: Courier; color: rgb(1, 2, 3); }
</style></head>
<body><button data-copy-code id="theirs">theirs</button><div><!-- agents-atlas:content --></div></body>
</html>
"""
# Diagrams that would load a picture, each written so that a narrower rule would let it through,
# and one that loads nothing.
DIAGRAMS = r"""```mermaid
flowchart LR
  %% brace
  A@{ label: "}", img: "http://127.0.0.1:9/a.png" }
```

```mermaid
flowchart LR
  %% set
  A --> B
  style A background-image:image-set("http://127.0.0.1:9/b.png" 1x)
```

```mermaid
flowchart LR
  %% escaped
  A --> B
  style A background:u\rl(http://127.0.0.1:9/c.png)
```

```mermaid
sequenceDiagram
  %% properties
  participant A
  properties A: {"icon": "http://127.0.0.1:9/d.png"}
  A->>A: x
```

```mermaid
sequenceDiagram
  %% encoded
  participant A
  properties A: {"icon": "\u0068ttp:\u002f\u002f127.0.0.1:9/e.png"}
  A->>A: x
```

```mermaid
sequenceDiagram
  %% elsewhere
  participant A
  details A: another-element
  A->>A: x
```

```mermaid
sequenceDiagram
  %% split
  participant A
  pro%%{wrap}%%perties A: {"icon": "http://127.0.0.1:9/f.png"}
  A->>A: x
```

```mermaid
flowchart LR
  %% joined
  A@{ i%%{wrap}%%mg: "http://127.0.0.1:9/g.png" }
```

```mermaid
%%{init: {}}%%
flowchart LR
  %% directive
  A --> B
```

```mermaid
sequenceDiagram
  %% sequence
  A->>B: Build image (docker)
```

```mermaid
flowchart LR
  %% harmless
  A@{ shape: rect, label: "ok" }
```
"""
# A label of HTML may write any value with entities: in an SVG attribute, with the formula only in
# a comment, in the icon text of an architecture diagram, and with a comment that seems to close
# the tag. PORT is where the requests are counted.
_SVG = "<svg width='9' height='9'><rect width='9' height='9' mask='url&lpar;PORT/NAME.png)'/></svg>"
LOADS = [
    f'flowchart LR\n  %% attribute\n  A["$$x$$ {_SVG}"]',
    f'flowchart LR\n  %% commented $$x$$\n  A["{_SVG}"]',
    f'architecture-beta\n  %% icon\n  service a "{_SVG}"[x]',
    "flowchart LR\n  %% split\n  A[\"$$x$$ <svg><rect\n%% >\n width='9' height='9' mask='url&lpar;PORT/NAME.png)'/></svg>\"]",
    "flowchart LR\n  %% separator\n  A[\"$$x$$ <svg><rect\n%% a\u2028>\n width='9' height='9' mask='url&lpar;PORT/NAME.png)'/></svg>\"]",
    "flowchart LR\n  %% directive\n  A[\"$$x$$ <svg><rect\n%% >\n %%{a:b width='9' height='9' mask='url&lpar;PORT/NAME.png)'/></svg>\"]",
    "flowchart LR\n  %% open\n  A[\"$$x$$ <svg><rect width='9' height='9' mask='url&lpar;PORT/NAME.png)'\"]",
]
ERRORS = "window.failed = []; addEventListener('error', (e) => window.failed.push(e.message));"
HOSTED = r"""
const root = document.querySelector('[data-atlas]');
const style = (selector) => getComputedStyle(root.querySelector(selector));
const press = (key) => {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
  root.querySelector('a[href]').dispatchEvent(event);
  return event.defaultPrevented;
};
out.diagrams = [...root.querySelectorAll('[data-diagram]')].map((b) => b.textContent.match(/%% (\w+)/)[1]);
await wait(1000);
out.policies = document.querySelectorAll('meta[http-equiv]').length;
const input = root.querySelector('[data-search]');
out.box = input !== null;
if (input) {
  out.slash = press('/');
  out.focused = document.activeElement === input;
  input.blur();
  input.style.display = 'none';
}
out.hidden = press('/');
press('Escape');
out.failed = window.failed;
"""
THEME = r"""
const root = document.querySelector('[data-atlas]');
const style = (selector) => getComputedStyle(root.querySelector(selector));
out.space = style('h1').whiteSpace;
out.font = getComputedStyle(root).fontFamily;
out.codeBorder = style('code').borderTopWidth;
const theirs = document.getElementById('theirs');
theirs.click();
await wait(100);
out.theirs = theirs.textContent;
out.scheme = [getComputedStyle(root).colorScheme, root.dataset.theme];
document.body.setAttribute('data-md-color-scheme', 'slate');
await wait(600);
out.darkScheme = [getComputedStyle(root).colorScheme, root.dataset.theme];
"""
ANCHOR = r"""
const root = document.querySelector('[data-atlas]');
root.querySelector('[data-view=list]').click();
const listed = location.hash;
history.replaceState(null, '', '#a=host');
root.querySelector('[data-view=drawing]').click();
out.hashes = [listed, location.hash];
"""


@needs_chrome
class HostedDiagramRequestTests(unittest.TestCase):
    def test_a_label_of_html_makes_no_request_on_a_page_without_a_policy(self):
        hits = []

        class Count(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(404)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Count)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = f"http://127.0.0.1:{server.server_port}"
        blocks = [
            "```mermaid\n" + s.replace("PORT", port).replace("NAME", str(i)) + "\n```\n"
            for i, s in enumerate(LOADS)
        ]
        case = RepoCase()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.write(FULL_FILES)
        case.write({"Load.md": "# Load\n\n" + "\n".join(blocks)}, case.tmp / "w")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        site = Path(tmp.name)
        page = site / "index.html"
        page.write_text(HOST_PAGE, encoding="utf-8")
        options = SiteOptions(host_page=page, guides=read_guides(case.tmp / "w"))
        build_site(read_repository(case.root, "acme/tools"), site, options)
        script = """
        await wait(2500);
        out.kept = document.querySelectorAll('[data-atlas] .code:not([data-diagram]) code').length;
        out.drawn = document.querySelectorAll('[data-atlas] figure.diagram').length;
        """

        out = run_page(CHROME, site / "guides/Load.html", script)

        self.assertEqual((out, hits), ({"kept": len(LOADS), "drawn": 0}, []))


@needs_chrome
class HostedPageBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = RepoCase()
        case.setUp()
        cls.addClassCleanup(case.doCleanups)
        case.write(FULL_FILES)
        case.write({"Draw.md": DIAGRAMS}, case.tmp / "w")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name)
        page = cls.site / "index.html"
        page.write_text(HOST_PAGE, encoding="utf-8")
        options = SiteOptions(host_page=page, guides=read_guides(case.tmp / "w"))
        build_site(read_repository(case.root, "acme/tools"), cls.site, options)

    def run_hosted(self, path: str, script: str) -> dict:
        out = run_page(CHROME, self.site / path, script, before_site_script=ERRORS)
        self.assertNotIn("error", out)
        return out

    def test_a_diagram_that_could_load_something_stays_as_code(self):
        out = self.run_hosted("guides/Draw.html", HOSTED)

        self.assertEqual(
            (out["diagrams"], out["policies"]), (["directive", "sequence", "harmless"], 0)
        )

    def test_the_slash_key_stays_the_hosts_where_there_is_no_search_box(self):
        out = self.run_hosted("plugins/bar.html", HOSTED)

        self.assertEqual((out["box"], out["hidden"], out["failed"]), (False, False, []))

    def test_the_slash_key_reaches_the_search_box_while_it_is_shown(self):
        out = self.run_hosted("index.html", HOSTED)

        self.assertEqual((out["slash"], out["focused"]), (True, True))
        self.assertEqual((out["hidden"], out["failed"]), (False, []))

    def test_the_rules_and_the_controls_of_the_host_stay_apart(self):
        out = self.run_hosted("skills/cafe.brew.html", THEME)

        self.assertEqual((out["space"], out["codeBorder"]), ("normal", "0px"))
        self.assertEqual((out["font"], out["theirs"]), ("Courier", "theirs"))

    def test_the_theme_follows_the_mark_of_the_host(self):
        out = self.run_hosted("skills/cafe.brew.html", THEME)

        self.assertEqual((out["scheme"], out["darkScheme"]), (["light"] * 2, ["dark"] * 2))

    def test_an_anchor_of_the_host_is_not_removed_from_the_address(self):
        out = self.run_hosted("flow.html", ANCHOR)

        self.assertEqual(out["hashes"], ["#view=list", "#a=host"])


if __name__ == "__main__":
    unittest.main()
