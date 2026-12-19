from unittest import TestCase

from support import ScratchTestCase

from boards import Builder
from copper_graph import NetGraph, Step, build, pad_name
from pcbnew import B_Cu, F_Cu


class GraphSearchTest(TestCase):
    def test_shortest_path_wins_over_fewer_steps(self) -> None:
        graph = NetGraph(None, "N")
        graph.connect("a", "b", Step("track", 10.0))
        graph.connect("a", "c", Step("track", 1.0))
        graph.connect("c", "d", Step("track", 1.0))
        graph.connect("d", "b", Step("track", 1.0))
        distances, _ = graph.distances(["a"])
        self.assertEqual(distances["b"], 3.0)
        nodes, steps = graph.path("a", "b")
        self.assertEqual(nodes, ["a", "c", "d", "b"])
        self.assertEqual(len(steps), 3)

    def test_several_sources(self) -> None:
        graph = NetGraph(None, "N")
        graph.connect("a", "x", Step("track", 5.0))
        graph.connect("b", "x", Step("track", 2.0))
        distances, _ = graph.distances(["a", "b"])
        self.assertEqual(distances["x"], 2.0)

    def test_no_path(self) -> None:
        graph = NetGraph(None, "N")
        graph.connect("a", "b", Step("track", 1.0))
        graph.edges.setdefault("c", [])
        self.assertIsNone(graph.path("a", "c"))
        self.assertEqual(graph.path("a", "a"), (["a"], []))

    def test_negative_length_is_refused(self) -> None:
        graph = NetGraph(None, "N")
        with self.assertRaises(ValueError):
            graph.connect("a", "b", Step("track", -0.1))


class TrackCapTest(ScratchTestCase):
    """A track end inside another track's rounded cap, just past that track's own end. Its junction once got a
    negative length, and the path search ran until the machine was out of memory."""

    def graph(self, *cap_end: float) -> NetGraph:
        builder = Builder()
        builder.footprint("P1", 5, 5, [(1, 0, 0, "A")])
        builder.footprint("P2", 15, 5, [(1, 0, 0, "A")])
        builder.footprint("P3", 10, 10, [(1, 0, 0, "A")])
        builder.track("A", (5, 5), (10, 5), width=0.5)
        builder.track("A", (10, 5), (15, 5), width=0.5)
        builder.track("A", cap_end, (10, 10))
        return build(builder.save(self.scratch / "cap.kicad_pcb"), "A")

    def assert_lengths(self, graph: NetGraph) -> None:
        lengths = [step.length for steps in graph.edges.values() for _, step in steps]
        self.assertGreaterEqual(min(lengths), 0.0)  # checked first: a negative one would hang the search
        pads = {pad_name(node): node for node in graph.pads}
        distances, _ = graph.distances([pads["P1.1"]])
        # Each joint may be off by up to half the branch's 0.25 mm width: distances off a centre line are left out.
        self.assertAlmostEqual(distances[pads["P2.1"]], 10.0, delta=0.125)
        self.assertAlmostEqual(distances[pads["P3.1"]], 10.0, delta=0.125)

    def test_end_past_a_track_end(self) -> None:
        self.assert_lengths(self.graph(10.1, 5))

    def test_end_before_a_track_start(self) -> None:
        self.assert_lengths(self.graph(9.9, 5))

    def test_end_beside_the_joint(self) -> None:
        self.assert_lengths(self.graph(10, 5.1))


class BoardGraphTest(ScratchTestCase):
    def setUp(self) -> None:
        super().setUp()
        builder = Builder()
        for reference, x, y, net in (("P1", 5, 5, "A"), ("P2", 15, 5, "A"), ("P3", 10, 10, "A"), ("P4", 30, 5, "A"),
                                     ("Q1", 5, 15, "B"), ("Q2", 25, 15, "B"),
                                     ("S1", 5, 25, "C"), ("S2", 30, 25, "C")):
            builder.footprint(reference, x, y, [(1, 0, 0, net)])
        builder.track("A", (5, 5), (15, 5))
        builder.track("A", (10, 5), (10, 10))  # ends part-way along the first track: a T-junction
        builder.track("B", (5, 15), (10, 15))
        builder.via("B", 10, 15)
        builder.track("B", (10, 15), (20, 15), B_Cu)
        builder.via("B", 20, 15)
        builder.track("B", (20, 15), (25, 15))
        builder.zone("C", F_Cu, [(3, 23), (32, 23), (32, 27), (3, 27)])
        self.board = builder.save(self.scratch / "graph.kicad_pcb", fill=True)

    def pad(self, graph: NetGraph, name: str) -> tuple:
        return next(node for node in graph.pads if pad_name(node) == name)

    def test_straight_track(self) -> None:
        graph = build(self.board, "A")
        self.assertEqual(sorted(pad_name(node) for node in graph.pads), ["P1.1", "P2.1", "P3.1", "P4.1"])
        self.assertAlmostEqual(graph.total_track_length, 15.0)
        distances, _ = graph.distances([self.pad(graph, "P1.1")])
        self.assertAlmostEqual(distances[self.pad(graph, "P2.1")], 10.0)

    def test_t_junction(self) -> None:
        graph = build(self.board, "A")
        distances, _ = graph.distances([self.pad(graph, "P1.1")])
        self.assertAlmostEqual(distances[self.pad(graph, "P3.1")], 10.0)

    def test_path_passes_through_a_t_junction(self) -> None:
        graph = build(self.board, "A")
        nodes, steps = graph.path(self.pad(graph, "P1.1"), self.pad(graph, "P2.1"))
        self.assertEqual([round(step.length, 3) for step in steps if step.kind == "track"], [5.0, 5.0])

    def test_unrouted_pad_is_not_reached(self) -> None:
        graph = build(self.board, "A")
        self.assertIsNone(graph.path(self.pad(graph, "P1.1"), self.pad(graph, "P4.1")))

    def test_vias_change_layer(self) -> None:
        graph = build(self.board, "B")
        nodes, steps = graph.path(self.pad(graph, "Q1.1"), self.pad(graph, "Q2.1"))
        self.assertAlmostEqual(sum(step.length for step in steps), 20.0)
        self.assertEqual(len({id(step.item) for step in steps if step.kind == "via"}), 2)
        self.assertEqual({step.layer for step in steps if step.kind == "track"}, {"F.Cu", "B.Cu"})

    def test_pour_joins_pads_only_with_pours(self) -> None:
        without = build(self.board, "C")
        self.assertIsNone(without.path(self.pad(without, "S1.1"), self.pad(without, "S2.1")))
        graph = build(self.board, "C", with_pours=True)
        nodes, steps = graph.path(self.pad(graph, "S1.1"), self.pad(graph, "S2.1"))
        self.assertEqual([step.kind for step in steps], ["pour", "pour"])
        self.assertEqual(sum(step.length for step in steps), 0.0)
