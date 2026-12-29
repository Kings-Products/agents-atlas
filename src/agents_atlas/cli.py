"""Command line entry point of Agents Atlas."""

import argparse
import contextlib
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from ._config import Config, ConfigError, is_repository_name
from ._discovery import RepositoryError
from .model import Model
from .reader import read_config, read_repository
from .render import OptionsError, SiteOptions, build_site
from .render._automations import check_guides
from .render._icon import Icon, load_icon
from .render._wiki import Guides, load_guides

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


def base_url(text: str) -> str | None:
    """The value of `--base-url`; an empty one is the same as none.

    Raises:
        argparse.ArgumentTypeError: It is neither a web address nor a path from the host's root.
    """
    if not text:
        return None
    if not text.lower().startswith(("http://", "https://", "/")):
        raise argparse.ArgumentTypeError(f"{text!r} is not http(s)://... nor a path from /")
    return text


def build_parser() -> argparse.ArgumentParser:
    """Build the parser with its `inspect` and `build` subcommands."""
    parser = argparse.ArgumentParser(
        prog="agents-atlas",
        description="A reference site of Claude Code plugins, skills, agents, commands and hooks.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subcommands = parser.add_subparsers(dest="command", required=True)

    inspect = subcommands.add_parser("inspect", help="print the model of a repository as JSON")
    _add_reader_options(inspect)
    inspect.add_argument("-o", "--output", type=Path, help="write the JSON here instead of stdout")

    build = subcommands.add_parser("build", help="write the static site of a repository")
    _add_reader_options(build)
    build.add_argument("-o", "--output", type=Path, required=True, help="folder of the site")
    build.add_argument(
        "--style",
        default=SiteOptions.__dataclass_fields__["style"].default,
        metavar="NAME|FILE.css",
        help="built-in style, or a CSS file loaded after the default one",
    )
    build.add_argument(
        "--site-name", help="title of the site (default: marketplace, plugin or folder name)"
    )
    build.add_argument(
        "--base-url",
        type=base_url,
        help="prefix of every internal link and asset: http(s)://... or a path that starts with /",
    )
    build.add_argument(
        "--guides",
        type=Path,
        metavar="PATH",
        help="folder of Markdown guides; wins over guides.path of the config file",
    )
    build.add_argument(
        "--host-page",
        type=Path,
        metavar="PAGE.html",
        help="built page of your own site, holding <!-- agents-atlas:content -->, to use as the "
        "template of every page",
    )
    return parser


def _add_reader_options(parser: argparse.ArgumentParser) -> None:
    """The arguments of every subcommand that reads a repository."""
    parser.add_argument("repo", type=Path, help="folder of the repository")
    parser.add_argument(
        "--plugin-path",
        action="append",
        default=[],
        metavar="NAME=PATH",
        type=plugin_path,
        help="local copy of a plugin that lives in another repository (repeatable)",
    )
    parser.add_argument(
        "--repository",
        metavar="OWNER/NAME",
        type=repository_name,
        help="name of the repository (default: origin remote)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        help="configuration file (default: agents-atlas.yml in the repo)",
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line.

    Args:
        argv: The arguments after the program name; defaults to `sys.argv`.

    Returns:
        The exit code: 0 on success, 2 for a usage error, 1 when the output cannot be written.
    """
    args = build_parser().parse_args(argv)
    if not args.repo.is_dir():
        return _usage_error(f"{args.repo} is not a folder")
    try:
        model = read_repository(args.repo, args.repository, args.config, dict(args.plugin_path))
        guides, icon, config = None, None, Config()
        if args.command == "build":
            guides = load_guides(args.repo, args.config, args.guides, model.plugins)
            check_guides(model, guides, hosted=args.host_page is not None)
            icon = load_icon(args.repo, args.config)
            config = read_config(args.repo, args.config)
    except (ConfigError, RepositoryError) as error:
        return _usage_error(str(error))
    if args.command == "inspect":
        return _inspect(model, args)
    return _build(model, guides, icon, config, args)


def _inspect(model: Model, args: argparse.Namespace) -> int:
    """Print or save the JSON model of the repository."""
    text = json.dumps(model.to_dict(), indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    return _write_text(text, args.output)


def _build(
    model: Model,
    guides: Guides | None,
    icon: Icon | None,
    config: Config,
    args: argparse.Namespace,
) -> int:
    """Write the site of the repository and report what could not be read."""
    options = SiteOptions(
        style=args.style,
        site_name=args.site_name,
        base_url=args.base_url,
        guides=guides,
        icon=icon,
        llms=config.llms,
        host_page=args.host_page,
        host=config.host,
    )
    copies = [path for _, path in args.plugin_path]
    notes: list[str] = []
    try:
        written = build_site(
            model,
            args.output,
            options,
            folder_name=args.repo.resolve().name,
            source_roots=[args.repo, *copies],
            read_files=[args.config] if args.config else [],
            notes=notes,
        )
    except OptionsError as error:
        return _usage_error(str(error))
    except OSError as error:
        print(f"agents-atlas: cannot write {args.output}: {error}", file=sys.stderr)
        return WRITE_ERROR_EXIT_CODE
    for note in notes:
        print(f"agents-atlas: {note}", file=sys.stderr)
    for problem in model.problems:
        where = f"{problem.plugin}: {problem.path}" if problem.plugin else problem.path
        print(f"agents-atlas: {where}: {problem.reason}", file=sys.stderr)
    for problem in guides.problems if guides else []:
        print(f"agents-atlas: guides: {problem.path}: {problem.reason}", file=sys.stderr)
    print(f"{len(written)} pages written to {args.output}", file=sys.stderr)
    return 0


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
