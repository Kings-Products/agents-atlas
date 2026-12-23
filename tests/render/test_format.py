import unittest

from agents_atlas.render._format import day, headline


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


if __name__ == "__main__":
    unittest.main()
