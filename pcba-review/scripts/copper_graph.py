"""How the copper of one net connects: pads, tracks, vias and pour pieces as a graph, for path lengths and power paths.

Used by board_facts.py (pair lengths) and layout.py (copper paths). Not run on its own.
"""

from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import count

from pcbnew import BOARD, ERROR_INSIDE, VECTOR2I, ToMM

Node = tuple  # ("pad", reference, number, uuid), ("end", x, y, layer), ("via", uuid, layer), ("pour", ...)


@dataclass
class Step:
    """One edge of the graph: a track or arc, a via barrel, or a join with no length (a track end on a pad)."""
    kind: str  # "track", "via", "pad", "pour" or "join"
    length: float  # mm
    item: object = None
    layer: str = ""


@dataclass
class NetGraph:
    board: BOARD
    net: str
    edges: dict[Node, list[tuple[Node, Step]]] = field(default_factory=dict)
    pads: dict[Node, object] = field(default_factory=dict)
    total_track_length: float = 0.0

    def connect(self, first: Node, second: Node, step: Step) -> None:
        # distances() would circle over a negative length for ever, its queue growing until memory runs out.
        if step.length < 0:
            raise ValueError(f"negative length {step.length} mm between {first} and {second} on {self.net}")
        self.edges.setdefault(first, []).append((second, step))
        self.edges.setdefault(second, []).append((first, step))

    def distances(self, sources: list[Node]) -> tuple[dict[Node, float], dict[Node, tuple[Node, Step]]]:
        """Shortest track length from any of the sources to every node, and the step that reached each node."""
        best = {source: 0.0 for source in sources}
        previous: dict[Node, tuple[Node, Step]] = {}
        order = count()
        queue = [(0.0, next(order), source) for source in sources]
        while queue:
            distance, _, node = heappop(queue)
            if distance > best.get(node, float("inf")):
                continue
            for neighbour, step in self.edges.get(node, []):
                candidate = distance + step.length
                if candidate < best.get(neighbour, float("inf")):
                    best[neighbour] = candidate
                    previous[neighbour] = (node, step)
                    heappush(queue, (candidate, next(order), neighbour))
        return best, previous

    def path(self, start: Node, end: Node) -> tuple[list[Node], list[Step]] | None:
        """The shortest path: its nodes from start to end, and the steps between them."""
        best, previous = self.distances([start])
        if end not in best:
            return None
        nodes, steps, node = [end], [], end
        while node != start:
            node, step = previous[node]
            nodes.append(node)
            steps.append(step)
        return nodes[::-1], steps[::-1]


def pad_node(footprint, pad) -> Node:
    return ("pad", footprint.GetReference(), pad.GetNumber(), pad.m_Uuid.AsString())


def pad_name(node: Node) -> str:
    return f"{node[1]}.{node[2]}"


def distance_along(track, position: VECTOR2I) -> float:
    """How far along the track's chord a point on its copper lies: below 0 or above the chord's length in the rounded
    cap past an end of a straight track. How far it lies off the centre line, at most half the width, is left out."""
    start, end = track.GetStart(), track.GetEnd()
    chord, offset = end - start, position - start
    length = chord.EuclideanNorm()
    if not length:
        return 0.0
    if track.GetClass() == "PCB_ARC":
        return min(offset.EuclideanNorm(), length)
    return (offset.x * chord.x + offset.y * chord.y) / length


