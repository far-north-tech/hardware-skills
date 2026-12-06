"""Mechanical checks of a KiCad board and its JLCPCB order files.

    run.sh preflight.py <board.kicad_pcb> [--bom FILE] [--cpl FILE] [--gerbers ZIP] [--parts-db FILE]

Every check prints a line, so one that could not run shows as SKIP instead of vanishing. Works on a temporary copy:
kicad-cli rewrites project files, and a review must not change the project. Exit code 1 if anything is FAIL.
"""

from argparse import ArgumentParser, Namespace
from collections import Counter
from csv import DictReader
from json import loads
from os import environ
from pathlib import Path
from re import findall, search, sub
from shutil import copytree, ignore_patterns
from sqlite3 import connect
from subprocess import run
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from pcbnew import (BOARD, CAPPING_MODE_CAPPED, ERROR_INSIDE, FILLING_MODE_FILLED, PAD, B_Cu, B_Paste, F_Cu, F_Paste,
                    LoadBoard, PAD_ATTRIB_NPTH, ToMM)

KICAD_CLI = environ.get("KICAD_CLI", "kicad-cli")
LCSC_FIELDS = ("LCSC", "LCSC Part #", "LCSC Part", "LCSC Part Number", "JLCPCB Part #", "JLCPCB Part", "JLC")
DEFAULT_PARTS_DATABASE = Path.home() / ".local/share/kicad-mcp/jlcpcb_parts.db"
# A via drill this close to a soldered pad's copper still opens into the joint (mask misregistration), mm.
DRILL_MARGIN = 0.1
# Holes this close to a soldered pad are listed as near misses (clear, with a thin mask web), mm.
NEAR_MISS = 0.2
# Pads at least this big on both sides are thermal pads, where vias are normal, mm.
THERMAL_PAD_SIZE = 1.5
# A placement further than this from the part's own origin is stale, not just a different origin convention, mm.
PLACEMENT_TOLERANCE = 2.5
# JLCPCB's limits (references/jlcpcb.md), against the project's own DRC minimums: .kicad_pro rule -> (limit, meaning).
FAB_RULES = {
    "min_clearance": (0.09, "copper clearance"),
    "min_track_width": (0.09, "track width"),
    "min_copper_edge_clearance": (0.2, "copper to routed edge"),
    "min_hole_to_hole": (0.2, "hole to hole"),
}
results: Counter[str] = Counter()


def report(status: str, check: str, message: str, details: list[str] | None = None) -> None:
    results[status] += 1
    print(f"[{status}] {check}: {message}")
    for detail in (details or [])[:40]:
        print(f"         - {detail}")
    if details and len(details) > 40:
        print(f"         - ... {len(details) - 40} more")


def kicad_json(output: Path, *arguments: str) -> dict | None:
    process = run([KICAD_CLI, *arguments[:-1], "--format", "json", "--severity-all", "-o", str(output), arguments[-1]],
                  capture_output=True, text=True)
    if not output.exists():
        report("SKIP", " ".join(arguments[:2]), f"kicad-cli failed: {(process.stderr or process.stdout).strip()[:300]}")
        return None
    return loads(output.read_text())


def describe(violation: dict) -> str:
    items = " | ".join(item["description"] for item in violation.get("items", [])[:3])
    return f"{violation.get('severity', '')} {violation['type']}: {violation.get('description', '')} [{items}]"


def report_violations(check: str, violations: list[dict]) -> None:
    excluded = [violation for violation in violations if violation.get("excluded")]
    active = [violation for violation in violations if not violation.get("excluded")]
    errors = any(violation.get("severity") == "error" for violation in active)
    status = "FAIL" if errors else "WARN" if active else "OK"
    report(status, check, f"{len(active)} finding(s)", [describe(violation) for violation in active])
    if excluded:
        report("INFO", check, f"{len(excluded)} excluded in the project: confirm each reason still holds",
               [describe(violation) for violation in excluded])


