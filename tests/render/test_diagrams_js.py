import hashlib
import tempfile
import unittest
from pathlib import Path

from agents_atlas import read_repository
from agents_atlas.render import SiteOptions, build_site
from agents_atlas.render._wiki import load_guides
from helpers import RepoCase
from render.chrome import find_chrome, needs_chrome, run_page
from render.support import FULL_FILES, SiteCase, read_page, search_data

CHROME = find_chrome()
RENDER = Path(__file__).parents[2] / "src/agents_atlas/render"

# The file of the Mermaid release that is shipped; CONTRIBUTING.md says how to change both.
MERMAID_VERSION = "12.4.1"
MERMAID_SHA256 = "9b5293fd4b93ee841010d1089147c585d2a29a7f9605070d2a0d8d3c32f90820"

FLOW = """```mermaid
flowchart LR
  A[Read] --> B{Works?}
  B -- yes --> C[Save the source to the list of sources] --> D[Read it again tomorrow]
  B -- no --> E[Reverse engineering] --> F[Playwright] --> G[Browser] --> H[Give up]
  class C highlight
```
"""
# What only the full build of Mermaid draws.
NEW = r"""```mermaid
mindmap
  root((Sweep))
    Read
    Save
    Sort
    Send
```

```mermaid
architecture-beta
  group shop(cloud)[Shop]
  service api(server)[Service] in shop
  service db(database)[Orders] in shop
  service mail(logos:mailer)[Mailer] in shop
  api:R --> L:db
  api:B --> T:mail
```

```mermaid
flowchart LR
  A["$$\frac{a}{b}$$"] -->|"$$x^2$$"| B[Plain]
  B --> H[Serve it warm]
  class H highlight
  style B fill:#000080
  subgraph s [Dark title]
    C["$$c$$"]
  end
  style s fill:#000080
```

```mermaid
sequenceDiagram
  A->>B: $$x^2$$
```

```mermaid
flowchart-elk LR
  A[Read the list] --> B[Choose a source] --> C[Save the source] --> D[Read it again tomorrow]
  D --> E[Count what is new] --> F[Tell the owner]
```
"""
# What the new kinds add to try: settings, markup in labels and commands of KaTeX that link or load.
ATTACK = r"""```mermaid
%%{init: {"layout": "elk", "htmlLabels": true, "legacyMathML": true, "forceLegacyMathML": true, "dompurifyConfig": {"ADD_TAGS": ["img"]}}}%%
mindmap
  root((r))
    a["<img src=http://127.0.0.1:9/m.png onerror=window.PWN=1>"]
```

```mermaid
architecture-beta
  service a "<img src=http://127.0.0.1:9/a.png onerror=window.PWN=1><video poster=http://127.0.0.1:9/v.png></video>"[x]
```

```mermaid
flowchart LR
  A["$$\href{javascript:window.PWN=1}{a} \url{http://127.0.0.1:9/u} \includegraphics{http://127.0.0.1:9/k.png} \htmlClass{skip}{b} \htmlData{x=1}{c}$$"]
  B["<img src=http://127.0.0.1:9/b.png><form><input type=image src=http://127.0.0.1:9/f.png></form><a href='https://example.org/no'>go</a>"]
  C["<div class='skip' style='position:fixed !important;top:0'>over</div>"]
  D["<table background=http://127.0.0.1:9/t.png><tr><td>t</td></tr></table><span data-copy='curl example.org'>Click me</span>"]
  A --> B --> C --> D
```

```mermaid
---
config:
  layout: elk
  legacyMathML: true
---
flowchart LR
  A["$$a$$"] --> B
```

```mermaid
%%{init: {"securityLevel": "loose", "htmlLabels": true, "secure": [], "themeCSS": "svg{outline:red solid 9px}", "elk": {"mergeEdges": true}}}%%
flowchart-elk LR
  A["<img src=http://127.0.0.1:9/e.png onerror=window.PWN=1>"] --> B[link] --> C[strong]
  A --> C
  click A href "javascript:window.PWN=1"
  click B href "https://example.com/ok"
  class C highlight
```

```mermaid
stateDiagram-v2
  A --> B
```

```mermaid
sequenceDiagram
  A->>B: $%%{x}%%$x$$ <form><input><button>b</button><select></select><textarea></textarea></form>
```

```mermaid
eventmodeling

tf 01 ui Cart { a: <form><input><button>Sign in</button></form> }
```
"""
BROKEN = "```mermaid\nflowchart LR\n  A[Open --> ((B\n```\n"
HUGE = "```mermaid\nflowchart LR\n" + "  a --> b\n" * 6000 + "```\n"
DENSE = "```mermaid\nmindmap\n  root((r))\n" + "    leaf\n" * 250 + "```\n"
# Nothing listens on port 9: what matters is that the browser is never asked to load from it.
HOSTILE = """```mermaid
%%{init: {"securityLevel": "loose", "htmlLabels": true, "secure": [], "themeCSS": "svg{outline:red solid 9px}"}}%%
flowchart LR
  A["<img src=http://127.0.0.1:9/a.png onerror=window.PWN=1>"] --> B["<script>window.PWN=1</script>"]
  B --> C[link] --> D[web]
  click A href "javascript:window.PWN=1"
  click B callback
  click C href "file:///etc/passwd"
  click D href "https://example.com/ok"
```
"""
# A group a line enters from above, labels in groups, colours a text would not be read on, a chart
# of dates, a link, and what tries to loosen the settings.
LOOK = """```mermaid
%%{init: {"securityLevel": "loose", "secure": [], "themeCSS": "* { stroke-dasharray: 9 9 }"}}%%
flowchart TB
  X --> a
  subgraph s [A title far longer than what is under it]
    a -- yes --> b
  end
  b -- no --> c[navy]
  subgraph d [Dark]
    e[see through] --> f
  end
  c --> e
  style c fill:#000080
  style d fill:#111111
  style e fill:#ffffff22
  click X href "https://example.com/ok"
```

```mermaid
sequenceDiagram
  box rgb(20, 20, 20) Dark box
  participant A
  end
  rect rgb(20, 20, 20)
    alt is yes
    A->>B: in the dark
    else is no
    A->>B: also dark
    end
  end
```

```mermaid
gantt
  dateFormat YYYY-MM-DD
  section A
  First :a1, 2026-01-01, 90d
```

```mermaid
flowchart LR
  A@{ img: "http://127.0.0.1:9/shape.png", label: "x", h: 60 } --> B
```

```mermaid
pie
  "Script" : 40
  "Browser" : 10
```

```mermaid
gitGraph
  commit
  branch dev
  commit
```
"""
TAGS = '```mermaid\nflowchart LR\n  A["Use the <form> or <button>Save</button> or <img> tag"] --> B\n```\n'
GRAPH = " LR\n  A --> B{x}\n  B --> C --> D\n  B --> E --> D\n  A --> D\n```\n"
ELK = f"```mermaid\nflowchart{GRAPH}\n```mermaid\nflowchart-elk{GRAPH}"
WIKI = {
    "Look.md": f"# Look\n\n{LOOK}",
    "Home.md": f"# Home\n\n{FLOW}\n{BROKEN}\n{HOSTILE}\n{HUGE}\n{DENSE}",
    "New.md": f"# New\n\n{NEW}",
    "Attack.md": f"# Attack\n\n{ATTACK}",
    "Plain.md": "# Plain\n\nText.\n",
    "Tags.md": f"# Tags\n\n{TAGS}",
    "Elk.md": f"# Elk\n\n{ELK}",
}

