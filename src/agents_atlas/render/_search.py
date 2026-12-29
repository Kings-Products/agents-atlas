"""`data.js`: what the search and the sidebar need of the whole site.

Loaded as a script, not fetched, so that it also works from `file://`.
"""

import json
from pathlib import Path

from ..model import ItemKind, Plugin, PluginKind, Skill
from ._context import SiteContext
from ._format import entry_title, headline, typed_name
from ._hooks import hook_rows
from ._links import ASSETS_DIR, INDEX_PATH
from ._markdown import first_paragraph, heading_titles, render_inline

DATA_JS = "data.js"


def write_search_data(ctx: SiteContext, output: Path) -> None:
    """Write the entries of every plugin, skill folder, skill, agent, command, script and guide.

    They go into the assets folder, with one more entry for each page attached to an item.

    Each entry has its name (`n`), kind (`k`), address from the root of the site (`u`), summary
    (`s`) and searched text (`t`); skills, agents and commands also name their plugin (`p`) and its
    page (`g`). A skill folder names what it is in `p`.
    """
    pages = ctx.pages
    entries = [_entry(ctx, plugin) for plugin in ctx.model.plugins]
    entries += _hook_entries(ctx)
    for ref, item in ctx.items.items():
        data = item.data
        phrases = data.phrases if isinstance(data, Skill) else ()
        if ref.kind is ItemKind.COMMAND:
            phrases = (typed_name(item.plugin, ref.name), *phrases)
        entries.append(
            {
                "n": ref.name,
                "k": str(ref.kind),
                "p": ref.plugin,
                "g": pages.plugin(ref.plugin),
                "u": pages.item(ref),
                "s": _plain(headline(data.summary)),
                "t": " ".join([data.description, *phrases]),
            }
        )
    for name, users in sorted(ctx.scripts.items()):
        command = users[0][1]
        used = ", ".join(dict.fromkeys(ref.name for ref, _ in users))
        entries.append(
            {
                "n": name,
                "k": "script",
                "p": command.repository,
                "u": command.url,
                "s": f"Used by {used}",
                "t": command.folder or "",
            }
        )
    for guide in ctx.guides.pages if ctx.guides else []:
        entries.append(
            {
                "n": guide.title,
                "k": "guide",
                "p": "Guide",
                "u": pages.guide(guide.name),
                "s": ctx.guide_summaries[guide.name],
                "t": " ".join(heading_titles(guide.body, wiki=True)),
            }
        )
    for guide in ctx.documents.attachments if ctx.documents else []:
        owner = ctx.attached_to[guide.name][0]
        entries.append(
            {
                "n": guide.title,
                "k": str(owner.kind),
                "p": owner.name,
                "u": f"{pages.item(owner)}#{ctx.anchors[guide.name]}",
                "s": first_paragraph(guide.body, wiki=True),
                "t": " ".join(heading_titles(guide.body, wiki=True)),
            }
        )
    for automation in ctx.model.automations:
        words = [automation.group or "", *automation.trigger]
        for card in automation.cards:
            words += [card.name, card.description or "", *(step.name for step in card.steps)]
        entries.append(
            {
                "n": automation.name,
                "k": "automation",
                "p": "Automation",
                "u": pages.automation(automation.id),
                "s": automation.description or "",
                "t": " ".join(filter(None, words)),
            }
        )
    text = json.dumps({"find": entries}, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    (output / ASSETS_DIR / DATA_JS).write_text(
        f"window.ATLAS={text};\n", encoding="utf-8", newline="\n"
    )


def _entry(ctx: SiteContext, plugin: Plugin) -> dict[str, str]:
    entry = {
        "n": plugin.name,
        "k": str(plugin.kind),
        "u": ctx.pages.plugin(plugin.name),
        "s": _plain(plugin.description or ""),
        "t": plugin.description or "",
    }
    if plugin.kind is PluginKind.FOLDER:
        entry["p"] = entry_title(ctx.model.plugins, plugin.kind)
    if plugin.name in ctx.hook_counts:
        entry["h"] = ctx.hook_counts[plugin.name]
    return entry


def _hook_entries(ctx: SiteContext) -> list[dict[str, str]]:
    # The addresses of this file are from the root of the site, as seen from Home.
    links = ctx.links(INDEX_PATH)
    found = []
    for plugin in ctx.model.plugins:
        for row in hook_rows(ctx, links, plugin, ctx.hooks_of(plugin)):
            page = f"{ctx.pages.plugin(plugin.name)}#hooks"
            words = [row.event, row.matcher or "", *row.conditions, row.code or ""]
            found.append(
                {
                    "n": row.event,
                    "k": "hook",
                    "p": plugin.name,
                    "u": page,
                    "s": f"{row.phrase}: {row.run.text}",
                    "t": " ".join(filter(None, words)),
                }
            )
    return found


def _plain(text: str) -> str:
    """A summary without the marks of Markdown."""
    return render_inline(text, links=False).striptags()