def check_rules(board_path: Path, scratch: Path) -> None:
    schematic = board_path.with_suffix(".kicad_sch")
    if schematic.exists():
        erc = kicad_json(scratch / "erc.json", "sch", "erc", str(schematic))
        if erc:
            report_violations("ERC", [violation for sheet in erc["sheets"] for violation in sheet["violations"]])
    else:
        report("SKIP", "ERC", "no schematic with the board's name, so no schematic parity either")
    drc = kicad_json(scratch / "drc.json", "pcb", "drc", "--refill-zones", "--schematic-parity", str(board_path))
    if drc:
        report_violations("DRC", drc["violations"])
        report_violations("Unconnected items", drc["unconnected_items"])
        report_violations("Board matches schematic", drc.get("schematic_parity", []))
    check_custom_rules(board_path, scratch)


def check_custom_rules(board_path: Path, scratch: Path) -> None:
    """One rule that does not parse makes KiCad drop the whole file without a message. Add a rule every track breaks:
    if it does not fire, none of the file's rules are being applied."""
    rules = board_path.with_suffix(".kicad_dru")
    if not rules.exists():
        return
    original = rules.read_text()
    rules.write_text(original + '\n(rule "review_canary" (condition "A.Type == \'Track\'")'
                                ' (constraint track_width (min 90mm)))\n')
    canary = kicad_json(scratch / "canary.json", "pcb", "drc", str(board_path))
    rules.write_text(original)
    if canary is None:
        return
    fired = any("review_canary" in violation.get("description", "") for violation in canary["violations"])
    report("OK" if fired else "FAIL", "Custom rules", "loaded" if fired else
           f"{rules.name} is not applied (a rule in it probably does not parse), so DRC ran without any of its rules")


def check_project_settings(board_path: Path) -> None:
    project_path = board_path.with_suffix(".kicad_pro")
    if not project_path.exists():
        report("SKIP", "Project settings", "no .kicad_pro")
        return
    project = loads(project_path.read_text())
    settings = project.get("board", {}).get("design_settings", {})
    ignored = [f"DRC {name}" for name, level in settings.get("rule_severities", {}).items() if level == "ignore"]
    ignored += [f"ERC {name}" for name, level in project.get("erc", {}).get("rule_severities", {}).items()
                if level == "ignore"]
    report("INFO", "Checks switched off", f"{len(ignored)}: confirm none matters here", ignored)
    rules = settings.get("rules", {})
    loose = [f"{meaning}: project allows {rules[name]} mm, JLCPCB's limit is {limit} mm"
             for name, (limit, meaning) in FAB_RULES.items() if name in rules and rules[name] < limit]
    report("WARN" if loose else "OK", "DRC minimums against JLCPCB",
           "DRC would pass things JLCPCB cannot make (net classes may be stricter)" if loose else
           "at least as strict", loose)


def check_geometry(board: BOARD) -> None:
    tracks = [item for item in board.GetTracks() if item.GetClass() in ("PCB_TRACK", "PCB_ARC")]
    vias = [item for item in board.GetTracks() if item.GetClass() == "PCB_VIA"]
    holes = Counter((round(ToMM(via.GetDrillValue()), 3), round(ToMM(via.GetWidth(F_Cu)), 3)) for via in vias)
    box = board.GetBoardEdgesBoundingBox()
    report("INFO", "Board", f"{board.GetCopperLayerCount()} layers, {ToMM(box.GetWidth()):.1f} x "
           f"{ToMM(box.GetHeight()):.1f} mm, {len(vias)} vias, narrowest track "
           f"{min((ToMM(track.GetWidth()) for track in tracks), default=0):.3f} mm")
    pad_holes = Counter()
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            if pad.GetDrillSize().x and pad.GetAttribute() != PAD_ATTRIB_NPTH:
                size = (round(ToMM(min(pad.GetDrillSize().x, pad.GetDrillSize().y)), 3),
                        round(ToMM(min(pad.GetSize(F_Cu).x, pad.GetSize(F_Cu).y)), 3))
                pad_holes[size] += 1
    paid = [f"{drill} mm hole in {diameter} mm: {count}" for (drill, diameter), count in (holes + pad_holes).items()
            if drill < 0.2 or (drill < 0.3 and diameter < 0.45)]
    report("WARN" if paid else "OK", "Via sizes", "some need a paid JLCPCB option" if paid else "standard", paid)
    check_vias_in_pads(board, vias)


