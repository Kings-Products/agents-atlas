import unittest

from agents_atlas._address import address, without_secrets


class AddressTests(unittest.TestCase):
    def test_user_password_query_and_fragment_are_taken_out(self):
        found = address("https://me:s3cret@example.test:8/h?key=s3cret#s3cret")

        self.assertEqual(found, "https://example.test:8/h?…")

    def test_a_variable_may_stand_for_the_port(self):
        self.assertEqual(address("http://localhost:${PORT}/h"), "http://localhost:${PORT}/h")

    def test_what_is_not_a_scheme_and_a_host_is_left_out_whole(self):
        for url in (
            "me:s3cret@example.test/h",
            "https:me:s3cret@example.test/h",
            "https:/me:s3cret@example.test/h",
            "https:\\\\me:s3cret@example.test/h",
            "https://[bad/a#s3cret",
            "https://me:s3/cret@example.test/h",
            "https://me:12/cret@example.test/h",
            "${URL}?key=s3cret",
        ):
            with self.subTest(url):
                self.assertIsNone(address(url))

    def test_an_address_in_a_text_is_cleaned(self):
        found = without_secrets("see https://me:s3cret@example.test/h and postgres://me:s3cret@db")

        self.assertNotIn("s3cret", found)
        self.assertIn("see https://example.test/h and", found)
