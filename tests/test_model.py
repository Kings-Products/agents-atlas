from helpers import RepoCase, agent, skill


class ModelTests(RepoCase):
    def test_to_dict_returns_plain_copies(self):
        self.write(
            {
                ".claude-plugin/plugin.json": '{"name": "demo"}',
                "skills/brew/SKILL.md": skill(body="Call `grinder`.\n"),
                "agents/grinder.md": agent(),
            }
        )
        model = self.read()

        data = model.to_dict()

        relation = data["relations"][0]
        self.assertEqual(relation["from"], {"plugin": "demo", "kind": "skill", "name": "brew"})
        self.assertEqual(relation["kind"], "calls")
        self.assertIsNone(data["marketplace"])
        self.assertIs(type(data["plugins"][0]["skills"][0]["phrases"]), list)

    def test_only_a_skill_folder_says_its_kind(self):
        self.write(
            {
                ".claude-plugin/plugin.json": '{"name": "demo"}',
                "agents-atlas.yml": "skills: [{path: loose}]",
                "loose/brew/SKILL.md": skill(),
            }
        )

        plugin, folder = self.read().to_dict()["plugins"]

        self.assertNotIn("kind", plugin)
        self.assertIs(type(folder["kind"]), str)
        self.assertEqual((folder["kind"], folder["namespace"]), ("folder", None))