def check_vias_in_pads(board: BOARD, vias: list) -> None:
    """Open vias in soldered pads draw the solder away from the joint. KiCad's DRC has no rule for it. One line per
    via, with every pad it touches; vias set as filled and capped (KiCad 10's via properties) are reported apart."""
    pads: list[tuple[str, PAD, int]] = []
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            if pad.GetDrillSize().x == 0 and pad.GetNumber():
                pads += [(footprint.GetReference(), pad, copper) for copper, paste in ((F_Cu, F_Paste), (B_Cu, B_Paste))
                         if pad.IsOnLayer(copper) and pad.IsOnLayer(paste)]
    in_pads, near, protected, thermal = [], [], [], 0
    for via in vias:
        radius = ToMM(via.GetDrillValue()) / 2
        touched, close = [], []
        for reference, pad, layer in pads:
            if not via.IsOnLayer(layer) or not pad.HitTest(via.GetPosition(), int((radius + NEAR_MISS) * 1e6)):
                continue
            if ToMM(min(pad.GetSize(layer).x, pad.GetSize(layer).y)) >= THERMAL_PAD_SIZE:
                thermal += 1
                continue
            outline = pad.GetEffectivePolygon(layer, ERROR_INSIDE)
            name = f"{reference} pad {pad.GetNumber()}"
            if outline.Contains(via.GetPosition()):
                touched.append(f"{name} (centre in the pad)")
                continue
            gap = ToMM(int(outline.SquaredDistance(via.GetPosition()) ** 0.5)) - radius
            if gap < 0:
                touched.append(f"{name} (hole cuts {-gap:.3f} mm into the pad)")
            elif gap < DRILL_MARGIN:
                touched.append(f"{name} (hole edge {gap:.3f} mm from the pad, under the mask web)")
            else:
                close.append(f"{name} (hole edge {gap:.3f} mm from the pad)")
        where = (f"via at ({ToMM(via.GetPosition().x):.2f}, {ToMM(via.GetPosition().y):.2f}) {via.GetNetname()}, "
                 f"{2 * radius:.2f} mm hole: ")
        sealed = via.GetFillingMode() == FILLING_MODE_FILLED and via.GetCappingMode() == CAPPING_MODE_CAPPED
        if touched:
            (protected if sealed else in_pads).append(where + ", ".join(touched))
        elif close:
            near.append(where + ", ".join(close))
    report("FAIL" if in_pads else "OK", "Vias in soldered pads",
           f"{len(in_pads)} via(s) open into a soldered pad ({thermal} in thermal pads, not counted); a fault on "
           "JLCPCB's standard process (vias tented, not filled) unless a design note accepts it" if in_pads else
           f"none outside thermal pads ({thermal} in thermal pads, not counted)", in_pads)
    if protected:
        report("INFO", "Filled and capped vias in pads", f"{len(protected)}: fine only if the order includes JLCPCB's "
               "via-in-pad option (filled and capped); confirm on the order page", protected)
    if near:
        report("INFO", "Vias near soldered pads", f"{len(near)} with the hole edge {DRILL_MARGIN}-{NEAR_MISS} mm "
               "from a pad: clear, but the mask web between is thin", near)
    tenting = {"front": board.GetDesignSettings().m_TentViasFront, "back": board.GetDesignSettings().m_TentViasBack}
    report("INFO", "Via settings", f"board default tenting front {tenting['front']}, back {tenting['back']}; "
           f"{sum(1 for via in vias if via.GetFillingMode() == FILLING_MODE_FILLED)} via(s) set as filled, "
           f"{sum(1 for via in vias if via.GetCappingMode() == CAPPING_MODE_CAPPED)} as capped. The order page decides "
           "what is made: check it against these")


def only_file(given: str | None, directory: Path, patterns: list[str], check: str) -> Path | None:
    if given:
        return Path(given)
    found = sorted({path for pattern in patterns for path in directory.rglob(pattern)})
    if len(found) != 1:
        names = [str(path.relative_to(directory)) for path in found]
        report("SKIP", check, "several candidates, name one" if found else "no file found", names)
        return None
    return found[0]


def column(row: dict[str, str], *names: str) -> str:
    for key, value in row.items():
        if key and key.strip().lower() in names:
            return (value or "").strip()
    return ""