# Stands in for what tells site.js that a diagram is near: headless Chrome may draw no frame,
# and then it is never told.
NEAR = """
window.IntersectionObserver = class {
  constructor(seen) { this.seen = seen; }
  observe(target) {
    setTimeout(() => this.done || this.seen([{ isIntersecting: true, target }], this));
  }
  unobserve() {}
  disconnect() { this.done = true; }
};
window.blocked = [];
addEventListener('securitypolicyviolation', (event) => window.blocked.push(event.effectiveDirective));
let library;
Object.defineProperty(window, 'mermaid', { configurable: true, get: () => library, set(real) {
  library = { ...real,
    initialize(config) { window.CONFIG = config; real.initialize(config); },
    async render(...args) {
      const drawn = await real.render(...args);
      return { ...drawn, svg: drawn.svg.replace(/<\\/svg>\\s*$/, `${window.EXTRA || ''}</svg>`) };
    },
  };
} });
"""
# What Mermaid is made to hand over, as if it had let it through.
EXTRA = """window.EXTRA = '<a href="javascript:window.PWN=1" onclick="window.PWN=1"><text>k</text></a>'
  + '<a href="../secret.html"><text>l</text></a><image href="http://127.0.0.1:9/i.png"/>'
  + '<script>window.PWN=1</scr' + 'ipt><style>@import "http://127.0.0.1:9/i.css";'
  + ' .zz { fill: url(http://127.0.0.1:9/z.svg#a) }</style>'
  + '<rect class="zz" style="fill: url(//127.0.0.1:9/q.png)" onload="window.PWN=1"/>';
"""

