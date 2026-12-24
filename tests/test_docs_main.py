import contextlib
import io
import os
import unittest
from unittest import mock

from docs import DocsError
from docs.__main__ import main, prepare

from helpers import RepoCase


class PrepareTests(RepoCase):
    def test_the_sources_and_the_configuration_of_the_site_are_written(self):
        self.write(
            {
                "wiki/_Sidebar.md": "- [[Home|Overview]]\n**Reference**\n- [[Command line|CLI]]\n",
                "wiki/Overview.md": "[cli](CLI)\n",
                "wiki/CLI.md": "# Command line\n\nThe options.\n",
            }
        )

        prepare(self.root / "wiki", self.root)

        index = (self.root / "pages" / "index.md").read_text(encoding="utf-8")
        config = (self.root / "mkdocs.yml").read_text(encoding="utf-8")
        self.assertEqual(index, "[cli](reference/cli.md)\n")
        self.assertIn('nav: [{"Home": "index.md"}, {"Reference": [{"Command line"', config)
        self.assertTrue((self.root / "pages" / "assets" / "docs.css").is_file())

    def test_a_page_without_text_is_refused(self):
        self.write({"wiki/_Sidebar.md": "- [[Home|Overview]]\n", "wiki/Overview.md": "# Home\n"})

        with self.assertRaisesRegex(DocsError, "Overview.md has no text"):
            prepare(self.root / "wiki", self.root)


class MainTests(RepoCase):
    def test_every_build_writes_the_text_copies_and_checks_them(self):
        self.write(
            {
                "wiki/_Sidebar.md": "- [[CLI]]\n- [[Configuration]]\n",
                "wiki/CLI.md": "# Command line\n\nThe options.\n",
                "wiki/Configuration.md": "# Configuration\n\nThe keys.\n",
            }
        )
        build = self.root / "build"

        with (
            mock.patch.dict(os.environ, {"DOCS_WIKI": str(self.root / "wiki")}),
            mock.patch("docs.__main__._BUILD", build),
            mock.patch("docs.__main__._build_site"),
            mock.patch("docs.__main__.checks.check_command_options"),
            mock.patch("docs.__main__.checks.check_config_keys"),
            mock.patch("docs.__main__.checks.check_site_links"),
            mock.patch("docs.__main__.checks.check_text_copies") as check,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            code = main()

        self.assertEqual(code, 0)
        index = (build / "docs-site" / "llms.txt").read_text(encoding="utf-8")
        self.assertTrue(
            index.startswith("# Agents Atlas\n\n> Generates a static reference documentation site")
        )
        self.assertIn("(https://github.com/Kings-Products/agents-atlas).", index)
        self.assertIn("The keys.", index)
        check.assert_called_once()

    def test_a_problem_of_the_wiki_fails_with_its_reason(self):
        errors = io.StringIO()

        with (
            mock.patch.dict(os.environ, {"DOCS_WIKI": str(self.root)}),
            mock.patch("docs.__main__._BUILD", self.root / "build"),
            contextlib.redirect_stderr(errors),
        ):
            code = main()

        self.assertEqual(code, 1)
        self.assertIn("docs: the wiki has no _Sidebar.md", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