def check_assembly_files(board: BOARD, bom_path: Path | None, cpl_path: Path | None, database: Path) -> None:
    footprints = {footprint.GetReference(): footprint for footprint in board.GetFootprints()}
    fitted = {reference for reference, footprint in footprints.items()
              if not (footprint.IsDNP() or footprint.IsExcludedFromBOM() or footprint.IsExcludedFromPosFiles())}
    left_out = sorted(set(footprints) - fitted)
    report("INFO", "Not assembled", f"{len(left_out)} footprint(s): confirm each is on purpose",
           [", ".join(left_out)] if left_out else None)
    bom_parts: dict[str, str] = {}
    if bom_path:
        with bom_path.open(newline="", encoding="utf-8-sig") as bom_file:
            for row in DictReader(bom_file):
                part = column(row, "lcsc part #", "lcsc", "lcsc part", "lcsc part number", "jlcpcb part #")
                for reference in column(row, "designator", "reference", "references").split(","):
                    bom_parts[reference.strip()] = part
        compare_references("BOM against board", set(bom_parts), fitted)
        wrong = []
        for reference, part in bom_parts.items():
            fields = footprints[reference].GetFieldsText() if reference in footprints else {}
            on_board = next((fields[name] for name in LCSC_FIELDS if fields.get(name)), "")
            if part != on_board:
                wrong.append(f"{reference}: BOM {part or 'none'}, board {on_board or 'none'}")
        report("FAIL" if wrong else "OK", "BOM part numbers", "match the board" if not wrong else "differ", wrong)
    if cpl_path:
        with cpl_path.open(newline="", encoding="utf-8-sig") as cpl_file:
            rows = {column(row, "designator", "ref"): row for row in DictReader(cpl_file)}
        compare_references("Placement file against board", set(rows), fitted)
        moved = []
        for reference, row in rows.items():
            if reference not in footprints:
                continue
            position = footprints[reference].GetPosition()
            x, y = (float(sub(r"[^\d.\-]", "", column(row, *names)) or 0)
                    for names in (("mid x", "posx"), ("mid y", "posy")))
            distance = ((x - ToMM(position.x)) ** 2 + (y + ToMM(position.y)) ** 2) ** 0.5
            side = "bottom" if footprints[reference].IsFlipped() else "top"
            if distance > PLACEMENT_TOLERANCE or not column(row, "layer", "side").lower().startswith(side[0]):
                moved.append(f"{reference}: {distance:.1f} mm from the board's position ({side})")
        note = "another origin was used, or the file is stale" if len(moved) > len(rows) / 2 else "differ"
        report("WARN" if moved else "OK", "Placement positions", note if moved else "match the board", moved)
    check_catalogue(bom_parts, footprints, database)


def compare_references(check: str, listed: set[str], fitted: set[str]) -> None:
    details = [f"only in the file: {', '.join(sorted(listed - fitted))}"] if listed - fitted else []
    details += [f"missing from the file: {', '.join(sorted(fitted - listed))}"] if fitted - listed else []
    report("FAIL" if details else "OK", check, "parts differ" if details else f"same {len(fitted)} parts", details)


def check_catalogue(bom_parts: dict[str, str], footprints: dict, database: Path) -> None:
    if not bom_parts:
        return
    if not database.exists():
        report("SKIP", "Parts catalogue", f"no local JLCPCB database at {database}: check values and stock on the site")
        return
    lines: dict[str, list[str]] = {}
    for reference, part in bom_parts.items():
        lines.setdefault(part, []).append(reference)
    connection = connect(f"file:{database}?mode=ro", uri=True)
    details, missing = [], []
    for part, references in lines.items():
        row = connection.execute("select library_type, stock, mfr_part, package, description, "
                                 "date(last_updated, 'unixepoch') from components where lcsc = ?", (part,)).fetchone()
        if row is None:
            missing.append(f"{part or 'no number'}: {', '.join(references)}")
            continue
        value = footprints[references[0]].GetValue() if references[0] in footprints else "?"
        details.append((row[1], f"{part} {row[0]}, stock {row[1]} on {row[5]}, needs {len(references)} a board | "
                        "board: "
                        f"{value}, {','.join(references[:4])}{'...' if len(references) > 4 else ''} | catalogue: "
                        f"{row[2]}, {row[3]}, {row[4]}"))
    print("[INFO] Parts catalogue (least stock first; compare value, package and rating on every line):")
    for _, line in sorted(details):
        print(f"         - {line}")
    report("WARN" if missing else "OK", "Part numbers in the catalogue", "some not found" if missing else "all found",
           missing)


