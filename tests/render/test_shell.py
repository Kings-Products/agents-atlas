import unittest

from render.support import FULL_FILES, SiteCase, read_page


class ShellTests(SiteCase):
    def setUp(self):
        super().setUp()
        self.site = self.build(FULL_FILES)

    def test_the_tree_holds_the_items_of_the_open_plugin_only(self):
        page = read_page(self.site, "skills/cafe.brew.html")

        lists = [e.text for e in page.find("li", cls="tree-plugin")]
        self.assertIn("taste", lists[0])
        self.assertNotIn("grinder", lists[1])

    def test_the_current_page_is_marked_once(self):
        current = [
            e.attrs["href"]
            for e in read_page(self.site, "skills/taste.html").find("a", aria_current="page")
        ]

        self.assertEqual(current, ["taste.html"])

    def test_a_plugin_page_is_marked_in_the_tree(self):
        current = read_page(self.site, "plugins/cafe.html").find("a", aria_current="page")

        self.assertEqual([e.attrs["href"] for e in current], ["cafe.html"])

    def test_the_title_and_footer_name_the_site_and_its_repository(self):
        home = read_page(self.site, "index.html")
        page = read_page(self.site, "skills/taste.html")

        self.assertEqual(home.find("title")[0].text, "shop · Agents Atlas")
        self.assertEqual(page.find("title")[0].text, "taste · shop")
        self.assertIn("https://github.com/acme/tools", home.hrefs())


if __name__ == "__main__":
    unittest.main()