def build(board: BOARD, net: str, with_pours: bool = False) -> NetGraph:
    """Track ends join when they meet exactly on one layer, or fall inside a via or a pad on that layer. A pad is one
    node on all its layers. With with_pours, every filled pour piece is a node, joined with no length to the track
    ends, vias and pads inside it, so a path through a pour is shorter than the copper it crosses."""
    graph = NetGraph(board, net)
    layer_name = board.GetLayerName
    pads = [(footprint, pad) for footprint in board.GetFootprints() for pad in footprint.Pads()
            if pad.GetNetname() == net]
    for footprint, pad in pads:
        graph.pads[pad_node(footprint, pad)] = pad
        graph.edges.setdefault(pad_node(footprint, pad), [])
    tracks = [item for item in board.GetTracks() if item.GetNetname() == net and item.GetClass() != "PCB_VIA"]
    vias = [item for item in board.GetTracks() if item.GetNetname() == net and item.GetClass() == "PCB_VIA"]
    ends: dict[Node, tuple[VECTOR2I, int]] = {}
    for track in tracks:
        for position in (track.GetStart(), track.GetEnd()):
            ends[("end", position.x, position.y, track.GetLayer())] = (position, track.GetLayer())
        graph.total_track_length += ToMM(track.GetLength())
    # A track end that lands part-way along another track (a T-junction) splits that track there, so a path along it
    # passes through the junction and a branch is measured from where it leaves. Arcs are split in proportion to the
    # straight-line distance from their start. An end in the track's rounded cap lies just past the track's own end:
    # the stops are sorted with both ends among them, so no stretch gets a negative length.
    for track in tracks:
        layer, start, end = track.GetLayer(), track.GetStart(), track.GetEnd()
        chord = (end - start).EuclideanNorm()
        junctions = [(distance_along(track, position), node) for node, (position, end_layer) in ends.items()
                     if end_layer == layer and position not in (start, end) and track.HitTest(position)]
        stops = sorted([(0.0, ("end", start.x, start.y, layer)), *junctions, (chord, ("end", end.x, end.y, layer))])
        scale = ToMM(track.GetLength()) / chord if chord else 0.0
        for (here, first), (there, second) in zip(stops, stops[1:]):
            length = (there - here) * scale if junctions else ToMM(track.GetLength())
            graph.connect(first, second, Step("track", length, track, layer_name(layer)))
    copper = list(board.GetEnabledLayers().CuStack())
    for via in vias:
        on = [layer for layer in copper if via.IsOnLayer(layer)]
        nodes = [("via", via.m_Uuid.AsString(), layer) for layer in on]
        for upper, lower in zip(nodes, nodes[1:]):
            graph.connect(upper, lower, Step("via", 0.0, via))
        for node, layer in zip(nodes, on):
            for end, (position, end_layer) in ends.items():
                if end_layer == layer and via.HitTest(position):
                    graph.connect(node, end, Step("join", 0.0, via))
            for footprint, pad in pads:
                if pad.IsOnLayer(layer) and pad.HitTest(via.GetPosition()):
                    graph.connect(node, pad_node(footprint, pad), Step("pad", 0.0, pad))
    for footprint, pad in pads:
        for end, (position, layer) in ends.items():
            if pad.IsOnLayer(layer) and pad.HitTest(position):
                graph.connect(pad_node(footprint, pad), end, Step("pad", 0.0, pad))
    if with_pours:
        add_pours(graph, pads, vias, ends, copper)
    return graph


def add_pours(graph: NetGraph, pads: list, vias: list, ends: dict, copper: list[int]) -> None:
    board = graph.board
    for zone in board.Zones():
        if zone.GetIsRuleArea() or zone.GetNetname() != graph.net:
            continue
        for layer in copper:
            if not zone.IsOnLayer(layer) or not zone.HasFilledPolysForLayer(layer):
                continue
            pieces = zone.GetFilledPolysList(layer)
            for index in range(pieces.OutlineCount()):
                node = ("pour", zone.m_Uuid.AsString(), layer, index)
                step = Step("pour", 0.0, (zone, pieces, index), board.GetLayerName(layer))
                graph.edges.setdefault(node, [])
                for end, (position, end_layer) in ends.items():
                    if end_layer == layer and pieces.Contains(position, index):
                        graph.connect(node, end, step)
                for via in vias:
                    if via.IsOnLayer(layer) and pieces.Contains(via.GetPosition(), index):
                        graph.connect(node, ("via", via.m_Uuid.AsString(), layer), step)
                for footprint, pad in pads:
                    if not pad.IsOnLayer(layer):
                        continue
                    outline = pad.GetEffectivePolygon(layer, ERROR_INSIDE)
                    corners = range(outline.FullPointCount())
                    if pieces.Contains(pad.GetPosition(), index) or any(
                            pieces.Contains(outline.CVertex(corner), index) for corner in corners):
                        graph.connect(node, pad_node(footprint, pad), step)