def gerber_function(text: str) -> str:
    match = search(r"TF\.FileFunction,([^*]+)\*", text)
    return match.group(1) if match else ""


def normalised(text: str) -> str:
    noise = ("CreationDate", "GenerationSoftware", "ProjectId", "SameCoordinates", "Created by KiCad")
    return "\n".join(line for line in text.splitlines() if not any(word in line for word in noise))


def drill_holes(texts: list[str]) -> Counter:
    holes: Counter = Counter()
    for text in texts:
        tools = dict(findall(r"(?m)^(T\d+)C([\d.]+)", text))
        scale = 25.4 if "INCH" in text else 1.0
        tool = ""
        for line in text.splitlines():
            if line in tools:
                tool = line
            elif tool and line.startswith(("X", "G00X", "G85")):
                numbers = tuple(round(float(number) * scale, 2) for number in findall(r"[XY](-?[\d.]+)", line))
                holes[(round(float(tools[tool]) * scale, 2), *numbers)] += 1
    return holes


def check_gerbers(archive_path: Path | None, board: BOARD, board_path: Path, scratch: Path) -> None:
    """Plot the current board again and compare: catches order files older than the last change to the board."""
    if not archive_path:
        return
    fresh: dict[str, set[str]] = {}
    for name, options in (("plain", []), ("subtracted", ["--subtract-soldermask"])):
        directory = scratch / name
        directory.mkdir()
        run([KICAD_CLI, "pcb", "export", "gerbers", "--check-zones", *options, "-o", f"{directory}/", str(board_path)],
            capture_output=True)
        for path in directory.iterdir():
            text = path.read_text(errors="replace")
            if gerber_function(text):
                fresh.setdefault(gerber_function(text), set()).add(normalised(text))
    drill_directory = scratch / "drill"
    drill_directory.mkdir()
    run([KICAD_CLI, "pcb", "export", "drill", "--excellon-separate-th", "-o", f"{drill_directory}/", str(board_path)],
        capture_output=True)
    ordered, drills = {}, []
    with ZipFile(archive_path) as archive:
        for name in archive.namelist():
            text = archive.read(name).decode(errors="replace")
            if name.lower().endswith((".drl", ".xln")):
                drills.append(text)
            elif gerber_function(text):
                ordered[gerber_function(text)] = text
    if not fresh or not ordered:
        report("SKIP", "Gerbers against board", "could not plot the board or read the archive's layers")
        return
    copper = {function for function in fresh if function.startswith("Copper")}
    wanted = copper | {function for function in fresh if function.startswith(("Soldermask", "Profile", "Legend"))}
    missing = sorted(wanted - set(ordered))
    report("FAIL" if missing else "OK", "Gerber layers", "missing" if missing else f"{len(ordered)} present", missing)
    differ = []
    for function, text in sorted(ordered.items()):
        if function not in fresh or normalised(text) in fresh[function]:
            continue
        lines = set(normalised(text).splitlines())
        only_files, only_board = min(((len(lines - set(plot.splitlines())), len(set(plot.splitlines()) - lines))
                                      for plot in fresh[function]), key=sum)
        differ.append(f"{function}: {only_files} line(s) only in the order file, {only_board} only in a fresh plot")
    report("FAIL" if differ else "OK", "Gerbers against board",
           "differ from a fresh plot: stale files, or other export options (confirm which; a few lines in every "
           "layer suggests options, many in copper and mask suggests a changed board)" if differ else
           "identical to a fresh plot", differ)
    compare_drills(drill_holes(drills), drill_holes([path.read_text() for path in drill_directory.glob("*.drl")]),
                   board)


