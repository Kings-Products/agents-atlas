import os
import subprocess
import tempfile
import unittest
import zlib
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


class SlowTeardownTests(unittest.TestCase):
    """Chrome that writes its result and then exits with an error, as a loaded machine sees."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.page = Path(tmp.name) / "page.html"
        self.page.write_text("<head></head><body></body>", encoding="utf-8")

    def chrome_that_fails_late(self, stdout: str = "", picture: bytes = b""):
        def headless(executable, page, *flags):
            for flag in flags:
                if picture and flag.startswith("--screenshot="):
                    Path(flag.partition("=")[2]).write_bytes(picture)
            return subprocess.CompletedProcess([], 2, stdout, "Teardown watchdog expired")

        return mock.patch.object(chrome, "_headless", headless)

    def test_a_reported_result_counts(self):
        with self.chrome_that_fails_late('<pre id="smoke-result">{"a": 1}</pre>'):
            self.assertEqual(chrome.run_page("chrome", self.page, ""), {"a": 1})

    def test_a_written_screenshot_counts(self):
        data = zlib.compress(bytes([0, 1, 2, 3]))
        picture = bytes(8) + len(data).to_bytes(4) + b"IDAT" + data + bytes(4)

        with self.chrome_that_fails_late(picture=picture):
            self.assertEqual(chrome.corner_colour("chrome", self.page, ""), (1, 2, 3))

    def test_no_result_is_still_an_error(self):
        with self.chrome_that_fails_late():
            for run in (chrome.run_page, chrome.corner_colour):
                with self.subTest(run=run.__name__), self.assertRaisesRegex(RuntimeError, "exit 2"):
                    run("chrome", self.page, "")


if __name__ == "__main__":
    unittest.main()
