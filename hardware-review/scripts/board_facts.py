"""Facts about a KiCad board for a reviewer to read, written as text files into an output folder:

    run.sh board_facts.py <board.kicad_pcb> <output folder> [--images]

- parts.txt: every footprint (value, part number, side, position, rotation, DNP) with every pad's pin name, pin type
  and net. Pin names and types come from the schematic's netlist (pads often lack them); the nets from the board.
  The netlist to check pinouts against datasheets.
- nets.txt: every net: its pads, routed length per layer, narrowest and widest track, vias, and zones (pours).
- decoupling.txt: for every supply pin of every IC and connector (pin type power_in, or a supply-like pin name), the
  nearest capacitor pad on the same net and its distance.
- pairs.txt: nets that look like differential pairs (_P/_N, +/-, DP/DM): for each two parts both lines reach, each
  line's routed length, layers and vias between them, with stubs to other parts (ESD, test points) separately.
- With --images: PNGs of each copper layer and the silkscreens (needs pdftoppm), and 3D renders of both sides.

Positions are in mm in the board's own coordinates (y down), so they can be compared with KiCad's status bar.
"""

from argparse import ArgumentParser
from collections import defaultdict
from os import environ
from pathlib import Path
from re import compile as regex, findall, split
from shutil import which
from subprocess import run
from tempfile import TemporaryDirectory

from pcbnew import BOARD, FOOTPRINT, LoadBoard, ToMM

from copper_graph import build

KICAD_CLI = environ.get("KICAD_CLI", "kicad-cli")
PART_NUMBER_FIELDS = ("LCSC", "LCSC Part #", "LCSC Part", "JLCPCB Part #", "MPN", "Manufacturer Part Number")
PAIR_PATTERNS = [regex(pattern) for pattern in (r"^(.*?)(_P|_N)$", r"^(.*?)(\+|-)$", r"^(.*?)(DP|DM)$",
                                                 r"^(.*?)(D\+|D-)$", r"^(.*?)(P|N)$")]
GROUND = regex(r"(?i)^/?(A|D|P)?GND|VSS|0V")
# Supply pins by name, for symbols that draw them as passive (connectors, cards, some imported symbols).
SUPPLY_NAME = regex(r"(?i)^(A|D|P)?V(DD|CC|IN|BUS|IO|S\b|\+|DDA|DDIO)")


Pins = dict[tuple[str, str], tuple[str, str]]


def schematic_pins(board_path: Path) -> Pins:
    """(reference, pin number) -> (pin name, pin type) from the schematic's netlist; empty without a schematic."""
    schematic = board_path.with_suffix(".kicad_sch")
    if not schematic.exists():
        print("no schematic beside the board: pin names and types from the pads only")
        return {}
    with TemporaryDirectory() as scratch:
        netlist = Path(scratch) / "netlist.net"
        run([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(netlist), str(schematic)],
            capture_output=True)
        text = netlist.read_text() if netlist.exists() else ""
    pins: Pins = {}
    # One field per line (as KiCad 10 writes it) or one node per line: split at each node either way.
    for node in split(r"\(node\b", text)[1:]:
        fields = dict(findall(r'\((ref|pin|pinfunction|pintype) "([^"]*)"\)', node))
        if "ref" in fields and "pin" in fields:
            pins[(fields["ref"], fields["pin"])] = (fields.get("pinfunction", ""), fields.get("pintype", ""))
    return pins


def pin(pins: Pins, footprint: FOOTPRINT, pad) -> tuple[str, str]:
    name, kind = pins.get((footprint.GetReference(), pad.GetNumber()), ("", ""))
    return name or pad.GetPinFunction(), kind or pad.GetPinType()


def point(item) -> str:
    position = item.GetPosition()
    return f"({ToMM(position.x):.2f}, {ToMM(position.y):.2f})"


def part_number(footprint: FOOTPRINT) -> str:
    fields = footprint.GetFieldsText()
    return next((f"{name}={fields[name]}" for name in PART_NUMBER_FIELDS if fields.get(name)), "no part number")


