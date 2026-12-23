from agents_atlas import ConfigError
from agents_atlas._config import find_config, load_config
from helpers import RepoCase

VALID = """\
commands:
  - prefix: kit
    repository: acme/tools
    folders: {disk: Scripts/Disk}
exclude: ["drafts"]
"""


class ConfigTests(RepoCase):
    def load(self, text: str):
        self.write({"agents-atlas.yml": text})
        return load_config(find_config(self.root))

    def test_commands_and_exclude_are_read(self):
        config = self.load(VALID)

        self.assertEqual(config.commands[0].folders, {"disk": "Scripts/Disk"})
        self.assertEqual(config.exclude, ("drafts",))

    def test_no_file_gives_the_defaults(self):
        config = load_config(find_config(self.root))

        self.assertEqual((config.commands, config.exclude), ((), ()))

    def test_bad_files_are_refused(self):
        cases = {
            "[": "invalid YAML",
            "- a": "must be a mapping",
            "other: 1": "unknown keys",
            "exclude: a": "must be a list",
            "commands: [{prefix: kit}]": "repository",
            "commands: [{prefix: 'a|b', repository: a/b}]": "plain words",
            "commands: [{prefix: kit, repository: nope}]": "owner/name",
            "commands: [{prefix: kit, repository: a/b, folders: {x: ../y}}]": "inside",
        }
        for text, message in cases.items():
            with self.subTest(text=text), self.assertRaisesRegex(ConfigError, message):
                self.load(text)

    def test_a_linked_config_is_refused(self):
        (self.tmp / "outside.yml").write_text("exclude: []")
        (self.root / "agents-atlas.yml").symlink_to(self.tmp / "outside.yml")

        with self.assertRaisesRegex(ConfigError, "regular file"):
            find_config(self.root)