LOOK_SCRIPT = """
for (let i = 0; i < 70 && document.querySelectorAll('figure.diagram .dg-foot .code').length < 5; i += 1) await wait(100);
await wait(300);
const [flow, sequence, gantt, pie, git] = [...document.querySelectorAll('figure.diagram')];
const svg = flow.querySelector('.dg-draw svg.lr');
const box = (e) => e.getBoundingClientRect();
const style = (e) => getComputedStyle(e);
const group = (title) => [...svg.querySelectorAll('.cluster')].find((c) => c.textContent.includes(title));
const node = (label) => [...svg.querySelectorAll('.node')].find((n) => n.textContent === label);
const word = (root) => style(root.querySelector('tspan')).fill;
const long = group('A title');
const title = box(long.querySelector('.cluster-label'));
const frame = box(long.querySelector(':scope > rect'));
const scale = box(svg).width / svg.viewBox.baseVal.width;
out.policy = document.querySelector('meta[http-equiv="Content-Security-Policy"]').content;
out.blocked = window.blocked.includes('img-src');
out.code = [...document.querySelectorAll('.md > .code code')].map((c) => c.textContent.includes('img:'));
out.tip = svg.querySelector('marker.dg-open-tip path').getAttribute('d');
out.titleAt = Math.round((title.left - frame.left) / scale);
out.titleCrossed = [...svg.querySelectorAll('.flowchart-link')].some((path) => {
  for (let at = 0; at <= path.getTotalLength(); at += 2) {
    const p = path.getPointAtLength(at).matrixTransform(path.getScreenCTM());
    if (p.x > title.left && p.x < title.right && p.y > title.top && p.y < title.bottom) return true;
  }
  return false;
});
const inside = svg.querySelector('.edgeLabel rect.dg-in-group');
out.backing = !!inside && style(inside).fill === style(long.querySelector(':scope > rect')).fill;
out.words = [word(node('navy')), word(node('see through')), word(group('Dark').querySelector('.cluster-label')),
  style(sequence.querySelector('.messageText')).fill, style(sequence.querySelector('text.text')).fill,
  style(sequence.querySelector('.sectionTitle')).fill];
const ticks = [...gantt.querySelectorAll('.grid .tick text')].map(box);
out.ticks = ticks.length > 1 && ticks.every((t, i) => !i || t.left >= ticks[i - 1].right);
const rect = node('navy').querySelector('rect');
out.sheet = [style(rect).rx, style(svg.querySelector('.flowchart-link')).strokeWidth];
out.dashes = style(rect).strokeDasharray;
/* the labels on slices and branches keep the colour the site writes on its accents */
const probe = document.body.appendChild(document.createElement('i'));
probe.style.color = 'var(--on-accent)';
const fills = (figure, selector) => [...figure.querySelectorAll(selector)].map((e) => getComputedStyle(e).fill);
const labels = [...fills(pie, '.dg-draw text.slice'), ...fills(git, '.dg-draw [class*="branch-label"] tspan')];
out.accent = [labels.length, labels.every((fill) => fill === getComputedStyle(probe).color)];
out.roles = [flow, sequence].map((f) => f.querySelector('.dg-draw svg').getAttribute('role'));
out.settings = [window.CONFIG.securityLevel, window.CONFIG.htmlLabels, window.CONFIG.startOnLoad,
  ['secure', 'securityLevel', 'themeCSS', 'htmlLabels', 'maxTextSize', 'maxEdges']
    .every((key) => window.CONFIG.secure.includes(key)),
  window.mermaid.mermaidAPI.getConfig().securityLevel];
"""

