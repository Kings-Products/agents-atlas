import contextlib
import io
import json

from agents_atlas.cli import main
from helpers import PLUGIN, RepoCase, manifest, marketplace, skill


class CliTests(RepoCase):
    def run_cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(args))
            except SystemExit as exit_:
                code = exit_.code
        return code, out.getvalue(), err.getvalue()

    def test_inspect_prints_the_model(self):
        self.write({PLUGIN: manifest()})

        code, out, _ = self.run_cli("inspect", str(self.root), "--repository", "a/b")

        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["repository"], "a/b")

    def test_skill_folders_with_nothing_to_list_and_no_plugin_are_a_usage_error(self):
        self.write({"agents-atlas.yml": "skills: [{path: a}]", "a/notes.md": "x"})
        site = self.tmp / "site"

        for args in (("inspect",), ("build", "-o", str(site))):
            with self.subTest(command=args[0]):
                code, out, err = self.run_cli(*args, str(self.root))

                self.assertEqual((code, out), (2, ""))
                self.assertIn("no plugin, and no skill to list", err)
        self.assertFalse(site.exists())

    def test_output_and_plugin_path_options_are_used(self):
        remote = {"name": "far", "source": {"source": "github", "repo": "a/far"}}
        self.write({".claude-plugin/marketplace.json": marketplace(remote)})
        self.write({"skills/brew/SKILL.md": skill()}, self.tmp / "far")
        output = self.tmp / "model.json"

        code, _, _ = self.run_cli(
            "inspect", str(self.root), "-o", str(output), "--plugin-path", f"far={self.tmp / 'far'}"
        )

        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.read_text())["plugins"][0]["skills"][0]["name"], "brew")

    def test_a_base_url_is_a_web_address_or_a_path_from_the_root(self):
        self.write({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})
        for value, code in (("https://a.test/x", 0), ("/x", 0), ("", 0), ("x", 2), ("ftp://a", 2)):
            with self.subTest(value=value):
                found, _, _ = self.run_cli(
                    "build", str(self.root), "-o", str(self.tmp / "s"), f"--base-url={value}"
                )

                self.assertEqual(found, code)

    def test_build_writes_the_site_and_counts_its_pages(self):
        self.write({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})
        output = self.tmp / "site"

        code, _, err = self.run_cli(
            "build", str(self.root), "-o", str(output), "--site-name", "Mine"
        )

        self.assertEqual(code, 0)
        self.assertIn("5 pages written", err)
        self.assertIn("Mine", (output / "index.html").read_text(encoding="utf-8"))

    def test_build_takes_the_guides_folder_and_reports_what_it_left_out(self):
        self.write({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})
        self.write({"_Sidebar.md": "[A](A)\n", "A.md": "A.\n", "B.md": "B.\n"}, self.tmp / "wiki")
        output = self.tmp / "site"

        code, _, err = self.run_cli(
            "build", str(self.root), "-o", str(output), "--guides", str(self.tmp / "wiki")
        )

        self.assertEqual(code, 0)
        self.assertIn("guides: B.md: not listed in _Sidebar.md", err)
        self.assertIn("7 pages written", err)
        self.assertTrue((output / "guides" / "A.html").is_file())

    def test_build_attaches_pages_of_the_guides_option_to_items(self):
        self.write(
            {
                PLUGIN: manifest(),
                "skills/brew/SKILL.md": skill(),
                "agents-atlas.yml": "guides: {path: unused, attach: {brew: A, tea: A}}\n",
            }
        )
        self.write({"A.md": "A.\n"}, self.tmp / "wiki")
        output = self.tmp / "site"

        code, _, err = self.run_cli(
            "build", str(self.root), "-o", str(output), "--guides", str(self.tmp / "wiki")
        )

        self.assertEqual(code, 0)
        self.assertIn("guides: agents-atlas.yml: guides.attach: 'tea' names no skill", err)
        page = (output / "skills" / "brew.html").read_text(encoding="utf-8")
        self.assertIn('<section id="doc-a">', page)

    def test_guides_without_a_path_come_from_the_option_or_stop_the_build(self):
        self.write({PLUGIN: manifest(), "agents-atlas.yml": "guides: {home: false}\n"})
        self.write({"A.md": "A.\n"}, self.tmp / "wiki")
        build = ("build", str(self.root), "-o", str(self.tmp / "site"))

        code, _, err = self.run_cli(*build)

        self.assertEqual(code, 2)
        self.assertIn("guides has no path; set guides.path or pass --guides", err)

        code, _, _ = self.run_cli(*build, "--guides", str(self.tmp / "wiki"))

        self.assertEqual(code, 0)
        self.assertTrue((self.tmp / "site" / "guides" / "A.html").is_file())
        self.assertEqual(self.run_cli("inspect", str(self.root))[0], 0)

    def test_a_missing_guides_folder_is_a_usage_error(self):
        self.write({PLUGIN: manifest(), "agents-atlas.yml": "guides: {path: nowhere}\n"})

        code, _, err = self.run_cli("build", str(self.root), "-o", str(self.tmp / "site"))

        self.assertEqual(code, 2)
        self.assertIn("agents-atlas: guides.path: 'nowhere'", err)

    def test_inspect_does_not_need_the_guides(self):
        self.write({PLUGIN: manifest(), "agents-atlas.yml": "guides: {path: nowhere}\n"})

        code, out, _ = self.run_cli("inspect", str(self.root))

        self.assertEqual(code, 0)
        self.assertNotIn("guides", json.loads(out))

    def test_build_publishes_the_text_of_the_site_unless_the_config_turns_it_off(self):
        for config, published in (("", True), ("llms: false\n", False)):
            with self.subTest(config=config):
                self.write({PLUGIN: manifest(), "agents-atlas.yml": config})
                site = self.tmp / f"site-{published}"

                code, _, _ = self.run_cli("build", str(self.root), "-o", str(site))

                self.assertEqual(code, 0)
                self.assertEqual((site / "llms.txt").is_file(), published)

    def test_build_uses_the_icon_of_the_config(self):
        self.write({PLUGIN: manifest(), "agents-atlas.yml": "icon: icon.png\n"})
        (self.root / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\nrest")

        code, _, _ = self.run_cli("build", str(self.root), "-o", str(self.tmp / "site"))

        self.assertEqual(code, 0)
        page = (self.tmp / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn('type="image/png"', page)
        self.assertIn('href="data:image/png;base64,', page)

    def test_a_missing_icon_is_a_usage_error_of_build_only(self):
        self.write({PLUGIN: manifest(), "agents-atlas.yml": "icon: nowhere.svg\n"})

        code, _, err = self.run_cli("build", str(self.root), "-o", str(self.tmp / "site"))
        inspected, out, _ = self.run_cli("inspect", str(self.root))

        self.assertEqual(code, 2)
        self.assertIn("agents-atlas: icon: 'nowhere.svg': file not found", err)
        self.assertEqual(inspected, 0)
        self.assertNotIn("icon", json.loads(out))

    def test_build_refuses_an_unknown_style_and_the_repository_as_output(self):
        self.write({PLUGIN: manifest()})
        for args in (("-o", str(self.tmp / "s"), "--style", "nope"), ("-o", str(self.root))):
            with self.subTest(args=args):
                code, _, _ = self.run_cli("build", str(self.root), *args)

                self.assertEqual(code, 2)

    def test_build_writes_the_site_inside_a_host_page(self):
        self.write({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})
        page = self.tmp / "web" / "index.html"
        self.write({"index.html": "<body><!-- agents-atlas:content --></body>"}, page.parent)
        args = ("build", str(self.root), "-o", str(page.parent), "--host-page", str(page))

        code, _, err = self.run_cli(*args)

        self.assertEqual(code, 0, err)
        self.assertIn('class="agents-atlas', page.read_text(encoding="utf-8"))
        self.assertIn("no menu added", err)

    def test_a_missing_host_page_is_a_usage_error(self):
        self.write({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})
        out = str(self.tmp / "web")

        code, _, err = self.run_cli(
            "build", str(self.root), "-o", out, "--host-page", f"{out}/index.html"
        )

        self.assertEqual(code, 2)
        self.assertIn("was not found", err)

    def test_usage_errors_exit_with_2(self):
        self.write({"agents-atlas.yml": "nope: 1"})
        cases = (
            ("inspect", str(self.tmp / "missing")),
            ("inspect", str(self.root)),
            ("inspect", str(self.root), "--repository", "bad"),
            ("inspect", str(self.root), "--plugin-path", "bad"),
        )
        for args in cases:
            with self.subTest(args=args):
                code, _, err = self.run_cli(*args)

                self.assertEqual(code, 2)
                self.assertTrue(err)

    def test_an_output_that_cannot_be_written_exits_with_1(self):
        self.write({PLUGIN: manifest()})

        code, _, err = self.run_cli("inspect", str(self.root), "-o", str(self.tmp))

        self.assertEqual(code, 1)
        self.assertIn("cannot write", err)