def write_parts(board: BOARD, pins: Pins, output: Path) -> None:
    lines = []
    for footprint in sorted(board.GetFootprints(), key=lambda item: item.GetReference()):
        flags = [flag for flag, on in (("DNP", footprint.IsDNP()), ("not in BOM", footprint.IsExcludedFromBOM()),
                                       ("not in placement", footprint.IsExcludedFromPosFiles())) if on]
        lines.append(f"{footprint.GetReference()}  {footprint.GetValue()}  {footprint.GetFPIDAsString()}  "
                     f"{part_number(footprint)}  {'bottom' if footprint.IsFlipped() else 'top'} {point(footprint)} "
                     f"rot {footprint.GetOrientationDegrees():g}  {' '.join(flags)}")
        for pad in sorted(footprint.Pads(), key=lambda item: (len(item.GetNumber()), item.GetNumber())):
            name, kind = pin(pins, footprint, pad)
            lines.append(f"    {pad.GetNumber() or '(unnumbered)':>6}  {name or '-':<16} {kind or '-':<14} "
                         f"{pad.GetNetname() or '(no net)'}")
    (output / "parts.txt").write_text("\n".join(lines) + "\n")


def write_nets(board: BOARD, output: Path) -> None:
    pads, tracks, vias, zones = defaultdict(list), defaultdict(list), defaultdict(int), defaultdict(list)
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            pads[pad.GetNetname()].append(f"{footprint.GetReference()}.{pad.GetNumber()}")
    for item in board.GetTracks():
        if item.GetClass() == "PCB_VIA":
            vias[item.GetNetname()] += 1
        else:
            tracks[item.GetNetname()].append(item)
    for zone in board.Zones():
        if not zone.GetIsRuleArea():
            layers = ",".join(board.GetLayerName(layer) for layer in zone.GetLayerSet().Seq())
            zones[zone.GetNetname()].append(f"{layers} priority {zone.GetAssignedPriority()}")
    lines = []
    for net in sorted(set(pads) | set(tracks), key=lambda name: (name.startswith("unconnected"), name)):
        if not net:
            continue
        lengths = defaultdict(float)
        for track in tracks[net]:
            lengths[board.GetLayerName(track.GetLayer())] += ToMM(track.GetLength())
        widths = [ToMM(track.GetWidth()) for track in tracks[net]]
        routed = ", ".join(f"{layer} {length:.1f}" for layer, length in sorted(lengths.items()))
        lines.append(f"{net}: {len(pads[net])} pads, routed mm {routed or 'none'}, track width "
                     f"{f'{min(widths):.2f}-{max(widths):.2f}' if widths else '-'}, {vias[net]} vias"
                     f"{', zones ' + '; '.join(zones[net]) if zones[net] else ''}")
        lines.append(f"    {' '.join(sorted(pads[net]))}")
    (output / "nets.txt").write_text("\n".join(lines) + "\n")


def write_decoupling(board: BOARD, pins: Pins, output: Path) -> None:
    capacitor_pads = defaultdict(list)
    for footprint in board.GetFootprints():
        if footprint.GetReference().startswith("C"):
            for pad in footprint.Pads():
                capacitor_pads[pad.GetNetname()].append((footprint, pad))
    lines = ["Supply pins (type power_in or a supply-like name); nearest capacitor pad on the same net, "
             "centre to centre. A pin with none near needs a look; a capacitor shared by several pins is listed for "
             "each."]
    for footprint in sorted(board.GetFootprints(), key=lambda item: item.GetReference()):
        if footprint.GetReference()[:1] in ("C", "R", "L", "F", "H", "T"):
            continue
        for pad in footprint.Pads():
            net = pad.GetNetname()
            name, kind = pin(pins, footprint, pad)
            if not (kind == "power_in" or SUPPLY_NAME.match(name)) or not net or GROUND.search(net):
                continue
            candidates = [((capacitor_pad.GetPosition() - pad.GetPosition()).EuclideanNorm(), capacitor, capacitor_pad)
                          for capacitor, capacitor_pad in capacitor_pads[net]]
            if not candidates:
                lines.append(f"{footprint.GetReference()}.{pad.GetNumber()} {name} ({net}): no capacitor on this net")
                continue
            distance, capacitor, _ = min(candidates, key=lambda item: item[0])
            lines.append(f"{footprint.GetReference()}.{pad.GetNumber()} {name} ({net}): "
                         f"{capacitor.GetReference()} {capacitor.GetValue()} at {ToMM(distance):.1f} mm"
                         f"{' (other side)' if capacitor.IsFlipped() != footprint.IsFlipped() else ''}")
    (output / "decoupling.txt").write_text("\n".join(lines) + "\n")


