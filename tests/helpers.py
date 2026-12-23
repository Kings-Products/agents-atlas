import json
import tempfile
import textwrap
import unittest
from pathlib import Path

from agents_atlas import Model, Plugin, read_repository

PLUGIN = ".claude-plugin/plugin.json"
MARKETPLACE = ".claude-plugin/marketplace.json"


def manifest(name: str = "demo", **extra: str) -> str:
    return json.dumps({"name": name, "version": "1.0.0", **extra})


def marketplace(*plugins: dict, name: str = "market") -> str:
    return json.dumps({"name": name, "owner": {"name": "Ada"}, "plugins": list(plugins)})


def skill(name: str = "brew", description: str = "Brews coffee.", body: str = "# Brew\n") -> str:
    return f"---\nname: {name}\ndescription: {description}\n---\n\n{textwrap.dedent(body)}"


def agent(
    name: str = "grinder",
    description: str = "Grinds beans.",
    body: str = "You grind.\n",
    extra: str = "",
) -> str:
    return f"---\nname: {name}\ndescription: {description}\n{extra}---\n\n{textwrap.dedent(body)}"


class RepoCase(unittest.TestCase):
    """Builds throwaway repositories from a {path: text} mapping and reads them."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "repo"
        self.root.mkdir()

    def write(self, files: dict[str, str], root: Path | None = None) -> None:
        for name, text in files.items():
            path = (root or self.root) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def read(self, files: dict[str, str] | None = None, **options) -> Model:
        self.write(files or {})
        return read_repository(self.root, **options)

    def plugin(self, files: dict[str, str], **options) -> Plugin:
        """Read a lone plugin made of `files`."""
        return self.read({PLUGIN: manifest(), **files}, **options).plugins[0]

    def problems(self, model: Model) -> list[tuple[str, str]]:
        return [(problem.path, problem.reason) for problem in model.problems]