SCRIPT = """
for (let i = 0; i < 70 && document.querySelectorAll('figure.diagram').length < 2; i += 1) await wait(100);
await wait(300);
const figures = [...document.querySelectorAll('figure.diagram')];
const svgs = [...document.querySelectorAll('.dg-draw svg')];
const all = svgs.flatMap((s) => [...s.querySelectorAll('*')]);
const shown = (s) => s.getBoundingClientRect().width > 0;
out.figures = figures.length;
out.broken = [...document.querySelectorAll('.md > .code code')].map((c) => c.textContent.trim());
out.text = figures[0].querySelector('details code').textContent.startsWith('flowchart LR');
out.ways = [...figures[0].querySelectorAll('.dg-draw svg')].filter(shown).map((s) => s.classList.contains('td') ? 'td' : 'lr');
out.name = figures[0].querySelector('.dg-draw svg').getAttribute('aria-label');
out.strong = !!figures[0].querySelector('.node.dg-strong');
out.wide = document.documentElement.scrollWidth <= document.documentElement.clientWidth;
out.forbidden = all.filter((e) => ['script', 'img', 'image', 'iframe'].includes(e.localName)).length;
out.hrefs = all.flatMap((e) => [...e.attributes].filter((a) => a.localName === 'href' || a.name.startsWith('on')).map((a) => a.value));
out.remote = [...document.querySelectorAll('.dg-draw [style], .dg-draw style')]
  .map((e) => (e.localName === 'style' ? e.textContent : e.getAttribute('style')))
  .filter((css) => css.includes('127.0.0.1'));
out.outline = svgs.some((s) => getComputedStyle(s).outlineStyle !== 'none');
out.pwn = window.PWN || 0;
out.policy = !!document.querySelector('meta[http-equiv="Content-Security-Policy"]');
const ids = svgs.map((s) => s.id);
out.unique = new Set(ids).size === ids.length;
const button = figures[0].querySelector('.dg-open');
if (!button.hidden) {
  button.click();
  const dialog = document.querySelector('dialog');
  out.open = dialog.open;
  /* the window gets narrow while the drawing is away: it is laid out again when it is back */
  document.querySelector('.doc-body').style.width = '300px';
  dialog.close();
  /* headless Chrome draws no frame here, and `close` is only sent with one */
  dialog.dispatchEvent(new Event('close'));
  out.back = !document.querySelector("dialog") && document.activeElement === button;
  await wait(500);
  out.focus = document.activeElement.localName;
  out.refit = [...figures[0].querySelectorAll('.dg-draw svg')].filter(shown).map((s) => s.classList.contains('td'));
}
const before = document.querySelector('.dg-draw svg').id;
document.querySelector('[data-theme-btn]').click();
for (let i = 0; i < 40 && document.querySelector('.dg-draw svg').id === before; i += 1) await wait(100);
out.redrawn = document.querySelector('.dg-draw svg').id !== before;
"""

