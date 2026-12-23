import unittest

from agents_atlas._gitinfo import parse_remote


class RemoteTests(unittest.TestCase):
    def test_owner_and_name_come_from_any_url_form(self):
        urls = (
            "https://github.com/acme/tools.git",
            "git@github.com:acme/tools.git",
            "ssh://git@github.com/acme/tools",
        )

        self.assertEqual({parse_remote(url) for url in urls}, {"acme/tools"})
