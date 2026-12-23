import unittest

from agents_atlas._yaml import ParseError, load_yaml, split_front_matter


class FrontMatterTests(unittest.TestCase):
    def test_body_and_its_first_line_are_split_from_the_front_matter(self):
        front = split_front_matter("---\nname: a\n---\n\n# Title\n")

        self.assertEqual(
            (front.data, front.body, front.body_line, front.error),
            ({"name": "a"}, "# Title", 5, None),
        )

    def test_a_file_without_front_matter_is_all_body(self):
        front = split_front_matter("# Title\n")

        self.assertEqual((front.data, front.body), (None, "# Title"))

    def test_an_unquoted_colon_falls_back_to_one_value_per_line(self):
        text = '---\nname: a\ndescription: Does this: "that"\ntags:\n  - one\n---\n'

        front = split_front_matter(text)

        self.assertIn("invalid YAML", front.error)
        self.assertEqual(
            front.data, {"name": "a", "description": 'Does this: "that"', "tags": ["one"]}
        )

    def test_yaml_1_1_words_stay_text(self):
        data = load_yaml("a: yes\nb: off")

        self.assertEqual(data, {"a": "yes", "b": "off"})

    def test_a_document_nested_too_deeply_is_refused(self):
        with self.assertRaisesRegex(ParseError, "deeply"):
            load_yaml("[" * 300 + "]" * 300)
