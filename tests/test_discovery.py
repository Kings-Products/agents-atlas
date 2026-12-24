import json
from typing import ClassVar
from unittest.mock import patch

from agents_atlas import ConfigError, PluginKind, RepositoryError, _discovery
from agents_atlas._config import Config, ItemFolder
from agents_atlas._discovery import discover
from agents_atlas._files import Tree
from helpers import MARKETPLACE, PLUGIN, RepoCase, agent, manifest, marketplace, skill

REMOTE = {
    "name": "far",
    "description": "Elsewhere",
    "source": {"source": "github", "repo": "a/far"},
}


class DiscoveryTests(RepoCase):
    def test_marketplace_plugins_are_read_from_their_folders(self):
        model = self.read(
            {
                MARKETPLACE: marketplace({"name": "demo", "source": "./plugins/demo"}),
                f"plugins/demo/{PLUGIN}": manifest(description="Demo"),
                "plugins/demo/skills/brew/SKILL.md": skill(),
            },
            repository="a/market",
        )

        plugin = model.plugins[0]
        self.assertEqual(model.marketplace.install, "claude plugin marketplace add a/market")
        self.assertEqual(
            (plugin.folder, plugin.version, plugin.description, plugin.install),
            ("plugins/demo", "1.0.0", "Demo", "claude plugin install demo@market"),
        )
        self.assertEqual(plugin.skills[0].source, "plugins/demo/skills/brew/SKILL.md")

    def test_a_lone_plugin_has_no_marketplace_nor_install_command(self):
        model = self.read({PLUGIN: manifest()})

        self.assertIsNone(model.marketplace)
        self.assertIsNone(model.plugins[0].install)

    def test_an_external_plugin_without_a_copy_is_only_listed(self):
        model = self.read({MARKETPLACE: marketplace(REMOTE)})

        plugin = model.plugins[0]
        self.assertEqual(
            (plugin.external, plugin.read, plugin.repository, plugin.description, plugin.skills),
            (True, False, "a/far", "Elsewhere", []),
        )

    def test_an_external_plugin_is_read_from_its_local_copy(self):
        copy = self.tmp / "far"
        self.write({PLUGIN: manifest("far"), "skills/brew/SKILL.md": skill()}, copy)

        model = self.read({MARKETPLACE: marketplace(REMOTE)}, plugin_paths={"far": copy})

        self.assertEqual([item.name for item in model.plugins[0].skills], ["brew"])
        self.assertEqual(model.plugins[0].folder, "")

    def test_a_plugin_path_that_fits_no_external_plugin_is_an_error(self):
        with self.assertRaisesRegex(RepositoryError, "typo"):
            self.read({MARKETPLACE: marketplace(REMOTE)}, plugin_paths={"typo": self.tmp})

    def test_a_folder_that_is_neither_is_an_error(self):
        with self.assertRaisesRegex(RepositoryError, "nor"):
            self.read({})

    def test_a_source_outside_the_repository_is_not_read(self):
        self.write({"skills/brew/SKILL.md": skill()}, self.tmp / "other")

        model = self.read({MARKETPLACE: marketplace({"name": "demo", "source": "../other"})})

        self.assertFalse(model.plugins[0].read)
        self.assertIn("leaves the repository", model.problems[0].reason)

    def test_a_broken_marketplace_is_a_problem(self):
        model = self.read({MARKETPLACE: "{"})

        self.assertEqual(model.plugins, [])
        self.assertIn("invalid JSON", model.problems[0].reason)

    def test_the_marketplace_order_is_kept(self):
        model = self.read(
            {MARKETPLACE: marketplace({**REMOTE, "name": "z"}, {**REMOTE, "name": "a"})}
        )

        self.assertEqual([plugin.name for plugin in model.plugins], ["z", "a"])

    def test_the_version_of_the_manifest_wins_over_the_entry(self):
        model = self.read(
            {
                MARKETPLACE: marketplace({"name": "demo", "source": "./d", "version": "9.0.0"}),
                f"d/{PLUGIN}": manifest(),
            }
        )

        self.assertEqual(model.plugins[0].version, "1.0.0")

    def test_plugin_root_applies_to_bare_names_only(self):
        listing = {
            "name": "m",
            "metadata": {"pluginRoot": "./plugins"},
            "plugins": [{"name": "a", "source": "a"}, {"name": "b", "source": "./b"}],
        }

        model = self.read(
            {
                MARKETPLACE: json.dumps(listing),
                "plugins/a/skills/x/SKILL.md": skill("x"),
                "b/skills/y/SKILL.md": skill("y"),
            }
        )

        self.assertEqual([plugin.folder for plugin in model.plugins], ["plugins/a", "b"])
        self.assertEqual(model.problems, [])

    def test_a_plugin_listed_twice_is_read_once(self):
        model = self.read({MARKETPLACE: marketplace(REMOTE, REMOTE)})

        self.assertEqual(len(model.plugins), 1)
        self.assertIn("listed twice", model.problems[0].reason)

    def test_an_excluded_plugin_folder_is_left_out(self):
        model = self.read(
            {
                MARKETPLACE: marketplace({"name": "a", "source": "./a"}),
                "agents-atlas.yml": "exclude: [a]",
                "a/skills/x/SKILL.md": skill("x"),
            }
        )

        self.assertEqual((model.plugins, model.problems), ([], []))

    def test_a_git_subdir_source_is_read_from_its_path_in_the_copy(self):
        copy = self.tmp / "mono"
        self.write({f"tools/p/{PLUGIN}": manifest("p"), "tools/p/skills/x/SKILL.md": skill()}, copy)
        source = {"source": "git-subdir", "url": "a/mono", "path": "tools/p"}

        model = self.read(
            {MARKETPLACE: marketplace({"name": "p", "source": source})}, plugin_paths={"p": copy}
        )

        plugin = model.plugins[0]
        self.assertEqual(
            (plugin.folder, plugin.repository, plugin.skills[0].source),
            ("tools/p", "a/mono", "tools/p/skills/x/SKILL.md"),
        )

    def test_a_git_subdir_path_missing_from_the_copy_is_a_problem(self):
        source = {"source": "git-subdir", "url": "a/mono", "path": "gone"}
        copy = self.tmp / "mono"
        copy.mkdir()

        model = self.read(
            {MARKETPLACE: marketplace({"name": "p", "source": source})}, plugin_paths={"p": copy}
        )

        self.assertFalse(model.plugins[0].read)
        self.assertIn("not a folder", model.problems[0].reason)

    def test_another_host_gives_no_repository(self):
        source = {"source": "url", "url": "https://gitlab.com/g/r.git"}

        model = self.read({MARKETPLACE: marketplace({"name": "p", "source": source})})

        self.assertIsNone(model.plugins[0].repository)