def compare_drills(ordered: Counter, fresh: Counter, board: BOARD) -> None:
    if ordered == fresh:
        report("OK", "Drill files against board", f"same {sum(fresh.values())} holes")
        return
    sizes_ordered = Counter({size: 0 for size, *_ in fresh})
    sizes_fresh = Counter({size: 0 for size, *_ in ordered})
    for (size, *_), number in ordered.items():
        sizes_ordered[size] += number
    for (size, *_), number in fresh.items():
        sizes_fresh[size] += number
    details = [f"{size} mm: {sizes_ordered[size]} in the files, {sizes_fresh[size]} on the board"
               for size in sorted(set(sizes_ordered) | set(sizes_fresh))]
    only_files, only_board = ordered - fresh, fresh - ordered
    flip = -1 if sum(1 for hole in fresh if len(hole) > 2 and hole[2] < 0) > len(fresh) / 2 else 1
    items = board_holes(board)
    for label, holes in (("only in the files", only_files), ("only on the board", only_board)):
        for size, *numbers in sorted(holes)[:15]:
            position = (numbers[0], flip * numbers[1]) if len(numbers) >= 2 else None
            what = nearest_hole(items, position) if position else None
            details.append(f"{label}: {size} mm at ({position[0]:.2f}, {position[1]:.2f})"
                           f"{' - ' + what if what else ''}" if position else f"{label}: {size} mm slot")
        if len(holes) > 15:
            details.append(f"{label}: ... {sum(holes.values()) - 15} more")
    same_counts = sizes_ordered == sizes_fresh
    report("FAIL", "Drill files against board",
           f"{sum(only_files.values())} hole(s) only in the files, {sum(only_board.values())} only on the board"
           + (": same count per size, so moved holes or another origin" if same_counts else
              ": different counts, so the files are older or newer than the board") +
           " (board positions in mm, y down)", details)


def board_holes(board: BOARD) -> list[tuple[float, float, str]]:
    """Every hole on the board (mm, y down) and what it is, to name the holes that differ."""
    found = [(ToMM(item.GetPosition().x), ToMM(item.GetPosition().y), f"via on {item.GetNetname() or 'no net'}")
             for item in board.GetTracks() if item.GetClass() == "PCB_VIA"]
    found += [(ToMM(pad.GetPosition().x), ToMM(pad.GetPosition().y),
               f"{footprint.GetReference()} pad {pad.GetNumber()}")
              for footprint in board.GetFootprints() for pad in footprint.Pads() if pad.GetDrillSize().x]
    return found


def nearest_hole(holes: list[tuple[float, float, str]], position: tuple[float, float]) -> str | None:
    """What is at a hole position on the board; for a hole only in the files, the nearest hole now (it moved)."""
    if not holes:
        return None
    distance, what = min((((x - position[0]) ** 2 + (y - position[1]) ** 2) ** 0.5, what) for x, y, what in holes)
    return what if distance < 0.01 else f"nearest on the board: {what}, {distance:.2f} mm away"


def check_git(board_path: Path) -> None:
    def git(*arguments: str) -> str:
        return run(["git", "-C", str(board_path.parent), *arguments], capture_output=True, text=True).stdout.strip()
    commit = git("log", "-1", "--format=%h %cs")
    if not commit:
        report("INFO", "Commit", "not in git")
        return
    changed = git("status", "--short", ".").splitlines()
    report("INFO", "Commit", f"{commit}, {len(changed)} uncommitted change(s) beside the board", changed)


def parse_arguments() -> Namespace:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("--bom")
    parser.add_argument("--cpl")
    parser.add_argument("--gerbers")
    parser.add_argument("--parts-db", type=Path, default=DEFAULT_PARTS_DATABASE)
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    board_path = arguments.board.resolve()
    directory = board_path.parent
    check_git(board_path)
    with TemporaryDirectory() as scratch_name:
        scratch = Path(scratch_name)
        # 3D models are large and no check needs them.
        copytree(directory, scratch / "project", ignore=ignore_patterns("*.step", "*.stp", "*.wrl", "*.lck", ".git",
                                                                      "*-backups"))
        copy = scratch / "project" / board_path.name
        board = LoadBoard(str(copy))
        check_rules(copy, scratch)
        check_project_settings(copy)
        check_geometry(board)
        bom = only_file(arguments.bom, directory, ["*[bB][oO][mM]*.csv"], "BOM")
        cpl = only_file(arguments.cpl, directory, ["*[cC][pP][lL]*.csv", "*-pos.csv", "*position*.csv"],
                        "Placement file")
        check_assembly_files(board, bom, cpl, arguments.parts_db)
        check_gerbers(only_file(arguments.gerbers, directory, ["*[gG]erber*.zip"], "Gerbers"), board, copy, scratch)
    print("\n" + ", ".join(f"{count} {status}" for status, count in results.items()))
    raise SystemExit(1 if results["FAIL"] else 0)


if __name__ == "__main__":
    main()
