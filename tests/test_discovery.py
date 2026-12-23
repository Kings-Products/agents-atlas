from agents_atlas import RepositoryError
from helpers import MARKETPLACE, PLUGIN, RepoCase, manifest, marketplace, skill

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

    def test_custom_component_paths_are_reported(self):
        model = self.read({PLUGIN: manifest(skills="./other")})

        self.assertIn("custom skills paths", model.problems[0].reason)
