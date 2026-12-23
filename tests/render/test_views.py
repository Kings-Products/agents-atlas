import unittest
from pathlib import Path

from agents_atlas.render._views import SectionId, model_view

TEMPLATES = Path(__file__).parents[2] / "src" / "agents_atlas" / "render" / "templates"


class ViewTests(unittest.TestCase):
    def test_every_section_has_its_template(self):
        drawn = {path.stem for path in (TEMPLATES / "sections").glob("*.html")} - {"evidence"}

        self.assertEqual({str(ident) for ident in SectionId}, drawn)

    def test_a_model_has_the_icon_of_its_maker(self):
        self.assertEqual(model_view("opus").logo, "claude")
        self.assertIsNone(model_view("local-llama").logo)
        self.assertIsNone(model_view(" Inherit ").name)
        self.assertIsNone(model_view(None).name)


if __name__ == "__main__":
    unittest.main()
