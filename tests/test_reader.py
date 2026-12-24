import json
import os
import subprocess
from unittest.mock import patch

from agents_atlas import read_repository
from helpers import PLUGIN, RepoCase, agent, manifest, skill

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

    def test_a_shallow_history_is_one_problem(self):
        self.write({PLUGIN: manifest(), "skills/brew/SKILL.md": skill()})

        with patch("agents_atlas._gitinfo.last_changes", return_value=({}, True)):
            model = read_repository(self.root)

        self.assertEqual([p.path for p in model.problems], ["."])

    def test_the_lists_of_the_model_are_sorted(self):
        files = {PLUGIN: manifest()}
        for name in ("c", "a", "b"):
            files[f"skills/{name}/SKILL.md"] = skill(name, body="`x-z` `x-y`\n")
            files[f"agents/{name}.md"] = "no front matter"
        files["agents/x-y.md"] = agent("x-y")
        files["agents/x-z.md"] = agent("x-z")
        model = self.read(files)

        self.assertEqual([item.name for item in model.plugins[0].skills], ["a", "b", "c"])
        self.assertEqual(
            [item.name for item in model.plugins[0].agents], ["a", "b", "c", "x-y", "x-z"]
        )
        pairs = [(r.source.name, r.target.name) for r in model.relations]
        self.assertEqual(pairs, sorted(pairs))
        self.assertEqual([p.path for p in model.problems], sorted(p.path for p in model.problems))

    def test_the_order_of_folders_does_not_decide_the_order_of_names_and_relations(self):
        model = self.read(
            {
                PLUGIN: manifest(),
                "skills/a/SKILL.md": skill("z-last", body="`m-mid`\n"),
                "skills/b/SKILL.md": skill("b-first", body="`m-mid`\n"),
                "agents/m.md": agent("m-mid", body="`b-first`\n"),
            }
        )

        self.assertEqual([item.name for item in model.plugins[0].skills], ["b-first", "z-last"])
        self.assertEqual([r.source.name for r in model.relations], ["b-first", "m-mid", "z-last"])

    def test_evals_and_graders_follow_their_names_whatever_order_the_disk_gives(self):
        files = {PLUGIN: manifest()}
        for name in ("b", "c", "a"):
            files[f"evals/{name}/prompt.md"] = "x"
            files[f"evals/a/graders/{name}.md"] = "x"

        plugin = self.read(files).plugins[0]

        self.assertEqual([case.name for case in plugin.evals], ["a", "b", "c"])
        self.assertEqual([grader.name for grader in plugin.evals[0].graders], ["a", "b", "c"])


class GroupDateTests(RepoCase):
    def test_a_group_changed_when_the_last_of_its_folders_did(self):
        def git(*args, date="2026-01-02T12:00:00"):
            env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
            identity = ["-c", "user.name=a", "-c", "user.email=a@b.c", "-c", "commit.gpgsign=false"]
            command = ["git", "-C", str(self.root), *identity, *args]
            subprocess.run(command, check=True, capture_output=True, env=env)

        git("init", "-q")
        self.write({"skills/brew/SKILL.md": skill()})
        git("add", "-A")
        git("commit", "-qm", "one")
        self.write({"agents/grinder.md": agent()})
        git("add", "-A")
        git("commit", "-qm", "two", date="2026-03-04T12:00:00")
        self.write({"NOTES.md": "Of no folder of the group.\n"})
        git("add", "-A")
        git("commit", "-qm", "three", date="2026-05-06T12:00:00")

        (group,) = self.read().plugins

        self.assertEqual(group.updated, "2026-03-04")
