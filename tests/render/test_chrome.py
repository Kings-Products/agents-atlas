import os
import unittest
from pathlib import Path
from unittest import mock

from render import chrome


class NeedsChromeTests(unittest.TestCase):
    def decorated(self, environment: dict[str, str]):
        class Sample(unittest.TestCase):
            pass

        with (
            mock.patch.object(chrome, "find_chrome", return_value=None),
            mock.patch.dict(os.environ, environment, clear=True),
        ):
            return chrome.needs_chrome(Sample)

    def test_without_a_browser_the_tests_are_skipped(self):
        self.assertTrue(getattr(self.decorated({}), "__unittest_skip__", False))

    def test_under_ci_they_run_and_fail_without_one(self):
        self.assertFalse(getattr(self.decorated({"CI": "true"}), "__unittest_skip__", False))
        with self.assertRaisesRegex(RuntimeError, "No Chrome"):
            chrome.run_page(None, Path("page.html"), "")


if __name__ == "__main__":
    unittest.main()
