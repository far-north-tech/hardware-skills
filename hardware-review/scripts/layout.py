"""Layout measurements for the review and audit levels, the ones the facts files don't cover.

    run.sh layout.py tracks <board> NET [NET ...]
        Every track, arc and via on the nets: layer, ends, width, length; vias with hole, diameter and layers.
    run.sh layout.py path <board> NET FROM TO
        The copper path between two pads (U4.1, or J1 for any of its pads) through tracks, vias and pours: each
        step, the narrowest track, and how many vias carry each layer change. For current paths.
    run.sh layout.py planes <board> NET [NET ...] [--step 0.2]
        What lies under each track of the nets on the neighbouring copper layers: stretches with no pour beneath
        (a gap or a slot in the plane) and where the pour beneath changes net. For fast signals and pairs.
    run.sh layout.py region <board> LAYERS X1 Y1 X2 Y2 <out.png> [--dpi 600]
        A picture of one area: LAYERS like F.Cu or In1.Cu,Edge.Cuts; corners in board mm. Needs pdftoppm.

Positions are in mm in the board's own coordinates (y down), as in KiCad's status bar and the facts files. Zones are
refilled in memory first (the board file is not changed), so pours match what would be plotted.
"""

from argparse import ArgumentParser, Namespace
from os import environ
from pathlib import Path
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory

from pcbnew import BOARD, VECTOR2I, ZONE_FILLER, LoadBoard, ToMM

from copper_graph import NetGraph, build, pad_name

KICAD_CLI = environ.get("KICAD_CLI", "kicad-cli")
# No pour this close to a track's end is the clearance round its via or pad, not a gap in the plane, mm.
END_CLEARANCE = 0.8


def point(position: VECTOR2I) -> str:
    return f"({ToMM(position.x):.2f}, {ToMM(position.y):.2f})"


def load(board_path: Path) -> BOARD:
    board = LoadBoard(str(board_path.resolve()))
    ZONE_FILLER(board).Fill(board.Zones())
    return board


def tracks(board: BOARD, nets: list[str]) -> None:
    for net in nets:
        items = [item for item in board.GetTracks() if item.GetNetname() == net]
        if not items:
            print(f"{net}: no tracks or vias (check the name against nets.txt)")
            continue
        print(f"{net}:")
        for item in sorted(items, key=lambda item: (item.GetClass(), item.GetLayer())):
            if item.GetClass() == "PCB_VIA":
                layers = [board.GetLayerName(layer) for layer in board.GetEnabledLayers().CuStack()
                          if item.IsOnLayer(layer)]
                print(f"  via {point(item.GetPosition())} hole {ToMM(item.GetDrillValue()):.2f} diameter "
                      f"{ToMM(item.GetWidth(item.TopLayer())):.2f} {layers[0]}-{layers[-1]}")
            else:
                kind = "arc" if item.GetClass() == "PCB_ARC" else "track"
                print(f"  {kind} {board.GetLayerName(item.GetLayer())} {point(item.GetStart())} to "
                      f"{point(item.GetEnd())} width {ToMM(item.GetWidth()):.3f} length {ToMM(item.GetLength()):.2f}")


def find_pads(graph: NetGraph, name: str) -> list[tuple]:
    reference, _, number = name.partition(".")
    return [node for node in graph.pads if node[1] == reference and (not number or node[2] == number)]


