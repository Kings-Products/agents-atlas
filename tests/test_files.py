import os

from agents_atlas._files import MAX_FILE_BYTES, FileError, Tree
from helpers import RepoCase


class TreeTests(RepoCase):
    def tree(self, *exclude: str) -> Tree:
        return Tree(self.root, [], exclude=exclude)

    def test_hidden_and_cache_entries_are_ignored(self):
        self.write({"a/kept.md": "", "a/.hidden": "", "a/__pycache__/x.pyc": "", "a/y.pyc": ""})

        files = self.tree().files_below("a")

        self.assertEqual(files, ["kept.md"])

    def test_a_symbolic_link_is_reported_and_not_followed(self):
        (self.tmp / "secret").write_text("outside")
        self.write({"a/kept.md": ""})
        (self.root / "a/link.md").symlink_to(self.tmp / "secret")
        tree = self.tree()

        files = tree.files_below("a")

        self.assertEqual(files, ["kept.md"])
        self.assertEqual(tree.problems[0].path, "a/link.md")

    def test_a_link_in_the_middle_of_a_path_is_refused(self):
        self.write({"real/file.md": "text"})
        (self.root / "alias").symlink_to(self.root / "real")

        with self.assertRaisesRegex(FileError, "symbolic link"):
            self.tree().text("alias/file.md")

    def test_a_path_that_leaves_the_repository_is_refused(self):
        with self.assertRaisesRegex(FileError, "leaves"):
            self.tree().text("../secret")

    def test_a_file_that_is_not_utf8_is_refused(self):
        (self.root / "a.md").write_bytes(b"\xff\xfe\x00")

        with self.assertRaisesRegex(FileError, "UTF-8"):
            self.tree().text("a.md")

    def test_a_named_pipe_is_refused_without_blocking(self):
        os.mkfifo(self.root / "pipe")

        with self.assertRaisesRegex(FileError, "regular"):
            self.tree().text("pipe")

    def test_a_huge_file_is_refused(self):
        (self.root / "big").write_bytes(b"a" * (MAX_FILE_BYTES + 1))

        with self.assertRaisesRegex(FileError, "larger"):
            self.tree().text("big")

    def test_bom_and_windows_line_ends_are_dropped(self):
        (self.root / "a.md").write_bytes(b"\xef\xbb\xbfone\r\ntwo")

        text = self.tree().text("a.md")

        self.assertEqual(text, "one\ntwo")

    def test_exclude_matches_a_file_or_a_folder_above_it(self):
        tree = self.tree("plugins/*/evals", "*.txt")

        results = [tree.excluded(p) for p in ("plugins/x/evals/a.md", "b/c.txt", "plugins/x/a.md")]

        self.assertEqual(results, [True, True, False])

    def test_a_null_byte_in_a_path_is_refused(self):
        with self.assertRaisesRegex(FileError, "leaves"):
            self.tree().text("a\0b")