NEW_SCRIPT = """
for (let i = 0; i < 70 && document.querySelectorAll('figure.diagram').length < 5; i += 1) await wait(100);
await wait(300);
const look = () => {
  const [mind, plan, formula, sequence] = [...document.querySelectorAll('figure.diagram .dg-draw svg.lr')];
  const probe = document.body.appendChild(document.createElement('i'));
  const token = (name) => { probe.style.color = `var(${name})`; return getComputedStyle(probe).color; };
  const style = (svg, selector) => { const e = svg.querySelector(selector); if (!e) throw selector; return getComputedStyle(e); };
  return [
    style(mind, '.section-root circle').fill === token('--accent'),
    style(mind, '.section-root text').fill === token('--on-accent'),
    style(mind, '.mindmap-node:not(.section-root) path').fill === token('--bg'),
    style(mind, '.mindmap-node:not(.section-root) text').fill === token('--text'),
    style(plan, '.architecture-groups .node-bkg').stroke === token('--strong'),
    style(plan, '.architecture-service text').fill === token('--text'),
    style(plan, '.edge').stroke === token('--wire'),
    style(plan, '.architecture-service svg rect').fill === token('--muted'),
    style(formula, '.node foreignObject math').color === token('--text'),
    !!sequence.querySelector('foreignObject math'),
    /* on a box its author made navy, the words of a label of HTML are light in both themes */
    getComputedStyle([...formula.querySelectorAll('.node foreignObject span')]
      .find((s) => s.textContent === 'Plain')).color.match(/\\d+/g).every((v) => v > 200),
    /* the muted title of the light theme would be lost on navy; that of the dark one is not */
    getComputedStyle(formula.querySelector('.cluster-label foreignObject span')).color
      .match(/\\d+/g).every((v) => v > 150),
    getComputedStyle([...formula.querySelectorAll('.node foreignObject span')]
      .find((s) => s.textContent === 'Plain')).fontWeight === '400',
  ];
};
out.figures = document.querySelectorAll('figure.diagram').length;
/* a strong label of HTML is not cut off by the box it was measured for */
const strong = document.querySelector('.dg-draw .node.dg-strong foreignObject');
const words = document.createRange();
words.selectNodeContents(strong);
const inside = words.getBoundingClientRect();
const room = strong.getBoundingClientRect();
out.whole = inside.width <= room.width + 0.5 && inside.height <= room.height + 0.5;
out.down = !![...document.querySelectorAll('figure.diagram')][4].querySelector('.dg-draw > svg.td');
const all = [...document.querySelectorAll('.dg-draw svg')];
const line = document.querySelector('.dg-draw .messageLine0');
out.clear = line.getBoundingClientRect().top - line.previousElementSibling.getBoundingClientRect().bottom >= 3;
out.math = [...document.querySelectorAll('.dg-draw math')].length;
out.unknown = [...all[1].querySelectorAll('text')].some((e) => e.textContent === '?');
out.formulaText = all[2].textContent.includes('$$');
out.look = look();
/* branches on every side of the root, not the rows of a layered drawing */
const rows = [...all[0].querySelectorAll('.mindmap-node')].map((n) => n.getBoundingClientRect().top);
out.radial = Math.min(...rows) < rows[0] && Math.max(...rows) > rows[0];
document.querySelector('[data-theme-btn]').click();
await wait(1500);
out.other = look();
out.wide = document.documentElement.scrollWidth <= document.documentElement.clientWidth;
out.blocked = window.blocked;
"""