class EntryTests(RepoCase):
    def test_the_entry_description_wins_and_the_manifest_version_stays(self):
        entry = {"name": "p", "source": "./p", "description": "Entry.", "version": "9"}
        self.write(
            {
                MARKETPLACE: marketplace(entry),
                f"p/{PLUGIN}": manifest("p", description="Manifest."),
            }
        )

        plugin = self.read().plugins[0]

        self.assertEqual((plugin.description, plugin.version), ("Entry.", "1.0.0"))

    def test_a_component_path_without_dot_slash_is_read_and_reported(self):
        model = self.read(
            {
                PLUGIN: manifest(skills=["more", "."], agents="x.md", commands="./c.md"),
                "more/brew/SKILL.md": skill(),
                "x.md": agent(),
                "c.md": "Do it.\n",
            }
        )

        reasons = [reason for _, reason in self.problems(model)]

        self.assertEqual([item.name for item in model.plugins[0].skills], ["brew"])
        self.assertCountEqual(
            [reason for reason in reasons if "must start" in reason],
            [
                "plugin demo: skills path 'more' must start with ./",
                "plugin demo: agents path 'x.md' must start with ./",
            ],
        )


class SkillFolderTests(RepoCase):
    def folders(self, config: str, files: dict[str, str] | None = None):
        self.write({"agents-atlas.yml": config, "a/skills/brew/SKILL.md": skill(), **(files or {})})
        return self.read().plugins

    def test_a_repository_with_only_skill_folders_needs_no_plugin(self):
        model = self.read(
            {"agents-atlas.yml": "skills: [{path: a}]", "a/brew/SKILL.md": skill()},
            repository="acme/x",
        )

        entry = model.plugins[0]
        self.assertEqual(
            (entry.kind, entry.name, entry.folder, entry.repository),
            (PluginKind.FOLDER, "a", "a", "acme/x"),
        )
        self.assertEqual(
            (entry.install, entry.version, entry.namespace, entry.external, model.marketplace),
            (None, None, None, False, None),
        )

    def test_a_folder_follows_the_plugins_and_cannot_be_installed(self):
        model = self.read(
            {
                MARKETPLACE: marketplace({"name": "demo", "source": "./demo"}),
                f"demo/{PLUGIN}": manifest(),
                "agents-atlas.yml": "skills: [{path: a, name: Loose, description: Mine.}]",
                "a/brew/SKILL.md": skill(),
            }
        )

        demo, loose = model.plugins
        self.assertIsNotNone(demo.install)
        self.assertEqual((loose.name, loose.description, loose.install), ("Loose", "Mine.", None))

    def test_the_root_as_a_folder_takes_the_name_of_the_repository(self):
        entry = self.folders("skills: [{path: .}]", {"tea/SKILL.md": skill("tea")})[0]

        self.assertEqual((entry.name, entry.folder), ("repo", ""))

    def test_a_folder_that_cannot_be_used_is_a_config_error(self):
        (self.tmp / "out").mkdir()
        (self.root / "link").symlink_to(self.tmp / "out")
        self.write({"file": "x"})
        for path, message in (
            ("gone", "not a folder"),
            ("file", "not a folder"),
            ("link", "symbolic link"),
            ("link/deeper", "symbolic link"),
        ):
            with self.subTest(path=path), self.assertRaisesRegex(ConfigError, message):
                self.folders(f"skills: [{{path: {path}}}]")

    def test_an_excluded_folder_is_left_out_without_a_problem(self):
        self.write({"agents-atlas.yml": "skills: [{path: a/skills}]\nexclude: [a]"})

        model = self.read({PLUGIN: manifest(), "a/skills/brew/SKILL.md": skill()})

        self.assertEqual([entry.name for entry in model.plugins], ["demo"])
        self.assertEqual(model.problems, [])

    def test_no_plugin_and_every_folder_excluded_is_an_error(self):
        self.write({"agents-atlas.yml": "skills: [{path: a/skills}]\nexclude: [a]"})

        with self.assertRaisesRegex(RepositoryError, "no plugin, and no skill to list"):
            self.read({"a/skills/brew/SKILL.md": skill()})

    def test_no_plugin_and_nothing_to_list_is_an_error_that_says_why(self):
        self.write({"agents-atlas.yml": "skills: [{path: a}]"})
        (self.root / "a/brew").mkdir(parents=True)
        (self.root / "a/brew/SKILL.md").write_bytes(b"\xff")

        with self.assertRaisesRegex(RepositoryError, "a/brew/SKILL.md: not UTF-8 text"):
            self.read()

    def test_the_name_taken_from_a_folder_is_cleaned(self):
        # No file system here takes such a name, so the folder is only named, never made.
        tree = Tree(self.tmp / "bad\udcff", [])

        with patch.object(_discovery, "_check_folder"):
            _, found = discover(tree, None, {}, Config(skills=(ItemFolder(""),)))

        self.assertEqual(found[0].name, "bad\ufffd")

    def test_two_folders_cannot_share_a_name(self):
        with self.assertRaisesRegex(ConfigError, "'skills' is already used"):
            self.folders(
                "skills: [{path: a/skills}, {path: b/skills}]", {"b/skills/tea/SKILL.md": skill()}
            )

    def test_a_folder_cannot_take_the_name_of_a_plugin(self):
        with self.assertRaisesRegex(ConfigError, "'demo' is already used"):
            self.folders("skills: [{path: a/skills, name: demo}]", {PLUGIN: manifest()})

    def test_a_config_chosen_by_the_user_names_folders_of_the_repository(self):
        (self.tmp / "config").mkdir()
        self.write({"atlas.yml": "skills: [{path: a}]"}, self.tmp / "config")
        self.write({"a/brew/SKILL.md": skill()})

        model = self.read(config=self.tmp / "config" / "atlas.yml")

        self.assertEqual(model.plugins[0].folder, "a")


