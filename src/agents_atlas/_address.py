"""Addresses written in a repository, without the parts that may hold credentials."""

import re
from urllib.parse import urlsplit, urlunsplit

_SCHEMES = frozenset({"http", "https", "ws", "wss"})
_VARIABLE = re.compile(r"\$\{[^}]*\}|\$\w+")
_IN_TEXT = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://[^\s\"'<>`]+")


def address(url: str) -> str | None:
    """An address without its user, password, query and fragment.

    Returns:
        None when it does not read as a scheme and a host, since any part of it could be a secret.
    """
    if "\\" in url or any(character.isspace() for character in url):
        return None
    try:
        parts = urlsplit(url)
        host = parts.netloc.rsplit("@", 1)[-1]
        # A variable may stand for the port, which must otherwise be a number.
        urlsplit("//" + _VARIABLE.sub("0", host)).port  # noqa: B018
    except ValueError:
        return None
    if parts.scheme not in _SCHEMES or not host or host.startswith(":"):
        return None
    # An unescaped slash in a password puts the real host in the path.
    if ":" in host and "@" in parts.path:
        return None
    query = "…" if parts.query else ""
    return urlunsplit((parts.scheme, host, parts.path, query, ""))


def without_secrets(text: str) -> str:
    """A text with every address in it cleaned, and the ones that cannot be read left out."""
    return _IN_TEXT.sub(lambda found: address(found[0]) or "(address not shown)", text)
