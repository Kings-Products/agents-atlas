import unittest

from agents_atlas._tools import group_tools


class ToolTests(unittest.TestCase):
    def test_tools_are_grouped_by_the_service_they_reach(self):
        declared = (
            "Read, Bash(git add:*, git commit:*), WebFetch, Skill, "
            "mcp__claude-in-chrome__navigate, mcp__claude_ai_Gmail__get_thread, "
            "mcp__claude_ai_Notion__notion-fetch"
        )

        groups = {group.service: group.tools for group in group_tools(declared)}

        self.assertEqual(
            groups,
            {
                "Files": ("Read",),
                "Terminal": ("Bash(git add:*, git commit:*)",),
                "Web": ("WebFetch",),
                "Other": ("Skill",),
                "Browser": ("navigate",),
                "Email": ("get_thread",),
                "Notion": ("notion-fetch",),
            },
        )

    def test_no_list_means_every_tool_and_an_empty_one_none(self):
        self.assertIsNone(group_tools(None))
        self.assertEqual(group_tools([]), ())
