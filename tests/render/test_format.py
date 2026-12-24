import unittest

from agents_atlas.render._format import contents, counted, day, folder_noun, headline, subject
from helpers import MARKETPLACE, marketplace, skill
from render.support import LOOSE_FILES, MIXED_FILES, SiteCase


class HeadlineTests(unittest.TestCase):
    def test_asides_and_what_follows_a_dash_are_left_out(self):
        text = "Finds what fills the disk (caches, models) and frees it \u2014 safely, by number."

        self.assertEqual(headline(text), "Finds what fills the disk and frees it.")

    def test_parentheses_inside_code_stay(self):
        text = "Runs `main (args)` for every file of the folder."

        self.assertEqual(headline(text), text)

    def test_a_cut_that_leaves_too_little_keeps_the_summary(self):
        text = "Brews \u2014 and pours the coffee of the whole team."

        self.assertEqual(headline(text), text)


class DayTests(unittest.TestCase):
    def test_a_text_that_is_not_a_date_gives_none(self):
        self.assertIsNone(day("soon"))
        self.assertEqual(day("2026-01-05").label, "Jan 5, 2026")


class SkillFolderTextTests(SiteCase):
    def test_contents_counts_plugins_and_folders_apart(self):
        mixed = self.read(MIXED_FILES).plugins
        loose = self.read().plugins[1:]

        self.assertEqual(contents(mixed), "1 plugin, 2 skill folders")
        self.assertEqual(contents(loose[:1]), "1 skill folder")

    def test_a_folder_with_commands_and_no_agents_is_not_a_skill_folder(self):
        files = {
            "agents-atlas.yml": "slash_commands: [{path: a}]",
            "a/go.md": "Go.\n",
        }

        self.assertEqual(folder_noun(self.read(files).plugins), "folder")

    def test_folders_beside_a_marketplace_are_of_the_repository(self):
        files = {**LOOSE_FILES, MARKETPLACE: marketplace(name="shop")}

        self.assertEqual(subject(self.read(files)), "this repository")

    def test_a_lone_folder_is_not_called_a_plugin(self):
        model = self.read(
            {"agents-atlas.yml": "skills: [{path: a}]", "a/brew/SKILL.md": skill("brew")}
        )

        self.assertEqual(subject(model), "this repository")


class CountedTests(unittest.TestCase):
    def test_a_count_of_zero_is_left_out(self):
        counts = [(2, "skill"), (0, "agent"), (1, "command")]

        self.assertEqual(counted(counts), ["2 skills", "1 command"])

    def test_no_entry_at_all_is_not_counted(self):
        self.assertEqual(contents([]), "")


if __name__ == "__main__":
    unittest.main()
