import unittest

from agents_atlas._yaml import ParseError, jsonable, load_yaml, split_front_matter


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

    def test_aliases_that_expand_too_far_are_refused(self):
        lines = ["a: &a [x, x, x, x, x, x, x, x, x, x]"]
        for previous, name in zip("abcdef", "bcdefg", strict=True):
            lines.append(f"{name}: &{name} [{', '.join([f'*{previous}'] * 10)}]")

        front = split_front_matter("---\n" + "\n".join(lines) + "\n---\n")

        self.assertIn("too many values", front.error)

    def test_an_alias_to_its_own_node_is_refused(self):
        front = split_front_matter("---\na: &a [*a]\n---\n")

        self.assertIn("contains it", front.error)

    def test_numbers_json_cannot_hold_become_text(self):
        front = split_front_matter("---\na: .nan\nb: -.inf\n---\n")

        self.assertEqual(front.data, {"a": ".nan", "b": "-.inf"})

    def test_a_number_too_long_to_print_is_refused(self):
        for text in ("x: " + "9" * 5000, "x: 0x" + "f" * 5000):
            with self.subTest(text=text[:8]), self.assertRaisesRegex(ParseError, "unreadable"):
                load_yaml(text)

    def test_surrogate_values_and_keys_are_replaced(self):
        data = jsonable({"\ud800": "\udcff"})

        self.assertEqual(data, {"\ufffd": "\ufffd"})
