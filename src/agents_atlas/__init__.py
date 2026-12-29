"""Agents Atlas: reference documentation generated from Claude Code extensions.

The public API is `read_repository`, which reads a repository folder into a `Model`, and the model
types it returns.
"""

from importlib.metadata import PackageNotFoundError, version

from ._config import ConfigError
from ._discovery import RepositoryError
from .model import (
    Agent,
    Automation,
    AutomationCard,
    AutomationOption,
    AutomationStep,
    Command,
    Eval,
    Grader,
    Handover,
    Hook,
    ItemKind,
    ItemRef,
    Marketplace,
    Model,
    Plugin,
    PluginKind,
    Problem,
    Relation,
    RelationKind,
    Skill,
    SlashCommand,
    Step,
    ToolGroup,
)
from .reader import read_repository

try:
    __version__ = version("agents-atlas")
except PackageNotFoundError:  # running from a source tree that was never installed
    __version__ = "0+unknown"

__all__ = [
    "Agent",
    "Automation",
    "AutomationCard",
    "AutomationOption",
    "AutomationStep",
    "Command",
    "ConfigError",
    "Eval",
    "Grader",
    "Handover",
    "Hook",
    "ItemKind",
    "ItemRef",
    "Marketplace",
    "Model",
    "Plugin",
    "PluginKind",
    "Problem",
    "Relation",
    "RelationKind",
    "RepositoryError",
    "Skill",
    "SlashCommand",
    "Step",
    "ToolGroup",
    "__version__",
    "read_repository",
]
