import unittest

from agents_atlas.render._cardgraph import Card, Edge, LegendKind, Step, Tag, build_card_graph
from agents_atlas.render._environment import create_environment
from render.support import html_problems


def cards(*keys: str) -> list[Card]:
    return [Card(key, key.upper()) for key in keys]


class LayoutTests(unittest.TestCase):
    def test_a_card_is_one_column_after_its_deepest_dependency(self):
        edges = [Edge("a", "b"), Edge("b", "c"), Edge("a", "c"), Edge("a", "d")]

        graph = build_card_graph(cards("a", "b", "c", "d"), edges)

        columns = [[node.card.key for node in column] for column in graph.columns]
        self.assertEqual(columns, [["a"], ["b", "d"], ["c"]])

    def test_a_cycle_still_gets_a_layout_and_draws_no_edge_backwards(self):
        graph = build_card_graph(cards("a", "b"), [Edge("a", "b"), Edge("b", "a")])

        self.assertEqual(sum(len(node.needs) for node in graph.nodes), 1)

    def test_an_edge_that_names_no_card_is_ignored(self):
        graph = build_card_graph(cards("a"), [Edge("x", "a")])

        self.assertEqual(graph.nodes[0].needs, ())

    def test_only_edges_with_values_carry_data_and_say_it_on_both_cards(self):
        graph = build_card_graph(cards("a", "b", "c"), [Edge("a", "b", ("x", "y")), Edge("a", "c")])

        self.assertEqual(graph.edges, [{"from": 0, "to": 1, "values": ["x", "y"]}])
        said = [(d.label, d.parts[0].text) for d in graph.nodes[1].links]
        self.assertEqual(said, [("Needs", "A"), ("Receives from A", "x, y")])
        self.assertEqual(graph.nodes[0].links[0].label, "Passes to B")

    def test_the_legend_holds_only_what_is_used(self):
        lone = build_card_graph(cards("a"), [])
        marked = build_card_graph(
            [Card("a", "A", steps=(Step("s", tags=(Tag("waits", "waits for you"),)),))], []
        )

        self.assertEqual(lone.legend, ())
        self.assertEqual([(i.kind, i.text) for i in marked.legend], [(LegendKind.TAG, "waits")])


class TemplateTests(unittest.TestCase):
    def test_two_drawings_of_one_page_keep_their_ids_apart_by_prefix(self):
        graph = build_card_graph([Card("a", "A", steps=(Step("x"),))], [])
        source = (
            '{% from "partials/cardgraph.html" import drawing %}'
            "{{ drawing(graph) }}{{ drawing(graph, 'two') }}"
        )

        found = create_environment().from_string(source).render(graph=graph)

        self.assertEqual(html_problems(found), [])
        self.assertIn('href="#two-i-chevron"', found)
        self.assertIn('aria-controls="two-steps-0"', found)


if __name__ == "__main__":
    unittest.main()
