import json
import tempfile
from pathlib import Path
from unittest import mock

from agents_atlas.render import OptionsError, SiteOptions, build_site
from agents_atlas.render._output import MANIFEST_NAME
from render.support import FULL_FILES, SiteCase


class OutputFolderTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.model = self.read(FULL_FILES, repository="acme/tools")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name).resolve() / "site"

    def render(self, output: Path | None = None, **options) -> list[str]:
        return build_site(
            self.model, output or self.out, SiteOptions(**options), source_roots=[self.root]
        )

    def drop(self, folder: str) -> None:
        (self.root / folder / "SKILL.md").unlink()
        self.model = self.read(repository="acme/tools")

    def listed(self) -> list[str]:
        manifest = self.out / MANIFEST_NAME
        return json.loads(manifest.read_text(encoding="utf-8"))["files"]

    def test_the_repository_folder_and_its_parents_are_refused_and_left_untouched(self):
        before = self.tree(self.root)

        for folder in (self.root, self.root.parent):
            with self.subTest(folder=folder), self.assertRaises(OptionsError):
                self.render(folder)

        self.assertEqual(self.tree(self.root), before)

    def test_a_folder_that_holds_a_source_file_is_refused(self):
        with self.assertRaisesRegex(OptionsError, "SKILL.md|grinder"):
            self.render(self.root / "cafe")

    def test_a_folder_that_holds_a_file_of_a_local_copy_is_refused(self):
        copy = self.tmp / "far"
        self.write({"skills/brew/SKILL.md": "---\nname: brew\ndescription: x\n---\n"}, copy)
        self.model = self.read(repository="acme/tools", plugin_paths={"far": copy})

        with self.assertRaises(OptionsError):
            build_site(self.model, copy / "skills", source_roots=[self.root, copy])

    def test_a_folder_of_the_repository_that_holds_no_source_is_accepted(self):
        self.render(self.root / "docs" / "site")

        self.assertTrue((self.root / "docs" / "site" / "index.html").is_file())

    def test_a_folder_with_foreign_files_is_refused_and_left_untouched(self):
        self.out.mkdir()
        (self.out / "index.html").write_text("mine", encoding="utf-8")

        with self.assertRaisesRegex(OptionsError, "pick an empty folder"):
            self.render()

        self.assertEqual(self.tree(self.out), {"index.html": b"mine"})

    def test_the_manifest_lists_every_generated_file_and_not_itself(self):
        self.render()

        written = sorted(set(self.tree(self.out)) - {MANIFEST_NAME})
        self.assertEqual(self.listed(), written)

    def test_a_rebuild_removes_the_stale_pages_and_keeps_foreign_files(self):
        self.render()
        (self.out / "CNAME").write_text("docs.example.test", encoding="utf-8")
        self.drop("cafe/skills/taste")

        self.render()

        self.assertFalse((self.out / "skills" / "taste.html").exists())
        self.assertTrue((self.out / "CNAME").is_file())

    def test_a_manifest_entry_outside_the_folder_is_refused_before_anything_is_deleted(self):
        self.render()
        victim = self.out.parent / "victim.txt"
        victim.write_text("keep", encoding="utf-8")
        manifest = self.out / MANIFEST_NAME
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["files"] += ["../victim.txt"]
        manifest.write_text(json.dumps(data), encoding="utf-8")

        with self.assertRaisesRegex(OptionsError, "outside"):
            self.render()

        self.assertTrue(victim.is_file())
        self.assertTrue((self.out / "index.html").is_file())

    def test_a_linked_assets_folder_is_refused_and_nothing_changes(self):
        self.render()
        (self.out / "assets").rename(self.out / "assets-real")
        (self.out / "assets").symlink_to(self.out / "assets-real")
        before = self.tree(self.out)

        with self.assertRaisesRegex(OptionsError, "symbolic link"):
            self.render()

        self.assertEqual(self.tree(self.out), before)

    def test_a_failure_while_rendering_leaves_the_earlier_site_intact(self):
        self.render()
        before = self.tree(self.out)

        with (
            mock.patch("agents_atlas.render._site.build_item_page", side_effect=KeyError("x")),
            self.assertRaises(KeyError),
        ):
            self.render()

        self.assertEqual(self.tree(self.out), before)

    def test_a_style_file_of_the_previous_build_is_read_before_it_is_removed(self):
        css = self.tmp / "theme.css"
        css.write_text(":root { --accent: red; }", encoding="utf-8")
        self.render(style=css)

        with self.assertRaises(OptionsError):
            self.render(style=self.out / "assets" / "style.css")
