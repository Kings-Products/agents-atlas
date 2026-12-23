"""Facts read from the git repository a folder is the root of.

Every function tolerates a plain folder. A folder inside a repository, but not its root, has no
facts: they would describe the enclosing repository, not the folder.
"""

import os
import re
import subprocess
from pathlib import Path

_GITHUB_REMOTE = re.compile(
    r"(?:(?:https?|ssh|git)://(?:[^@/]*@)?(?:www\.|ssh\.)?github\.com(?::\d+)?/|(?:[^@/:]+@)?github\.com:)"
    r"([\w-]+)/([\w.-]+?)(?:\.git)?/?",
    re.IGNORECASE,
)
_GIT_TIMEOUT_SECONDS = 30
_COMMIT_MARK = "\x01"
_FIELD_MARK = "\x02"
# Set by git hooks and some tools: they would point every call at another repository.
_REDIRECTING_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
# The folder may come from someone else, and its `.git/config` can name programs git would run:
# a file system monitor, hooks, or the ssh command of a remote that a partial clone fetches missing
# objects from. Every call switches those off, never fetches and takes no optional lock.
_SAFE_OPTIONS = (
    "--no-optional-locks",
    "-c",
    "log.showSignature=false",
    "-c",
    "log.showRoot=true",
    "-c",
    "core.fsmonitor=false",
    "-c",
    f"core.hooksPath={os.devnull}",
    "-c",
    "protocol.allow=never",
)
_SAFE_ENVIRONMENT = {
    "GIT_NO_LAZY_FETCH": "1",
    "GIT_ALLOW_PROTOCOL": "none",
    "GIT_TERMINAL_PROMPT": "0",
}


def parse_remote(url: str) -> str | None:
    """Return `owner/name` from a github.com remote URL (https, ssh or scp style), else None.

    Other hosts give None, so that no link to github.com is made up for them.
    """
    found = _GITHUB_REMOTE.fullmatch(url.strip())
    return f"{found.group(1)}/{found.group(2)}" if found else None


def repository_name(repo: Path) -> str | None:
    """Return `owner/name` from the `origin` remote of `repo`, or None."""
    url = _git_at_root(repo, "remote", "get-url", "origin")
    return parse_remote(url) if url else None


def commit_sha(repo: Path) -> str | None:
    """Return the commit SHA of HEAD, or None when there is none."""
    return _git_at_root(repo, "rev-parse", "HEAD") or None


def last_changes(repo: Path) -> tuple[dict[str, str], bool]:
    """Map every file and folder of the history of `repo` to the date of its last commit.

    Paths are relative to the root, which itself is the empty string. One `git log` answers for
    every item. Empty without git.

    Returns:
        The dates, and whether the history is shallow. The oldest commits of a shallow clone list
        every file of the repository as their own change, so their dates are left out.
    """
    shallow = _git_at_root(repo, "rev-parse", "--is-shallow-repository") == "true"
    form = f"--format={_COMMIT_MARK}%P{_FIELD_MARK}%cs"
    out = _git_at_root(repo, "log", form, "--name-only", "--no-renames", "-z")
    dates: dict[str, str] = {}
    date = ""
    for token in (out or "").split("\0"):
        token = token.lstrip("\n")
        if token.startswith(_COMMIT_MARK):
            header, _, token = token[1:].partition("\n")
            parents, _, date = header.partition(_FIELD_MARK)
            if shallow and not parents:
                date = ""
            token = token.lstrip("\n")
        if not (token and date):
            continue
        parts = token.split("/")
        for end in range(len(parts) + 1):
            path = "/".join(parts[:end])
            dates[path] = max(date, dates.get(path, ""))
    return dates, shallow


def _git_at_root(repo: Path, *args: str) -> str | None:
    """Run git in `repo` only when `repo` is the top folder of its working tree.

    Git looks for a repository in the parents of a folder; this does not, so a folder inside a
    repository does not report that repository's facts. The top folder holds `.git` (a folder, or
    a file for a worktree or a submodule).
    """
    if not (repo / ".git").exists():
        return None
    return _git(repo, *args)


def _git(repo: Path, *args: str) -> str | None:
    """Run git in `repo` and return its trimmed output, or None when it fails or is missing."""
    out = git_bytes(repo, *args)
    return out.decode("utf-8", errors="replace").strip() if out is not None else None


def git_bytes(repo: Path, *args: str) -> bytes | None:
    """Run git in `repo` with the safe options and return its raw output, or None on failure."""
    try:
        done = subprocess.run(
            ["git", *_SAFE_OPTIONS, "-C", str(repo), *args],
            capture_output=True,
            check=False,
            env=_environment(),
            timeout=_GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _environment() -> dict[str, str]:
    """Return the environment of a git call."""
    kept = {name: value for name, value in os.environ.items() if name not in _REDIRECTING_VARIABLES}
    return {**kept, **_SAFE_ENVIRONMENT}