def names(plugin):
    return [[item.name for item in found] for _, found in plugin.by_kind()]


class GroupTests(RepoCase):
    FILES: ClassVar = {
        ".claude/skills/brew/SKILL.md": skill("brew"),
        ".claude/agents/grinder.md": agent("grinder"),
        ".claude/commands/serve.md": "Serve.\n",
    }

    def test_entries_of_one_name_are_one_group(self):
        config = (
            "skills: [{path: .claude/skills, name: Shop}]\n"
            "agents: [{path: .claude/agents, name: Shop, description: Ours.}]\n"
            "slash_commands: [{path: .claude/commands, name: Shop, description: Ours.}]"
        )

        model = self.read({"agents-atlas.yml": config, **self.FILES})

        (group,) = model.plugins
        self.assertEqual(
            (group.name, group.folder, group.description, group.kind, group.install),
            ("Shop", ".claude", "Ours.", PluginKind.FOLDER, None),
        )
        self.assertEqual(names(group), [["serve"], ["brew"], ["grinder"]])

    def test_entries_with_no_name_take_their_folders(self):
        config = "skills: [{path: .claude/skills}]\nagents: [{path: .claude/agents}]"

        model = self.read({"agents-atlas.yml": config, **self.FILES})

        self.assertEqual([group.name for group in model.plugins], ["skills", "agents"])

    def test_a_group_takes_one_description(self):
        config = (
            "skills: [{path: .claude/skills, name: Shop, description: One.}]\n"
            "agents: [{path: .claude/agents, name: Shop, description: Two.}]"
        )

        with self.assertRaisesRegex(ConfigError, "'Shop' has two descriptions"):
            self.read({"agents-atlas.yml": config, **self.FILES})

    def test_one_list_cannot_name_two_folders_alike(self):
        config = "agents: [{path: a, name: X}, {path: b, name: X}]"

        with self.assertRaisesRegex(ConfigError, "agents: 'b': the name 'X' is already used"):
            self.read({"agents-atlas.yml": config, "a/x.md": agent(), "b/y.md": agent("y")})

    def test_a_folder_of_agents_that_cannot_be_used_is_a_config_error(self):
        with self.assertRaisesRegex(ConfigError, "agents: 'gone': not a folder"):
            self.read({"agents-atlas.yml": "agents: [{path: gone}]"})

    def test_a_repository_with_no_plugin_is_read_from_the_usual_folders(self):
        files = {
            **self.FILES,
            "skills/order/SKILL.md": skill("order"),
            "agents/cashier.md": agent("cashier"),
            "commands/close.md": "---\ndescription: Closes.\n---\nClose.\n",
        }

        model = self.read(files)

        dot, top = model.plugins
        self.assertEqual((dot.name, dot.folder), (".claude", ".claude"))
        self.assertEqual(names(dot), [["serve"], ["brew"], ["grinder"]])
        self.assertEqual((top.name, top.folder), ("repo", ""))
        self.assertEqual(names(top), [["close"], ["order"], ["cashier"]])

    def test_a_repository_folder_called_claude_keeps_both_groups(self):
        self.root = self.tmp / ".claude"
        self.root.mkdir()

        model = self.read(
            {
                ".claude/skills/brew/SKILL.md": skill("brew"),
                "skills/order/SKILL.md": skill("order"),
            }
        )

        self.assertEqual(
            [(group.name, group.folder) for group in model.plugins],
            [(".claude/.claude", ".claude/skills"), (".claude", "skills")],
        )

    def test_a_folder_called_claude_with_only_its_nested_folder_keeps_that_name(self):
        self.root = self.tmp / ".claude"
        self.root.mkdir()

        model = self.read({".claude/skills/brew/SKILL.md": skill("brew")})

        self.assertEqual([group.name for group in model.plugins], [".claude"])

    def test_a_config_with_folders_wins_over_the_usual_ones(self):
        files = {**self.FILES, "mine/tea/SKILL.md": skill("tea")}

        model = self.read({"agents-atlas.yml": "skills: [{path: mine}]", **files})

        self.assertEqual([group.name for group in model.plugins], ["mine"])

    def test_a_config_without_folders_keeps_the_usual_ones(self):
        model = self.read({"agents-atlas.yml": "exclude: [.claude/commands]", **self.FILES})

        self.assertEqual(names(model.plugins[0]), [[], ["brew"], ["grinder"]])

    def test_a_repository_with_a_plugin_ignores_the_usual_folders(self):
        for declared in (
            {PLUGIN: manifest()},
            {MARKETPLACE: marketplace()},
            {MARKETPLACE: "{"},
        ):
            with self.subTest(declared=list(declared)):
                self.setUp()

                model = self.read({**declared, **self.FILES})

                self.assertNotIn(PluginKind.FOLDER, [plugin.kind for plugin in model.plugins])

    def test_no_plugin_nor_usual_folder_is_an_error_that_names_them(self):
        with self.assertRaisesRegex(
            RepositoryError, r"no folder in agents-atlas.yml, and none of .claude/skills, "
        ):
            self.read({"docs/a.md": "x"})

    def test_excluded_usual_folders_are_not_found(self):
        self.write({"agents-atlas.yml": "exclude: [.claude]", **self.FILES})

        with self.assertRaisesRegex(RepositoryError, "and none of .claude/skills"):
            self.read()

    def test_usual_folders_with_nothing_to_list_are_an_error_that_says_why(self):
        with self.assertRaisesRegex(RepositoryError, "nothing to list in the folders of skills,"):
            self.read({"agents/notes.md": "# Notes\n"})

    def test_configured_folders_with_nothing_to_list_are_an_error(self):
        self.write({"agents-atlas.yml": "agents: [{path: a}]", "a/notes.md": "# Notes\n"})

        with self.assertRaisesRegex(
            RepositoryError, "nothing to list in the folders of the config"
        ):
            self.read()

    def test_a_usual_folder_that_is_a_link_is_not_followed(self):
        (self.tmp / "out").mkdir()
        (self.root / "skills").symlink_to(self.tmp / "out")

        with self.assertRaisesRegex(RepositoryError, "skills: symbolic link, not followed"):
            self.read()
