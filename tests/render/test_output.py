import json
import tempfile
from pathlib import Path
from unittest import mock

from agents_atlas.render import OptionsError, SiteOptions, build_site
from agents_atlas.render._output import MANIFEST_NAME, TEMP_NAME, _write_manifest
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

    def test_a_file_of_the_user_where_a_new_page_goes_is_refused_and_kept(self):
        self.render()
        mine = self.out / "skills" / "extra.html"
        mine.write_text("mine", encoding="utf-8")
        self.write({"cafe/skills/extra/SKILL.md": "---\nname: extra\ndescription: x\n---\n"})
        self.model = self.read(repository="acme/tools")

        with self.assertRaisesRegex(OptionsError, "already exists"):
            self.render()

        self.assertEqual(mine.read_text(encoding="utf-8"), "mine")

    def test_a_file_of_the_user_with_the_temporary_name_is_refused_and_kept(self):
        self.render()
        mine = self.out / "skills" / TEMP_NAME
        mine.write_text("mine", encoding="utf-8")

        with self.assertRaisesRegex(OptionsError, "already exists"):
            self.render()

        self.assertEqual(mine.read_text(encoding="utf-8"), "mine")

    def test_a_listed_file_behind_a_link_is_not_deleted(self):
        self.render()
        elsewhere = self.out.parent / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "keep.txt").write_text("keep", encoding="utf-8")
        (self.out / "gone").symlink_to(elsewhere)
        self.add_to_manifest("gone/keep.txt")

        self.render()

        self.assertTrue((elsewhere / "keep.txt").is_file())

    def test_a_linked_manifest_is_refused_and_its_target_kept(self):
        self.render()
        real = self.out.parent / "manifest.json"
        (self.out / MANIFEST_NAME).rename(real)
        (self.out / MANIFEST_NAME).symlink_to(real)
        before = real.read_bytes()

        # The refusal comes from reading it, before anything is rendered into the folder.
        with self.assertRaisesRegex(OptionsError, "symbolic link; remove it or pick another"):
            self.render()

        self.assertEqual(real.read_bytes(), before)

    def test_the_manifest_is_never_written_through_a_link(self):
        self.render()
        real = self.out.parent / "manifest.json"
        (self.out / MANIFEST_NAME).rename(real)
        (self.out / MANIFEST_NAME).symlink_to(real)

        with self.assertRaisesRegex(OptionsError, "symbolic link"):
            _write_manifest(self.out, ["a.html"])

        self.assertTrue((self.out / MANIFEST_NAME).is_symlink())

    def test_a_page_renamed_only_in_case_is_written_with_the_new_spelling(self):
        self.render()
        self.write({"cafe/skills/taste/SKILL.md": "---\nname: Taste\ndescription: x\n---\n"})
        self.model = self.read(repository="acme/tools")

        self.render()

        names = sorted(p.name for p in (self.out / "skills").iterdir())
        self.assertIn("Taste.html", names)
        self.assertNotIn("taste.html", names)
        self.assertIn("skills/Taste.html", self.listed())

    def test_a_manifest_entry_that_no_file_can_be_named_is_refused(self):
        self.render()
        self.add_to_manifest("a\0b")

        with self.assertRaisesRegex(OptionsError, "outside"):
            self.render()

    def test_an_output_that_holds_the_config_that_was_read_is_refused(self):
        config = self.out / "atlas.yml"

        with self.assertRaises(OptionsError):
            build_site(self.model, self.out, read_files=[config])

    def add_to_manifest(self, name: str) -> None:
        manifest = self.out / MANIFEST_NAME
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data["files"].append(name)
        manifest.write_text(json.dumps(data), encoding="utf-8")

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


class HostPageFolderTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.model = self.read(FULL_FILES, repository="acme/tools")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name).resolve() / "site"

    def render(self, **options) -> list[str]:
        return build_site(self.model, self.out, SiteOptions(**options), source_roots=[self.root])

    def drop(self, folder: str) -> None:
        (self.root / folder / "SKILL.md").unlink()
        self.model = self.read(repository="acme/tools")

    def listed(self) -> list[str]:
        manifest = self.out / MANIFEST_NAME
        return json.loads(manifest.read_text(encoding="utf-8"))["files"]

    def host(self, name: str = "index.html") -> Path:
        self.out.mkdir(parents=True, exist_ok=True)
        page = self.out / name
        page.write_text("<body><!-- agents-atlas:content --></body>", encoding="utf-8")
        return page

    def test_a_folder_that_holds_only_the_host_page_receives_the_site_over_it(self):
        page = self.host()

        self.render(host_page=page)

        self.assertIn("data-atlas", page.read_text(encoding="utf-8"))
        self.assertIn("index.html", self.listed())

    def test_a_host_page_that_no_page_replaces_is_kept_by_later_builds(self):
        page = self.host("frame.html")
        self.render(host_page=page)
        before = page.read_bytes()

        self.render(host_page=page)

        self.assertEqual(page.read_bytes(), before)
        self.assertNotIn("frame.html", self.listed())

    def test_a_template_page_is_not_removed_as_a_file_of_an_earlier_build(self):
        self.render()
        self.drop("bar/skills/brew")
        page = self.host("skills/bar.brew.html")

        self.render(host_page=page)

        self.assertTrue(page.is_file())

    def test_the_markdown_copy_of_the_host_page_gives_way_to_that_of_home(self):
        page = self.host()
        (self.out / "index.md").write_text("host copy", encoding="utf-8")

        self.render(host_page=page)

        self.assertNotEqual((self.out / "index.md").read_text(encoding="utf-8"), "host copy")
        self.assertIn("index.md", self.listed())

    def test_the_markdown_copy_is_left_alone_when_the_site_writes_no_text(self):
        page = self.host()
        (self.out / "index.md").write_text("host copy", encoding="utf-8")

        self.render(host_page=page, llms=False)

        self.assertEqual((self.out / "index.md").read_text(encoding="utf-8"), "host copy")
        self.assertNotIn("index.md", self.listed())

    def test_a_later_build_without_text_keeps_a_copy_the_generator_wrote_again(self):
        page = self.host()
        self.render(host_page=page)
        self.host()
        (self.out / "index.md").write_text("host copy", encoding="utf-8")

        self.render(host_page=page, llms=False)

        self.assertEqual((self.out / "index.md").read_text(encoding="utf-8"), "host copy")

    def test_a_later_build_replaces_an_unlisted_markdown_copy_again(self):
        page = self.host()
        self.render(host_page=page, llms=False)
        self.host()
        (self.out / "index.md").write_text("host copy", encoding="utf-8")

        self.render(host_page=page)

        self.assertNotEqual((self.out / "index.md").read_text(encoding="utf-8"), "host copy")

    def test_a_linked_markdown_copy_is_refused(self):
        page = self.host()
        target = self.out.parent / "elsewhere.md"
        target.write_text("host copy", encoding="utf-8")
        (self.out / "index.md").symlink_to(target)

        with self.assertRaisesRegex(OptionsError, "was not made by agents-atlas"):
            self.render(host_page=page)

        self.assertEqual(target.read_text(encoding="utf-8"), "host copy")

    def test_the_markdown_copy_of_another_page_is_refused(self):
        page = self.host("frame.html")
        (self.out / "index.md").write_text("host copy", encoding="utf-8")

        with self.assertRaisesRegex(OptionsError, "was not made by agents-atlas"):
            self.render(host_page=page)

    def test_a_folder_with_more_than_the_host_page_is_still_refused(self):
        page = self.host()
        (self.out / "CNAME").write_text("x", encoding="utf-8")

        with self.assertRaisesRegex(OptionsError, "was not made by agents-atlas"):
            self.render(host_page=page)
