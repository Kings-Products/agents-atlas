import tempfile
import unittest
from pathlib import Path

from agents_atlas import read_repository
from agents_atlas.render import build_site
from helpers import RepoCase
from render.chrome import find_chrome, run_page
from render.support import FULL_FILES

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


@unittest.skipUnless(CHROME, "no Chrome on this machine")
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


if __name__ == "__main__":
    unittest.main()
