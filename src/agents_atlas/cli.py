"""Command line entry point of Agents Atlas."""

import argparse
import contextlib
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from ._config import ConfigError, is_repository_name
from ._discovery import RepositoryError
from .reader import read_repository

USAGE_EXIT_CODE = 2
WRITE_ERROR_EXIT_CODE = 1


def repository_name(text: str) -> str:
    """Check the `owner/name` form of the `--repository` option and return it unchanged."""
    if not is_repository_name(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not in the form owner/name")
    return text


def plugin_path(text: str) -> tuple[str, Path]:
    """Split the `NAME=PATH` form of the `--plugin-path` option."""
    name, separator, path = text.partition("=")
    if not (name and separator and path):
        raise argparse.ArgumentTypeError(f"{text!r} is not in the form NAME=PATH")
    return name, Path(path)


def build_parser() -> argparse.ArgumentParser:
    """Build the parser with its `inspect` subcommand."""
    parser = argparse.ArgumentParser(
        prog="agents-atlas",
        description="Generate reference documentation from a Claude Code plugin repository.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subcommands = parser.add_subparsers(dest="command", required=True)

    inspect = subcommands.add_parser("inspect", help="print the model of a repository as JSON")
    inspect.add_argument("repo", type=Path, help="path of the marketplace or plugin repository")
    inspect.add_argument("-o", "--output", type=Path, help="write the JSON here instead of stdout")
    inspect.add_argument(
        "--plugin-path",
        action="append",
        default=[],
        metavar="NAME=PATH",
        type=plugin_path,
        help="local copy of a plugin that lives in another repository (repeatable)",
    )
    inspect.add_argument(
        "--repository",
        metavar="OWNER/NAME",
        type=repository_name,
        help="name of the repository (default: origin remote)",
    )
    inspect.add_argument(
        "--config",
        type=Path,
        help="config file with commands and exclude (default: agents-atlas.yml in the repo)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line.

    Args:
        argv: The arguments after the program name; defaults to `sys.argv`.

    Returns:
        The exit code: 0 on success, 2 for a usage error, 1 when the output cannot be written.
    """
    args = build_parser().parse_args(argv)
    return _inspect(args)


def _inspect(args: argparse.Namespace) -> int:
    """Print or save the JSON model of the repository."""
    if not args.repo.is_dir():
        return _usage_error(f"{args.repo} is not a folder")
    try:
        model = read_repository(args.repo, args.repository, args.config, dict(args.plugin_path))
    except (ConfigError, RepositoryError) as error:
        return _usage_error(str(error))
    text = json.dumps(model.to_dict(), indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    return _write_text(text, args.output)


def _usage_error(message: str) -> int:
    print(f"agents-atlas: {message}", file=sys.stderr)
    return USAGE_EXIT_CODE


def _write_text(text: str, output: Path | None) -> int:
    """Write `text` to `output` or stdout and return the exit code."""
    try:
        if output:
            output.write_text(text, encoding="utf-8")
        else:
            _write_stdout(text)
    except BrokenPipeError:
        _discard_stdout()
        return WRITE_ERROR_EXIT_CODE
    except OSError as error:
        print(f"agents-atlas: cannot write {output or 'stdout'}: {error}", file=sys.stderr)
        return WRITE_ERROR_EXIT_CODE
    return 0


def _write_stdout(text: str) -> None:
    """Write UTF-8 bytes when the stream allows it, whatever the terminal encoding is."""
    stream = getattr(sys.stdout, "buffer", None)
    if stream is not None:
        stream.write(text.encode("utf-8"))
        stream.flush()
    else:
        sys.stdout.write(text)
        sys.stdout.flush()


def _discard_stdout() -> None:
    """Point stdout at the null device so the flush at exit does not fail on a closed pipe."""
    with contextlib.suppress(OSError, ValueError):
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
