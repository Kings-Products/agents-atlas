import unittest
from unittest.mock import patch

from agents_atlas import ConfigError
from agents_atlas._config import ItemFolder, load_config, parse_config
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
        return load_config(self.root / "agents-atlas.yml")

    def test_commands_and_exclude_are_read(self):
        config = self.load(VALID)

        self.assertEqual(config.commands[0].folders, {"disk": "Scripts/Disk"})
        self.assertEqual(config.exclude, ("drafts",))

    def test_a_rule_reads_the_commands_it_ignores(self):
        config = self.load("commands: [{prefix: kit, repository: a/b, ignore: [help]}]")

        self.assertEqual(config.commands[0].ignore, frozenset({"help"}))

    def test_guides_are_read_and_show_four_on_home_by_default(self):
        for text, home in (
            ("guides: {path: wiki}", 4),
            ("guides: {path: wiki, home: null}", 4),
            ("guides: {path: wiki, home: true}", True),
            ("guides: {path: wiki, home: false}", False),
            ("guides: {path: wiki, home: 7}", 7),
        ):
            with self.subTest(text=text):
                found = self.load(text).guides

                self.assertEqual((found.path, found.home), ("wiki", home))
                self.assertIs(type(found.home), type(home))

    def test_guides_may_leave_the_path_to_the_command_line(self):
        for text in ("guides: {home: 2}", "guides: {attach: {brew: Page}}"):
            with self.subTest(text=text):
                self.assertIsNone(self.load(text).guides.path)

    def test_attached_pages_are_read_as_a_tuple_for_each_item(self):
        text = "guides: {path: w, attach: {brew: Brewing, cafe/taste: [Cups.md, Brewing]}}"

        found = self.load(text).guides.attach

        self.assertEqual(found, {"brew": ("Brewing",), "cafe/taste": ("Cups.md", "Brewing")})

    def test_no_page_is_attached_unless_the_config_says_so(self):
        for text in ("guides: {path: w}", "guides: {path: w, attach: null}"):
            with self.subTest(text=text):
                self.assertEqual(self.load(text).guides.attach, {})

    def test_bad_attached_pages_are_refused(self):
        for text, message in (
            ("attach: [brew]", "guides.attach must be a mapping"),
            ("attach: []", "guides.attach must be a mapping"),
            ("attach: false", "guides.attach must be a mapping"),
            ("attach: brew", "guides.attach must be a mapping"),
            ("attach: {3: Page}", "a key of guides.attach must be a non-empty text"),
            ("attach: {brew: 3}", "guides.attach.brew must be a non-empty text"),
            ("attach: {brew: null}", "guides.attach.brew must be a non-empty text"),
            ("attach: {brew: [Page, '']}", "guides.attach.brew must be a non-empty text"),
            ("attach: {brew: {page: x}}", "guides.attach.brew must be a non-empty text"),
            ("attached: {brew: Page}", "guides has unknown keys: attached"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ConfigError, message):
                self.load(f"guides: {{path: wiki, {text}}}")

    def test_the_text_of_the_site_is_on_unless_the_config_turns_it_off(self):
        for text, expected in (
            ("exclude: []", True),
            ("llms: null", True),
            ("llms: true", True),
            ("llms: false", False),
        ):
            with self.subTest(text=text):
                self.assertIs(self.load(text).llms, expected)

    def test_a_switch_that_is_not_true_nor_false_is_refused(self):
        for text in ("llms: off", "llms: 0", "llms: {}"):
            with (
                self.subTest(text=text),
                self.assertRaisesRegex(ConfigError, "llms must be true or false"),
            ):
                self.load(text)

    def test_bad_guides_are_refused(self):
        for text, message in (
            ("guides: wiki", "guides must be a mapping"),
            ("guides: {}", "guides.path must be a non-empty text"),
            ("guides: {path: 3}", "guides.path must be a non-empty text"),
            ("guides: {path: ''}", "guides.path must be a non-empty text"),
            ("guides: {path: null, home: 2}", "guides.path must be a non-empty text"),
            ("guides: {path: wiki, title: x}", "guides has unknown keys: title"),
            ("guides: {path: wiki, home: 0}", "guides.home must be true, false or a number"),
            ("guides: {path: wiki, home: -1}", "guides.home must be"),
            ("guides: {path: wiki, home: 1.5}", "guides.home must be"),
            ("guides: {path: wiki, home: yes}", "guides.home must be"),
            ("guides: {path: wiki, home: [1]}", "guides.home must be"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ConfigError, message):
                self.load(text)

    def test_the_icon_is_a_path_or_nothing(self):
        for text, icon in (("icon: docs/a.svg", "docs/a.svg"), ("icon: null", None)):
            with self.subTest(text=text):
                self.assertEqual(self.load(text).icon, icon)

    def test_a_bad_icon_is_refused(self):
        for text in ("icon: 3", "icon: ''", "icon: [a.svg]", "icon: {path: a.svg}"):
            with (
                self.subTest(text=text),
                self.assertRaisesRegex(ConfigError, "icon must be a non-empty text"),
            ):
                self.load(text)

    def test_an_empty_file_gives_the_defaults(self):
        config = self.load("")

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
            "commands: [{prefix: kit, repository: a/b, ignore: help}]": "must be a list",
            "commands: [{prefix: kit, repository: a/b, ignore: [kit help]}]": "command name",
            "commands: [{prefix: kit, repository: a/b, ignore: [1]}]": "non-empty text",
        }
        for text, message in cases.items():
            with self.subTest(text=text), self.assertRaisesRegex(ConfigError, message):
                self.load(text)

    def test_the_repository_config_is_not_read_through_a_link(self):
        (self.tmp / "outside.yml").write_text("exclude: []")
        self.write({".claude-plugin/plugin.json": "{}"})
        (self.root / "agents-atlas.yml").symlink_to(self.tmp / "outside.yml")

        with self.assertRaisesRegex(ConfigError, "symbolic link"):
            self.read()

    def test_a_huge_repository_config_is_refused(self):
        files = {".claude-plugin/plugin.json": "{}", "agents-atlas.yml": "#" * 2_000_001}

        with self.assertRaisesRegex(ConfigError, "larger"):
            self.read(files)

    def test_surrogates_from_yaml_escapes_are_replaced(self):
        with patch("agents_atlas._config.load_yaml", return_value={"exclude": ["a\ud800"]}):
            config = parse_config("", "x")

        self.assertEqual(config.exclude, ("a\ufffd",))

    def test_skill_folders_are_read_with_their_paths_normalised(self):
        config = self.load("skills: [{path: ./a/b/, name: N, description: D}, {path: .}]")

        self.assertEqual(
            [(folder.path, folder.name, folder.description) for folder in config.skills],
            [("a/b", "N", "D"), ("", None, None)],
        )

    def test_bad_skill_folders_are_refused(self):
        for text, message in (
            ("skills: a", "skills must be a list"),
            ("skills: [a]", r"skills\[0\] must be a mapping"),
            ("skills: [{name: N}]", r"skills\[0\].path must be a non-empty text"),
            ("skills: [{path: a, title: x}]", "unknown keys: title"),
            ("skills: [{path: a, name: 3}]", r"skills\[0\].name must be a non-empty text"),
            ("skills: [{path: a, description: ''}]", "description must be a non-empty text"),
            ("skills: [{path: ../a}]", "not a folder inside the repository"),
            ("skills: [{path: /a}]", "not a folder inside the repository"),
            ("skills: [{path: a}, {path: ./a/}]", "listed twice"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ConfigError, message):
                self.load(text)


class ItemFolderListTests(unittest.TestCase):
    def test_agents_and_slash_commands_list_folders_as_skills_does(self):
        config = parse_config(
            "agents: [{path: ./a/, name: n, description: d}]\nslash_commands: [{path: .}]", "c"
        )

        self.assertEqual(config.agents, (ItemFolder("a", "n", "d"),))
        self.assertEqual(config.slash_commands, (ItemFolder(""),))
        self.assertTrue(config.lists_folders)
        self.assertFalse(parse_config("icon: x.svg", "c").lists_folders)

    def test_a_bad_entry_names_its_list(self):
        for text, message in (
            ("agents: [{path: a}, {path: a/}]", r"agents\[1\].path: 'a/' is listed twice"),
            ("slash_commands: [{}]", r"slash_commands\[0\].path"),
            ("agents: a", "agents must be a list"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ConfigError, message):
                parse_config(text, "c")


class HostKeyTests(unittest.TestCase):
    def test_the_templates_the_current_class_and_the_theme_are_read(self):
        config = parse_config(
            "host: {group: '<b>{items}</b>', item: '<a href=\"{href}\">{label}</a>',"
            " current: active, theme: dark}",
            "c",
        )

        self.assertEqual(config.host.group, "<b>{items}</b>")
        self.assertEqual((config.host.current, config.host.theme), ("active", "dark"))

    def test_a_bad_value_is_refused(self):
        for text, message in (
            ("host: {nope: 1}", "nope"),
            ("host: {current: [a]}", "host.current must be a text"),
            ("host: {group: '<ul></ul>'}", "host.group must hold {items}"),
            ("host: {item: '<a>{label}</a>'}", "host.item must hold {href} and {label}"),
            ("host: {theme: blue}", "host.theme must be one of auto, light, dark"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ConfigError, message):
                parse_config(text, "c")
