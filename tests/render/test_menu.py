import json
import unittest
from typing import ClassVar

from agents_atlas._config import HostConfig
from agents_atlas.render._menu import (
    MenuClasses,
    MenuEntry,
    MenuGroup,
    menu_groups,
    menu_html,
    menu_json,
)
from render.support import FULL_FILES, SiteCase

GROUPS = (
    MenuGroup("Actions", "index.html#c-actions", (MenuEntry("a<b", "actions/a.html", True),)),
)


class MenuHtmlTests(unittest.TestCase):
    def test_the_default_is_a_nested_list_that_marks_the_current_page(self):
        html = menu_html(GROUPS, HostConfig())

        self.assertEqual(
            html,
            '<ul>\n<li><a href="index.html#c-actions">Actions</a>\n<ul>\n'
            '<li class="current"><a href="actions/a.html" aria-current="page">a&lt;b</a></li>\n'
            "</ul></li>\n</ul>\n",
        )

    def test_an_address_is_escaped_in_a_configured_template(self):
        groups = (MenuGroup("g", "g.html", (MenuEntry("e", 'a"&.html', False),)),)
        host = HostConfig(item='<a href="{href}">{label}</a>')

        html = menu_html(groups, host)

        self.assertIn('href="a&quot;&amp;.html"', html)

    def test_configured_templates_replace_the_markup(self):
        host = HostConfig(
            group="<h2>{label}</h2><div>{items}</div>",
            item='<a class="x {class}" href="{href}"{aria}>{label}</a>',
            current="on",
        )

        html = menu_html(GROUPS, host)

        self.assertIn('<a class="x on" href="actions/a.html" aria-current="page">a&lt;b</a>', html)
        self.assertNotIn("<ul", html)

    def test_classes_of_the_host_menu_are_copied_and_numbered_levels_grow(self):
        classes = MenuClasses(item=("toctree-l1",), link=("internal",), current_item=("current",))

        html = menu_html(GROUPS, HostConfig(), classes)

        self.assertIn('<li class="toctree-l2 current">', html)
        self.assertIn('<li class="toctree-l3 current">', html)
        self.assertIn('<a class="internal" href="actions/a.html" aria-current="page">', html)


class MenuDataTests(SiteCase):
    def labels(self, groups) -> dict[str, list[str]]:
        return {g.label: [e.label for e in g.entries] for g in groups}

    def test_the_groups_hold_the_pages_and_the_plugins(self):
        ctx = self.context(FULL_FILES)

        groups = menu_groups(ctx, ctx.links("index.html"))

        self.assertEqual(
            self.labels(groups),
            {"Overview": ["Home", "Flow", "Icons"], "Plugins": ["cafe", "bar", "far"]},
        )

    def test_only_the_items_of_the_opened_plugin_are_listed(self):
        ctx = self.context(FULL_FILES)

        groups = menu_groups(ctx, ctx.links("index.html"), ctx.model.plugins[:1])

        self.assertEqual(self.labels(groups)["cafe: skills"], ["brew", "taste"])
        self.assertNotIn("bar: skills", self.labels(groups))

    def test_automations_are_listed_by_group(self):
        files = {
            **FULL_FILES,
            "agents-atlas.yml": "automations: {path: flows}\n",
            "flows/sweep.yml": "name: Sweep\ndescription: Reads\ncards:\n  a: {name: A}\n",
        }
        ctx = self.context(files)

        groups = menu_groups(ctx, ctx.links("index.html"))

        self.assertEqual(self.labels(groups)["Automations"], ["Sweep"])

    def test_the_json_holds_every_item_with_links_relative_to_the_site_folder(self):
        data = json.loads(menu_json(self.context(FULL_FILES)))

        self.assertEqual(data["catalog"], "index.html")
        items = [item for group in data["groups"] for item in group["items"]]
        self.assertIn({"label": "brew", "url": "skills/bar.brew.html"}, items)
        self.assertIn({"label": "grinder", "url": "agents/cafe.grinder.html"}, items)


class OpenGroupTests(SiteCase):
    FILES: ClassVar = {
        **FULL_FILES,
        "agents-atlas.yml": "automations: {path: flows}\n",
        "flows/a.yml": "name: A\ngroup: One\ncards: {x: {name: X}}\n",
        "flows/b.yml": "name: B\ngroup: Two\ncards: {x: {name: X}}\n",
    }

    def marked(self, path: str) -> list[str]:
        ctx = self.context(self.FILES)
        groups = menu_groups(ctx, ctx.links(path))
        return [group.label for group in groups if group.current]

    def test_an_index_page_is_marked_on_the_first_group_that_leads_to_it(self):
        self.assertEqual(self.marked("automations/index.html"), ["One"])

    def test_no_group_is_marked_when_an_entry_is_the_open_page(self):
        self.assertEqual(self.marked("index.html"), [])

    def test_the_link_of_the_open_group_says_it_is_the_current_page(self):
        groups = (MenuGroup("g", "g.html", (), True),)

        html = menu_html(groups, HostConfig())
        configured = menu_html(groups, HostConfig(group='<p class="{class}"{aria}>{items}</p>'))

        self.assertIn('<li class="current"><a href="g.html" aria-current="page">g</a>', html)
        self.assertEqual(configured, '<p class="current" aria-current="page"></p>\n')


if __name__ == "__main__":
    unittest.main()
