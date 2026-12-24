"""The documentation as plain Markdown, following https://llmstxt.org."""

import re
from pathlib import Path

from agents_atlas._markdown import summary

from . import DocsError
from .wiki import Page, convert, copy_path


def _description(body: str, page: Page) -> str:
    """The first sentence of the paragraph under the title, without its links."""
    lead = body.split("\n\n", 1)[0]
    if not lead or re.match(r"#|\||```|~~~|>|!|<|[-*+] |\d+\. ", lead):
        raise DocsError(f"{page.name}.md has no paragraph under its title, to describe it")
    return summary(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", lead))


def write_llms(
    wiki: Path,
    site: Path,
    pages: list[Page],
    site_url: str,
    repo_url: str,
    name: str,
    description: str,
) -> None:
    """Writes the Markdown copy of every page, `llms.txt` and `llms-full.txt` into the site.

    Args:
        wiki: Folder of the wiki.
        site: Folder of the built site.
        pages: The pages, in the order of the sidebar.
        site_url: Address of the site, ending in `/`.
        repo_url: Address of the repository.
        name: Name of the product.
        description: What the product is.

    Raises:
        DocsError: If a page does not start with a paragraph under its title.
    """
    more = f"[All pages in one file]({site_url}llms-full.txt), [GitHub repository]({repo_url})."
    index = [f"# {name}", "", f"> {description}", "", more]
    full = []
    section = None
    for page in pages:
        source = (wiki / f"{page.name}.md").read_text(encoding="utf-8")
        text = convert(source, page, pages, site_url)[0].strip() + "\n"
        path = copy_path(page.path)
        target = site / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        body = re.sub(r"\A# .*", "", text).strip()
        if page.section != section:
            section = page.section
            index += ["", f"## {section or 'Docs'}", ""]
        index.append(f"- [{page.title}]({site_url}{path}): {_description(body, page)}")
        full.append(f"# {page.title}\n\nAddress: {site_url}{path}\n\n{body}\n")
    (site / "llms.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    (site / "llms-full.txt").write_text("\n".join(full), encoding="utf-8")