def path(board: BOARD, net: str, start_name: str, end_name: str) -> None:
    graph = build(board, net, with_pours=True)
    starts, ends = find_pads(graph, start_name), find_pads(graph, end_name)
    if not starts or not ends:
        print(f"no pad {start_name if not starts else end_name} on {net}; pads on it: "
              f"{' '.join(sorted(pad_name(node) for node in graph.pads))}")
        return
    distances, _ = graph.distances(starts)
    reached = [node for node in ends if node in distances]
    if not reached:
        print(f"{start_name} and {end_name} are not joined by tracks, vias or pours on {net}")
        return
    end = min(reached, key=distances.get)
    from_end, _ = graph.distances([end])
    start = min((node for node in starts if node in from_end), key=from_end.get)
    nodes, steps = graph.path(start, end)
    print(f"{net}: {pad_name(start)} to {pad_name(end)}, {distances[end]:.1f} mm of track "
          "(pours count as no length)")
    narrowest, fewest_vias = None, None
    index = 0
    while index < len(steps):
        step = steps[index]
        if step.kind == "track":
            # The stretch travelled, which is part of the track when a branch joins it part-way.
            track = step.item
            here, there = (VECTOR2I(node[1], node[2]) for node in nodes[index:index + 2])
            print(f"  track {step.layer} {point(here)} to {point(there)} width "
                  f"{ToMM(track.GetWidth()):.3f} length {step.length:.2f}")
            if narrowest is None or track.GetWidth() < narrowest.GetWidth():
                narrowest = track
        elif step.kind == "pour":
            if index > 0 and steps[index - 1].item is step.item:
                index += 1
                continue
            zone, pieces, piece = step.item
            box = pieces.Outline(piece).BBox()
            print(f"  pour {step.layer} ({zone.GetZoneName() or zone.GetNetname()}), piece spanning "
                  f"{point(box.GetOrigin())} to {point(box.GetEnd())}: its narrowest neck is not measured, look at it "
                  "with region")
        elif step.kind == "via":
            # A run of via steps is one layer change; count the vias that join the same two nodes in parallel.
            last = index
            while last + 1 < len(steps) and steps[last + 1].kind == "via" and steps[last + 1].item is step.item:
                last += 1
            before, after = index, last + 1
            while before > 0 and nodes[before][0] == "via":
                before -= 1
            while after < len(nodes) - 1 and nodes[after][0] == "via":
                after += 1
            before, after = nodes[before], nodes[after]
            parallel = parallel_vias(graph, before, after)
            via = step.item
            print(f"  via {point(via.GetPosition())} hole {ToMM(via.GetDrillValue()):.2f}: {parallel} via(s) in "
                  f"parallel between {describe(board, before)} and {describe(board, after)}")
            fewest_vias = parallel if fewest_vias is None else min(fewest_vias, parallel)
            index = last
        index += 1
    if narrowest is not None:
        print(f"narrowest track: {ToMM(narrowest.GetWidth()):.3f} mm on {board.GetLayerName(narrowest.GetLayer())} at "
              f"{point(narrowest.GetStart())}")
    if fewest_vias is not None:
        print(f"fewest vias at one layer change: {fewest_vias}")


def parallel_vias(graph: NetGraph, before: tuple, after: tuple) -> int:
    """Vias with one layer joined to the node before the layer change and another to the node after it."""
    def via_layers(node: tuple) -> set[str]:
        if node[0] == "via":
            return {node[1]}
        return {neighbour[1] for neighbour, step in graph.edges.get(node, []) if neighbour[0] == "via"}
    return max(1, len(via_layers(before) & via_layers(after)))


def describe(board: BOARD, node: tuple) -> str:
    kind = node[0]
    if kind == "pad":
        return pad_name(node)
    if kind == "pour":
        return f"a pour on {board.GetLayerName(node[2])}"
    if kind == "end":
        return f"a track on {board.GetLayerName(node[3])}"
    return f"a via on {board.GetLayerName(node[2])}"


def planes(board: BOARD, nets: list[str], step_mm: float) -> None:
    copper = list(board.GetEnabledLayers().CuStack())
    zones = [zone for zone in board.Zones() if not zone.GetIsRuleArea()]
    if not any(zone.IsFilled() for zone in zones):
        print("no filled pours on the board: nothing to report")
        return
    for net in nets:
        items = [item for item in board.GetTracks() if item.GetNetname() == net and item.GetClass() != "PCB_VIA"]
        if not items:
            print(f"{net}: no tracks (check the name against nets.txt)")
            continue
        print(f"{net}: {len(items)} track(s)")
        for track in items:
            position = copper.index(track.GetLayer())
            for neighbour in copper[max(position - 1, 0):position] + copper[position + 1:position + 2]:
                for line in under_track(board, track, neighbour, zones, step_mm):
                    print(f"  {line}")


