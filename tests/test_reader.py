import json
import os
import subprocess

from agents_atlas import read_repository
from helpers import PLUGIN, RepoCase, manifest, skill

CONFIG = "commands:\n  - {prefix: kit, repository: acme/tools}\nexclude: [skills/draft]\n"


class ReaderTests(RepoCase):
    def git(self, *args: str, date: str = "2026-01-02T12:00:00") -> None:
        environment = {
            **os.environ,
            "GIT_AUTHOR_NAME": "a",
            "GIT_AUTHOR_EMAIL": "a@b.c",
            "GIT_COMMITTER_NAME": "a",
            "GIT_COMMITTER_EMAIL": "a@b.c",
            "GIT_AUTHOR_DATE": date,
            "GIT_COMMITTER_DATE": date,
        }
        subprocess.run(
            ["git", "-C", str(self.root), "-c", "commit.gpgsign=false", *args],
            check=True,
            capture_output=True,
            env=environment,
        )

    def test_dates_and_repository_come_from_git(self):
        self.write({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})
        self.git("init", "-q")
        self.git("remote", "add", "origin", "git@github.com:acme/demo.git")
        self.git("add", "-A")
        self.git("commit", "-qm", "one")
        self.write({"README.md": "x"})
        self.git("add", "-A")
        self.git("commit", "-qm", "two", date="2026-03-04T12:00:00")

        model = read_repository(self.root)

        plugin = model.plugins[0]
        self.assertEqual(model.repository, "acme/demo")
        self.assertEqual((plugin.updated, plugin.skills[0].updated), ("2026-03-04", "2026-01-02"))
        self.assertEqual(len(model.ref), 40)

    def test_without_git_there_are_no_dates(self):
        plugin = self.plugin({"skills/brew/SKILL.md": skill()})

        self.assertIsNone(plugin.updated)

    def test_the_config_of_the_repository_is_applied(self):
        plugin = self.plugin(
            {
                "agents-atlas.yml": CONFIG,
                "skills/brew/SKILL.md": skill(body="`kit boil`\n"),
                "skills/draft/SKILL.md": skill("draft"),
            }
        )

        self.assertEqual([item.name for item in plugin.skills], ["brew"])
        self.assertEqual(plugin.skills[0].commands[0].command, "kit boil")

    def test_the_model_is_json_and_two_reads_are_equal(self):
        self.write({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})

        first, second = (json.dumps(read_repository(self.root).to_dict()) for _ in range(2))

        self.assertEqual(first, second)
