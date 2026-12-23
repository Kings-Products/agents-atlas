import unittest

from helpers import PLUGIN, manifest, skill
from render.support import RICH_FILES, SiteCase, search_data


class SearchDataTests(SiteCase):
    def test_every_plugin_item_and_script_has_an_entry(self):
        entries = {(e["k"], e["n"]): e for e in search_data(self.build(RICH_FILES))}

        self.assertEqual(entries["plugin", "pack"]["u"], "plugins/pack.html")
        self.assertIn("pack it", entries["skill", "pack-it"]["t"])
        self.assertEqual(entries["agent", "weigher"]["g"], "plugins/pack.html")
        self.assertEqual(entries["script", "kit seal"]["s"], "Used by pack-it")

    def test_text_cannot_end_the_script_or_break_its_line(self):
        site = self.build(
            {
                PLUGIN: manifest("solo", description="a </script> b \u2028 c \u2029 d"),
                "skills/s/SKILL.md": skill("s"),
            }
        )

        text = (site / "assets" / "data.js").read_text(encoding="utf-8")

        for forbidden in ("</", "\u2028", "\u2029"):
            self.assertNotIn(forbidden, text)
        self.assertIn("\u2028", search_data(site)[0]["t"])


if __name__ == "__main__":
    unittest.main()
