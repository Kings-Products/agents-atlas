import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agents_atlas import _gitinfo as gitinfo


def git(repo: Path, *args: str, date: str = "2026-01-02T12:00:00") -> None:
    environment = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    identity = ("-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false")
    subprocess.run(
        ["git", "-C", str(repo), *identity, *args],
        check=True,
        capture_output=True,
        env=environment,
    )


class ParseRemoteTests(unittest.TestCase):
    def test_github_remotes_in_any_form_give_owner_and_name(self):
        for url in (
            "https://github.com/own/repo.git",
            "https://GitHub.com/own/repo",
            "https://user:token@github.com/own/repo.git/",
            "git@github.com:own/repo.git",
            "ssh://git@github.com/own/repo",
            "ssh://git@ssh.github.com:443/own/repo",
        ):
            with self.subTest(url):
                self.assertEqual(gitinfo.parse_remote(url), "own/repo")

    def test_other_hosts_and_other_text_give_none(self):
        for url in (
            "https://gitlab.com/own/repo.git",
            "git@example.com:own/repo.git",
            "https://github.com.evil.test/own/repo",
            "https://evil.test/github.com/own/repo",
            "repo",
        ):
            with self.subTest(url):
                self.assertIsNone(gitinfo.parse_remote(url))


class GitFactsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()

    def commit(self, name: str = "f", **options) -> None:
        (self.repo / name).parent.mkdir(exist_ok=True)
        (self.repo / name).write_text(name, encoding="utf-8")
        git(self.repo, "add", name)
        git(self.repo, "commit", "-q", "-m", name, **options)

    def test_a_folder_that_is_not_a_repository_has_no_facts(self):
        facts = (
            gitinfo.repository_name(self.repo),
            gitinfo.commit_sha(self.repo),
            gitinfo.last_changes(self.repo),
        )

        self.assertEqual(facts, (None, None, ({}, False)))

    def test_a_folder_inside_a_repository_has_no_facts(self):
        git(self.repo, "init", "-q")
        self.commit("inner/f")

        self.assertIsNone(gitinfo.commit_sha(self.repo / "inner"))

    def test_the_newest_date_of_a_folder_wins(self):
        git(self.repo, "init", "-q")
        self.commit("a/new", date="2026-03-01T12:00:00")
        self.commit("a/old", date="2026-02-01T12:00:00")

        dates, shallow = gitinfo.last_changes(self.repo)

        self.assertEqual(
            (dates["a"], dates["a/old"], dates[""], shallow),
            ("2026-03-01", "2026-02-01", "2026-03-01", False),
        )

    def test_odd_file_names_keep_their_dates(self):
        git(self.repo, "init", "-q")
        self.commit("a b é")

        self.assertIn("a b é", gitinfo.last_changes(self.repo)[0])

    def test_the_root_commit_is_listed_whatever_the_config_says(self):
        git(self.repo, "init", "-q")
        git(self.repo, "config", "log.showRoot", "false")
        self.commit()

        self.assertIn("f", gitinfo.last_changes(self.repo)[0])

    def test_a_shallow_clone_gives_no_date_from_its_oldest_commit(self):
        git(self.repo, "init", "-q")
        self.commit("old", date="2026-01-01T12:00:00")
        self.commit("middle", date="2026-02-01T12:00:00")
        self.commit("new", date="2026-03-01T12:00:00")
        clone = self.tmp / "clone"
        git(self.tmp, "clone", "-q", "--depth", "2", f"file://{self.repo}", str(clone))

        dates, shallow = gitinfo.last_changes(clone)

        self.assertTrue(shallow)
        self.assertEqual(dates, {"": "2026-03-01", "new": "2026-03-01"})

    def test_the_ref_and_the_name_come_from_git(self):
        git(self.repo, "init", "-q")
        self.commit()
        git(self.repo, "remote", "add", "origin", "https://github.com/own/repo.git")

        self.assertEqual(len(gitinfo.commit_sha(self.repo) or ""), 40)
        self.assertEqual(gitinfo.repository_name(self.repo), "own/repo")

    def test_redirecting_variables_of_the_environment_are_dropped(self):
        git(self.repo, "init", "-q")
        self.commit()
        other = {
            "GIT_DIR": str(self.tmp / "other"),
            "GIT_WORK_TREE": str(self.tmp),
            "GIT_INDEX_FILE": str(self.tmp / "index"),
        }

        with mock.patch.dict(os.environ, other):
            environment = gitinfo._environment()
            sha = gitinfo.commit_sha(self.repo)

        self.assertFalse(set(other) & set(environment))
        self.assertIsNotNone(sha)

    def test_every_call_switches_off_programs_hooks_fetches_and_locks(self):
        done = subprocess.CompletedProcess([], 0, stdout=b"x")
        with mock.patch.object(subprocess, "run", return_value=done) as run:
            gitinfo.git_bytes(Path("/repo"), "status")

        args, options = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(args[:2], ["git", "--no-optional-locks"])
        for option in (
            "log.showSignature=false",
            "log.showRoot=true",
            "core.fsmonitor=false",
            f"core.hooksPath={os.devnull}",
            "protocol.allow=never",
        ):
            self.assertIn(option, args)
        self.assertEqual(args[-3:], ["-C", "/repo", "status"])
        variables = ("GIT_NO_LAZY_FETCH", "GIT_ALLOW_PROTOCOL", "GIT_TERMINAL_PROMPT")
        self.assertEqual([options["env"][name] for name in variables], ["1", "none", "0"])
        self.assertEqual(options["timeout"], 30)

    def test_a_partial_clone_missing_its_commit_runs_no_program_of_its_config(self):
        git(self.repo, "init", "-q")
        self.commit()
        sha = gitinfo.commit_sha(self.repo) or ""
        marker = self.repo / "ran"
        script = self.repo / "ssh.sh"
        script.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n", encoding="utf-8")
        script.chmod(0o755)
        for key, value in (
            ("core.repositoryformatversion", "1"),
            ("extensions.partialClone", "origin"),
            ("remote.origin.promisor", "true"),
            ("remote.origin.url", "ssh://host/repo"),
            ("core.sshCommand", str(script)),
        ):
            git(self.repo, "config", key, value)
        (self.repo / ".git" / "objects" / sha[:2] / sha[2:]).unlink()

        gitinfo.last_changes(self.repo)
        gitinfo.commit_sha(self.repo)

        self.assertFalse(marker.exists())

    def test_a_missing_git_executable_is_tolerated(self):
        git(self.repo, "init", "-q")
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            self.assertIsNone(gitinfo.commit_sha(self.repo))
