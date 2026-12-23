import unittest
from dataclasses import FrozenInstanceError

from agents_atlas.render import OptionsError, SiteOptions
from agents_atlas.render._options import Style


class SiteOptionsTests(unittest.TestCase):
    def test_the_defaults_change_nothing(self):
        options = SiteOptions()

        self.assertEqual(
            (options.style, options.site_name, options.base_url), (Style.DEFAULT, None, None)
        )

    def test_options_cannot_be_changed_during_a_build(self):
        with self.assertRaises(FrozenInstanceError):
            SiteOptions().site_name = "x"

    def test_a_refused_option_is_a_value_error(self):
        self.assertTrue(issubclass(OptionsError, ValueError))


if __name__ == "__main__":
    unittest.main()
