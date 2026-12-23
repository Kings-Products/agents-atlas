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