def write_pairs(board: BOARD, output: Path) -> None:
    nets = {str(name) for name in board.GetNetsByName().keys() if str(name)}
    paired: dict[str, tuple[str, str]] = {}
    for name in sorted(nets):
        for pattern in PAIR_PATTERNS:
            match = pattern.match(name)
            if not match:
                continue
            stem, suffix = match.groups()
            other = {"_P": "_N", "+": "-", "DP": "DM", "D+": "D-", "P": "N"}.get(suffix)
            if other and f"{stem}{other}" in nets and stem not in paired:
                paired[stem] = (name, f"{stem}{other}")
            break
    lines = ["For each pair: the routed length between each two parts that both lines reach (pads of one part taken",
             "together, so a connector's A and B pads count once), longest first. The row from the driver to the",
             "connector is the one to match; ESD parts, test points and the like hang off it as stubs, listed per row",
             "as the routed distance from that part's nearest pad to the path. Via barrels are not counted."]
    for stem, members in sorted(paired.items()):
        rows = [part_paths(board, net) for net in members]
        common = sorted(set(rows[0]) & set(rows[1]), key=lambda parts: -max(rows[0][parts][0], rows[1][parts][0]))
        lines.append(f"{stem}: {members[0]} / {members[1]}")
        if not common:
            lines.append("  no two parts joined by tracks on both lines")
        for parts in common:
            first, second = rows[0][parts], rows[1][parts]
            lines.append(f"  {parts[0]} to {parts[1]}: difference {abs(first[0] - second[0]):.1f} mm")
            lines += [f"    {net}: {text}" for net, (_, text) in zip(members, (first, second))]
    (output / "pairs.txt").write_text("\n".join(lines) + "\n")


def part_paths(board: BOARD, net: str) -> dict[tuple[str, str], tuple[float, str]]:
    """(part, part) -> (routed length, description) for the shortest path between each two parts' pads on the net."""
    graph = build(board, net)
    by_part = defaultdict(list)
    for node in graph.pads:
        by_part[node[1]].append(node)
    found = {}
    references = sorted(by_part)
    for index, first in enumerate(references):
        distances, _ = graph.distances(by_part[first])
        for second in references[index + 1:]:
            reached = [(distances[node], node) for node in by_part[second] if node in distances]
            if not reached:
                continue
            length, end = min(reached)
            from_end, _ = graph.distances([end])
            start = min((node for node in by_part[first] if node in from_end), key=from_end.get)
            nodes, steps = graph.path(start, end)
            by_layer = defaultdict(float)
            for step in steps:
                if step.kind == "track":
                    by_layer[step.layer] += step.length
            vias = len({id(step.item) for step in steps if step.kind == "via"})
            layers = ", ".join(f"{layer} {length_on:.1f}" for layer, length_on in sorted(by_layer.items()))
            off_path, _ = graph.distances(nodes)
            stubs = []
            for reference in references:
                if reference not in (first, second):
                    stub = min((off_path[node] for node in by_part[reference] if node in off_path), default=None)
                    stubs.append(f"{reference} {f'{stub:.1f} mm' if stub is not None else 'not joined by tracks'}")
            found[(first, second)] = (length, f"{length:.1f} mm ({layers or 'no track'}), {vias} via(s)"
                                              f"{'; stubs: ' + ', '.join(stubs) if stubs else ''}")
    return found


def write_images(board: BOARD, board_path: Path, output: Path) -> None:
    if not which("pdftoppm"):
        print("pdftoppm not found: no layer images")
    copper = [board.GetLayerName(layer) for layer in board.GetEnabledLayers().CuStack()]
    with TemporaryDirectory() as scratch:
        for layer in [*copper, "F.Silkscreen", "B.Silkscreen"]:
            pdf = Path(scratch) / f"{layer}.pdf"
            run([KICAD_CLI, "pcb", "export", "pdf", "--mode-single", "--layers", f"{layer},Edge.Cuts",
                 "-o", str(pdf), str(board_path)], capture_output=True)
            if pdf.exists() and which("pdftoppm"):
                run(["pdftoppm", "-png", "-r", "200", "-singlefile", "-cropbox", str(pdf),
                     str(output / layer.replace(".", "_"))], capture_output=True)
    for side in ("top", "bottom"):
        run([KICAD_CLI, "pcb", "render", "--side", side, "--width", "1600", "--height", "1200", "--quality", "basic",
             "-o", str(output / f"render_{side}.png"), str(board_path)], capture_output=True)


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--images", action="store_true")
    arguments = parser.parse_args()
    arguments.output.mkdir(parents=True, exist_ok=True)
    board = LoadBoard(str(arguments.board.resolve()))
    pins = schematic_pins(arguments.board.resolve())
    write_parts(board, pins, arguments.output)
    write_nets(board, arguments.output)
    write_decoupling(board, pins, arguments.output)
    write_pairs(board, arguments.output)
    if arguments.images:
        write_images(board, arguments.board.resolve(), arguments.output)
    print(f"written to {arguments.output}: " + ", ".join(sorted(path.name for path in arguments.output.iterdir())))


if __name__ == "__main__":
    main()