ATTACK_SCRIPT = """
for (let i = 0; i < 70 && document.querySelectorAll('figure.diagram').length < 8; i += 1) await wait(100);
await wait(500);
const all = [...document.querySelectorAll('.dg-draw svg, .dg-draw svg *')];
out.figures = document.querySelectorAll('figure.diagram').length;
out.code = [...document.querySelectorAll('.md > .code code')].map((c) => c.textContent.split('\\n')[0]);
out.forbidden = all.filter((e) => ['script', 'img', 'image', 'iframe', 'video', 'form', 'input', 'button', 'textarea', 'select'].includes(e.localName)).length;
out.linked = all.flatMap((e) => [...e.attributes].filter((a) => ['href', 'src', 'poster'].includes(a.localName) && !a.value.startsWith('#'))
  .map((a) => a.value));
out.over = [...document.querySelectorAll('.dg-draw foreignObject *')].some((e) => getComputedStyle(e).position !== 'static');
out.classes = !!document.querySelector('.dg-draw math .skip, .dg-draw math[data-x], .dg-draw math [data-x]');
out.blocked = window.blocked;
out.pwn = window.PWN || 0;
const elk = [...document.querySelectorAll('figure.diagram')]
  .find((f) => f.querySelector('details code').textContent.includes('flowchart-elk'));
out.elk = [
  getComputedStyle(elk.querySelector('.dg-draw svg')).outlineStyle,
  [...elk.querySelectorAll('.dg-draw a')].map((a) => a.getAttribute('href') || a.getAttribute('xlink:href')).filter(Boolean),
  !!elk.querySelector('.node.dg-strong'),
  elk.querySelector('marker.dg-open-tip path').getAttribute('d'),
];
/* the layout each source would be drawn with */
const layouts = new Set();
for (const code of document.querySelectorAll('figure.diagram details code')) {
  await window.mermaid.parse(code.textContent);
  layouts.add(window.mermaid.mermaidAPI.getConfig().layout);
}
out.layouts = [...layouts].sort();
/* a click in a label is not a click on a button of the site */
const span = [...document.querySelectorAll('.dg-draw foreignObject span')].find((s) => s.textContent === 'Click me');
span.click();
await wait(300);
out.copy = [!!document.querySelector('.dg-draw [data-copy]'), span.textContent];
"""


class VendoredMermaidTests(unittest.TestCase):
    def test_the_shipped_file_is_the_recorded_release_unchanged(self):
        data = (RENDER / "static/vendor/mermaid.min.js").read_bytes()

        self.assertEqual(hashlib.sha256(data).hexdigest(), MERMAID_SHA256)
        self.assertIn(f'"{MERMAID_VERSION}"'.encode(), data)

    def test_the_recorded_release_is_the_one_the_notices_name(self):
        for path in (RENDER.parents[2] / "NOTICE", RENDER / "licenses/mermaid-bundled.txt"):
            with self.subTest(path=path.name):
                self.assertIn(f"Mermaid {MERMAID_VERSION}", path.read_text(encoding="utf-8"))


class DiagramSiteTests(SiteCase):
    def site_of(self, wiki, config="guides:\n  path: unused\n"):
        folder = self.tmp / "wiki"
        self.write(wiki, folder)
        self.write({"agents-atlas.yml": config})
        model = self.read(FULL_FILES, repository="acme/tools")
        guides = load_guides(self.root, None, folder, model.plugins)
        return self.build_model(model, guides=guides)

    def test_a_site_with_a_diagram_ships_mermaid_and_its_licences(self):
        site = self.site_of(WIKI)

        for name in ("mermaid.min.js", "diagrams.js", "diagrams.css", "licenses/mermaid.txt"):
            self.assertTrue((site / "assets" / name).is_file(), name)
        self.assertIn("assets/diagrams.css", "".join(read_page(site, "index.html").hrefs()))

    def test_a_site_without_a_diagram_has_nothing_of_mermaid(self):
        site = self.site_of({"Home.md": "# Home\n\n```bash\nls\n```\n"})

        self.assertEqual([p.name for p in site.rglob("*") if "mermaid" in p.name], [])
        self.assertEqual(list(site.rglob("diagrams.*")), [])

    def test_a_page_attached_to_an_item_is_marked_to_be_drawn(self):
        config = "guides:\n  path: unused\n  attach:\n    taste: How\n"

        site = self.site_of({"How.md": f"# How\n\n{FLOW}"}, config)

        page = next(site.rglob("taste.html")).read_text(encoding="utf-8")
        self.assertIn("data-diagram", page)
        self.assertTrue((site / "assets/mermaid.min.js").is_file())

    def test_the_bodies_of_skills_keep_the_diagram_as_code(self):
        files = {**FULL_FILES, "cafe/skills/taste/SKILL.md": "---\nname: taste\n---\n\n" + FLOW}

        site = self.build(files)

        page = next(site.rglob("taste.html")).read_text(encoding="utf-8")
        self.assertNotIn("data-diagram", page)
        self.assertEqual(list(site.rglob("mermaid*")), [])

    def test_the_texts_for_ais_and_the_search_keep_to_what_they_had(self):
        site = self.site_of(WIKI)

        self.assertIn(FLOW.strip(), (site / "guides/Home.md").read_text(encoding="utf-8"))
        self.assertNotIn("flowchart", str(search_data(site)))


