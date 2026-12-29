import unittest

from agents_atlas._commands import find_commands
from agents_atlas._config import CommandRule

RULES = (CommandRule("kit", "acme/tools", {"disk": "Scripts/Disk"}),)


class CommandTests(unittest.TestCase):
    def test_commands_in_code_are_linked_to_their_folder(self):
        text = "Run `kit disk scan`.\n\n```bash\nkit other\n```\n`kit disk` again\n"

        found = find_commands(text, RULES)

        self.assertEqual(
            [(c.command, c.line, c.url) for c in found],
            [
                ("kit disk", 1, "https://github.com/acme/tools/tree/HEAD/Scripts/Disk"),
                ("kit other", 4, "https://github.com/acme/tools"),
            ],
        )

    def test_the_folder_of_a_command_is_percent_encoded_in_its_address(self):
        rule = CommandRule("kit", "acme/tools", {"disk": "My Scripts/Disk"})

        found = find_commands("Run `kit disk`.", [rule])

        self.assertEqual(found[0].url, "https://github.com/acme/tools/tree/HEAD/My%20Scripts/Disk")

    def test_an_ignored_command_is_not_listed(self):
        rule = CommandRule("kit", "acme/tools", {}, frozenset({"help"}))

        found = find_commands("Run `kit help`, then `kit disk`.", [rule])

        self.assertEqual([command.command for command in found], ["kit disk"])

    def test_prose_and_longer_words_are_not_commands(self):
        found = find_commands("The kit disk is here, `toolkit disk` too.", RULES)

        self.assertEqual(found, ())

    def test_an_inner_fence_does_not_end_the_code_block(self):
        text = "````\n```\nkit one\n````\nkit two\n"

        found = find_commands(text, RULES)

        self.assertEqual([command.command for command in found], ["kit one"])

    def test_the_excerpt_of_a_command_far_into_a_line_still_holds_it(self):
        text = f"description: {'word ' * 100}run `kit disk` then {'more ' * 50}"

        (found,) = find_commands(text, RULES)

        self.assertIn("kit disk", found.excerpt)
        self.assertLessEqual(len(found.excerpt), 200)
        self.assertTrue(found.excerpt.startswith("…"))
