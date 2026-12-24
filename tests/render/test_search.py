import unittest

from helpers import PLUGIN, manifest, skill
from render.support import (
    COMMAND_FILES,
    FOLDER_COMMAND_FILES,
    LOOSE_FILES,
    RICH_FILES,
    SiteCase,
    search_data,
)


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

    def test_a_skill_folder_has_an_entry_that_is_not_a_plugin(self):
        entries = {e["n"]: e for e in search_data(self.build(LOOSE_FILES))}

        folder = entries["Design templates"]
        self.assertEqual(
            (folder["k"], folder["p"], folder["u"]),
            ("folder", "Skill folder", "folders/Design-templates.html"),
        )
        self.assertEqual(entries["card-grid"]["g"], folder["u"])


class CommandSearchTests(SiteCase):
    def test_a_command_is_found_by_its_call(self):
        entries = search_data(self.build(COMMAND_FILES))

        found = next(entry for entry in entries if entry["k"] == "command")
        self.assertEqual((found["n"], found["u"]), ("order", "commands/order.html"))
        self.assertIn("/cafe:order", found["t"])
        self.assertEqual([e["s"] for e in entries if e["k"] == "script"], ["Used by order"])

    def test_a_command_of_no_plugin_is_found_by_its_name_alone(self):
        entries = search_data(self.build(FOLDER_COMMAND_FILES))

        found = next(entry for entry in entries if entry["k"] == "command")
        self.assertEqual(found["t"], "Migrates. /db:migrate")


if __name__ == "__main__":
    unittest.main()