@needs_chrome
class DiagramBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = RepoCase()
        case.setUp()
        cls.addClassCleanup(case.doCleanups)
        case.write(FULL_FILES)
        case.write(WIKI, case.tmp / "w")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = Path(tmp.name)
        model = read_repository(case.root, "acme/tools")
        guides = load_guides(case.root, None, case.tmp / "w", model.plugins)
        build_site(model, cls.site, SiteOptions(guides=guides))

    def test_diagrams_are_drawn_safely_and_fit_the_width(self):
        for width, way in ((1400, "lr"), (500, "td")):
            with self.subTest(width=width):
                page = self.site / "guides/Home.html"
                out = run_page(CHROME, page, SCRIPT, NEAR, EXTRA, width=width)

                self.assertNotIn("error", out)
                self.assertEqual((out["figures"], out["ways"]), (2, [way]))
                self.assertEqual(
                    [code.split("\n")[0] for code in out["broken"]],
                    ["flowchart LR", "flowchart LR", "mindmap"],
                )
                self.assertTrue(out["text"] and out["strong"] and out["wide"] and out["unique"])
                self.assertTrue(out["policy"] and out["redrawn"])
                self.assertTrue(out["name"].startswith("Flowchart."))
                self.assertEqual((out["pwn"], out["forbidden"], out["outline"]), (0, 0, False))
                self.assertEqual(out["hrefs"], ["https://example.com/ok"])
                self.assertEqual(out["remote"], [])
                if way == "lr":
                    self.assertEqual((out["open"], out["back"], out["refit"]), (True, True, [True]))
                    self.assertEqual(out["focus"], "summary")

    def test_a_page_without_a_diagram_loads_no_mermaid(self):
        script = """
        await wait(500);
        out.scripts = [...document.scripts].filter((s) => /mermaid|diagrams/.test(s.src)).length;
        """

        out = run_page(CHROME, self.site / "guides/Plain.html", script, NEAR)

        self.assertEqual(out, {"scripts": 0})

    def test_mind_maps_architecture_and_formulas_are_drawn_in_both_themes(self):
        for theme, width in (("light", 1400), ("dark", 500)):
            with self.subTest(theme=theme):
                first = f"localStorage.setItem('agents-atlas-theme', '{theme}')"

                out = run_page(
                    CHROME, self.site / "guides/New.html", NEW_SCRIPT, NEAR, first, width=width
                )

                self.assertNotIn("error", out)
                self.assertEqual((out["figures"], out["formulaText"]), (5, False))
                self.assertEqual(out["down"], width == 500)
                self.assertGreaterEqual(out["math"], 3)
                self.assertEqual((out["look"], out["other"]), ([True] * 13, [True] * 13))
                self.assertEqual((out["unknown"], out["wide"], out["blocked"]), (True, True, []))
                self.assertTrue(out["radial"] and out["clear"] and out["whole"])

    def test_the_new_kinds_load_link_and_turn_on_nothing(self):
        out = run_page(CHROME, self.site / "guides/Attack.html", ATTACK_SCRIPT, NEAR)

        self.assertNotIn("error", out)
        self.assertEqual((out["figures"], out["code"]), (8, []))
        self.assertEqual(
            (out["pwn"], out["forbidden"], out["linked"]), (0, 0, ["https://example.com/ok"])
        )
        self.assertEqual((out["over"], out["classes"], out["blocked"]), (False, False, []))
        self.assertEqual(out["elk"], ["none", ["https://example.com/ok"], True, "M2 1L8 5L2 9"])
        self.assertEqual(out["layouts"], ["dagre"])
        self.assertEqual(out["copy"], [False, "Click me"])

    def test_a_formula_stays_as_code_where_the_browser_has_no_mathml(self):
        script = """
        await wait(1500);
        out.code = [...document.querySelectorAll('.md > .code code')].map((c) => c.textContent.split('\\n')[0]);
        """

        out = run_page(
            CHROME, self.site / "guides/New.html", script, NEAR, "delete window.MathMLElement"
        )

        self.assertEqual(out["code"], ["flowchart LR", "sequenceDiagram"])

    def test_a_tag_written_in_a_label_stays_as_text_where_labels_are_not_html(self):
        script = """
        for (let i = 0; i < 70 && !document.querySelector('figure.diagram'); i += 1) await wait(100);
        out.text = document.querySelector('.dg-draw .node').textContent;
        """

        out = run_page(CHROME, self.site / "guides/Tags.html", script, NEAR)

        for tag in ("<form>", "<button>", "<img>"):
            self.assertIn(tag, out["text"])

    def test_flowchart_elk_is_drawn_with_the_layout_of_the_site(self):
        script = """
        for (let i = 0; i < 70 && document.querySelectorAll('figure.diagram').length < 2; i += 1) await wait(100);
        out.lines = [...document.querySelectorAll('.dg-draw > svg.lr')]
          .map((s) => [...s.querySelectorAll('.flowchart-link')].map((p) => p.getAttribute('d')).join());
        """

        out = run_page(CHROME, self.site / "guides/Elk.html", script, NEAR)

        plain, elk = out["lines"]
        self.assertEqual(elk, plain)

    def test_a_text_on_its_own_colour_is_left_alone_in_both_themes(self):
        for theme in ("light", "dark"):
            with self.subTest(theme=theme):
                first = f"localStorage.setItem('agents-atlas-theme', '{theme}')"

                out = run_page(CHROME, self.site / "guides/Look.html", LOOK_SCRIPT, NEAR, first)

                self.assertNotIn("error", out)
                self.assertEqual(out["accent"], [4, True])

    def test_a_diagram_has_the_look_and_the_limits_of_the_site(self):
        light = "localStorage.setItem('agents-atlas-theme', 'light')"

        out = run_page(CHROME, self.site / "guides/Look.html", LOOK_SCRIPT, NEAR, light)

        self.assertNotIn("error", out)
        self.assertEqual(
            out["policy"],
            "script-src 'self' file:; img-src 'self' data: blob: file:; font-src 'self' data: file:; "
            "style-src 'self' 'unsafe-inline' file:; connect-src 'none'; media-src 'none'; "
            "frame-src 'none'; object-src 'none'",
        )
        self.assertEqual((out["blocked"], out["code"]), (True, [True]))
        self.assertEqual(out["tip"], "M2 1L8 5L2 9")
        self.assertEqual((out["titleAt"], out["titleCrossed"], out["backing"]), (14, False, True))
        self.assertEqual(out["words"], ["rgb(255, 255, 255)"] * 6)
        self.assertTrue(out["ticks"])
        self.assertEqual((out["sheet"], out["dashes"]), (["6px", "1.4px"], "none"))
        self.assertEqual(out["roles"], ["group", "img"])
        self.assertEqual(out["settings"], ["strict", False, False, True, "strict"])


if __name__ == "__main__":
    unittest.main()