def under_track(board: BOARD, track, layer: int, zones: list, step_mm: float) -> list[str]:
    """Walk the track and name what pour lies under its centre line on the given layer, stretch by stretch."""
    start, end = track.GetStart(), track.GetEnd()
    length = ToMM(track.GetLength())
    samples = max(2, int(length / step_mm) + 1)
    stretches: list[list] = []
    for index in range(samples):
        fraction = index / (samples - 1)
        here = VECTOR2I(int(start.x + (end.x - start.x) * fraction), int(start.y + (end.y - start.y) * fraction))
        under = next((zone.GetNetname() or "no net" for zone in zones
                      if zone.IsOnLayer(layer) and zone.HitTestFilledArea(layer, here)), None)
        if stretches and stretches[-1][0] == under:
            stretches[-1][2] = here
        else:
            stretches.append([under, here, here])
    # A short stretch with no pour at either end of the track is the clearance round its via or pad, not a gap.
    while stretches and stretches[0][0] is None and \
            ToMM(int((stretches[0][2] - start).EuclideanNorm())) < END_CLEARANCE and len(stretches) > 1:
        stretches.pop(0)
    while stretches and stretches[-1][0] is None and \
            ToMM(int((end - stretches[-1][1]).EuclideanNorm())) < END_CLEARANCE and len(stretches) > 1:
        stretches.pop()
    if len(stretches) == 1 and (stretches[0][0] is not None or length < 2 * END_CLEARANCE):
        return []
    where = f"{board.GetLayerName(track.GetLayer())} track {point(start)} to {point(end)}, under it on " \
            f"{board.GetLayerName(layer)}:"
    parts = [f"{'NO POUR' if under is None else under} {point(first)}-{point(last)} "
             f"({ToMM(int((last - first).EuclideanNorm())):.2f} mm)" for under, first, last in stretches]
    return [f"{where} {'; '.join(parts)}"]


def region(board_path: Path, layers: str, corners: list[float], output: Path, dpi: int) -> None:
    if not which("pdftoppm"):
        print("pdftoppm not found (poppler-utils): cannot render")
        return
    x1, y1, x2, y2 = min(corners[0], corners[2]), min(corners[1], corners[3]), max(corners[0], corners[2]), \
        max(corners[1], corners[3])
    with TemporaryDirectory() as scratch:
        pdf = Path(scratch) / "region.pdf"
        # Plotted at scale 1, the page's millimetres are the board's: crop straight from board coordinates.
        run([KICAD_CLI, "pcb", "export", "pdf", "--mode-single", "--check-zones", "--layers", layers, "-o", str(pdf),
             str(board_path)], capture_output=True)
        if not pdf.exists():
            print("kicad-cli could not plot the board")
            return
        scale = dpi / 25.4
        run(["pdftoppm", "-png", "-r", str(dpi), "-singlefile", "-x", str(round(x1 * scale)), "-y",
             str(round(y1 * scale)), "-W", str(round((x2 - x1) * scale)), "-H", str(round((y2 - y1) * scale)), str(pdf),
             str(output.with_suffix(""))], capture_output=True)
    print(f"{output}: {layers}, ({x1}, {y1}) at the top left, {scale:.1f} pixels per mm")


def parse_arguments() -> Namespace:
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("tracks", "planes"):
        command = commands.add_parser(name)
        command.add_argument("board", type=Path)
        command.add_argument("nets", nargs="+")
        command.add_argument("--step", type=float, default=0.2)
    command = commands.add_parser("path")
    command.add_argument("board", type=Path)
    command.add_argument("net")
    command.add_argument("start")
    command.add_argument("end")
    command = commands.add_parser("region")
    command.add_argument("board", type=Path)
    command.add_argument("layers")
    command.add_argument("corners", type=float, nargs=4)
    command.add_argument("output", type=Path)
    command.add_argument("--dpi", type=int, default=600)
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    if arguments.command == "region":
        region(arguments.board.resolve(), arguments.layers, arguments.corners, arguments.output.resolve(),
               arguments.dpi)
        return
    board = load(arguments.board)
    if arguments.command == "tracks":
        tracks(board, arguments.nets)
    elif arguments.command == "path":
        path(board, arguments.net, arguments.start, arguments.end)
    else:
        planes(board, arguments.nets, arguments.step)


if __name__ == "__main__":
    main()
