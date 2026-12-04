"""Check the placement file against JLCPCB's own footprints: for every placed part, take JLCPCB's (EasyEDA) footprint
for its LCSC number, put it where the placement file tells JLCPCB to (Mid X / Mid Y with Y up, Rotation), and check
that each of its pads lands on one of our pads, that every one of our soldered pads is covered, and that each of
JLCPCB's pins lands on our pin of the same number (or at least the same net). This catches wrong rotations, a part
turned 180 degrees (its pads still land, on the wrong pins), origin offsets and footprints that do not match the part.

A pin landing on another number is listed as a PIN MISMATCH: a real fault, or a numbering convention (JLCPCB numbers
many LEDs and diodes cathode = 2). Settle each one from the part's polarity mark, never by assuming the convention.

    run.sh assembly_fit.py <board.kicad_pcb> <cpl.csv> <footprint folder> [--easyeda2kicad PATH]

The footprint folder holds JLCPCB's footprints by LCSC number, as easyeda2kicad writes them: <LCSC>/lib.pretty/*.kicad_mod
(with <LCSC>/lib.kicad_sym for pin names) or <LCSC>.pretty/*.kicad_mod. With --easyeda2kicad, missing parts are
fetched into it (only the LCSC numbers leave the machine). Parts that cannot be checked are listed, never skipped
silently. Exit code 1 if a pad does not land.
"""

from argparse import ArgumentParser
from csv import DictReader
from pathlib import Path
from re import IGNORECASE, findall, search, sub
from subprocess import run

from pcbnew import B_Cu, EDA_ANGLE, F_Cu, FootprintLoad, LoadBoard, PAD_ATTRIB_NPTH, ToMM, VECTOR2I

# A JLCPCB pad centre must be this close to one of ours, or inside it (EasyEDA splits some pads), mm.
CENTRE_TOLERANCE = 0.15
# Two-pad parts that work either way round, unless the footprint says polarised.
NON_POLAR_PREFIXES = ("R", "L", "FB", "F", "C")
POLARISED_FOOTPRINT = r"CP_|Tantal|Elec|Polar|CASE-[A-E]"
LCSC_FIELDS = ("LCSC", "LCSC Part #", "LCSC Part", "LCSC Part Number", "JLCPCB Part #", "JLCPCB Part", "JLC")


def nanometres(millimetres: float) -> int:
    return int(round(millimetres * 1_000_000))


def column(row: dict[str, str], *names: str) -> str:
    for key, value in row.items():
        if key and key.strip().lower() in names:
            return (value or "").strip()
    return ""


def footprint_files(part: str, folder: Path) -> list[Path]:
    return sorted([*(folder / part).glob("**/*.kicad_mod"), *(folder / f"{part}.pretty").glob("*.kicad_mod")])


def fetch(part: str, folder: Path, tool: str | None) -> None:
    if tool and not footprint_files(part, folder):
        run([tool, "--lcsc_id", part, "--footprint", "--symbol", "--output", str(folder / part / "lib"),
             "--overwrite"], capture_output=True)


def symbol_pins(part: str, folder: Path) -> dict[str, str]:
    """Pin number -> pin name from JLCPCB's symbol, when it was fetched."""
    for path in (folder / part).glob("**/*.kicad_sym"):
        text = path.read_text().replace("\n", " ")
        return {number: name for name, number in
                findall(r'\(pin \w+ \w+.*?\(name "([^"]*)".*?\(number "([^"]*)"', text)}
    return {}


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("cpl", type=Path)
    parser.add_argument("footprints", type=Path)
    parser.add_argument("--easyeda2kicad")
    arguments = parser.parse_args()
    board = LoadBoard(str(arguments.board.resolve()))
    with arguments.cpl.open(newline="", encoding="utf-8-sig") as cpl_file:
        rows = {column(row, "designator", "ref"): row for row in DictReader(cpl_file)}
    problems: list[str] = []
    mismatches: dict[str, list[str]] = {}
    unchecked: list[str] = []
    for reference, row in sorted(rows.items()):
        ours = board.FindFootprintByReference(reference)
        if ours is None:
            problems.append(f"{reference}: in the placement file, not on the board")
            continue
        fields = ours.GetFieldsText()
        part = next((fields[name] for name in LCSC_FIELDS if fields.get(name)), "")
        if not part:
            unchecked.append(f"{reference}: no LCSC number on the board")
            continue
        fetch(part, arguments.footprints, arguments.easyeda2kicad)
        files = footprint_files(part, arguments.footprints)
        if len(files) != 1:
            unchecked.append(f"{reference} ({part}): {len(files)} JLCPCB footprints in the folder, need exactly 1")
            continue
        if column(row, "layer", "side").lower().startswith("b"):
            unchecked.append(f"{reference} ({part}): bottom side, JLCPCB's bottom rotation convention not modelled")
            continue
        theirs = FootprintLoad(str(files[0].parent), files[0].stem)
        x = float(sub(r"[^\d.\-]", "", column(row, "mid x", "posx")))
        y = float(sub(r"[^\d.\-]", "", column(row, "mid y", "posy")))
        theirs.SetPosition(VECTOR2I(nanometres(x), nanometres(-y)))
        theirs.SetOrientation(EDA_ANGLE(float(column(row, "rotation", "rot") or 0)))
        our_pads = [pad for pad in ours.Pads() if pad.IsOnLayer(F_Cu) or pad.IsOnLayer(B_Cu)]
        if not our_pads:
            unchecked.append(f"{reference}: no copper pads")
            continue
        their_pads = [pad for pad in theirs.Pads() if pad.GetAttribute() != PAD_ATTRIB_NPTH]
        nets_by_number: dict[str, set[str]] = {}
        for pad in our_pads:
            nets_by_number.setdefault(pad.GetNumber(), set()).add(pad.GetNetname())
        non_polar = (len(nets_by_number) <= 2 and reference.rstrip("0123456789") in NON_POLAR_PREFIXES
                     and not search(POLARISED_FOOTPRINT, f"{ours.GetFPIDAsString()} {files[0].stem}", IGNORECASE))
        landing: dict[str, set[str]] = {}
        worst = 0.0
        for pad in their_pads:
            position = pad.GetPosition()
            nearest = min(our_pads, key=lambda candidate: (candidate.GetPosition() - position).EuclideanNorm())
            distance = ToMM((nearest.GetPosition() - position).EuclideanNorm())
            if distance > CENTRE_TOLERANCE and not nearest.HitTest(position):
                problems.append(f"{reference} ({part}): JLCPCB pad {pad.GetNumber()} lands {distance:.2f} mm from "
                                f"our nearest pad {nearest.GetNumber()}")
                continue
            worst = max(worst, distance if distance <= CENTRE_TOLERANCE else 0.0)
            net = nearest.GetNetname() or "(no net)"
            landing.setdefault(pad.GetNumber(), set()).add(net)
            expected = nets_by_number.get(pad.GetNumber())
            if (expected is not None and nearest.GetNumber() != pad.GetNumber() and nearest.GetNetname() not in expected
                    and not non_polar):
                mismatches.setdefault(f"{reference} ({part}, {files[0].stem})", []).append(
                    f"their {pad.GetNumber()} on our {nearest.GetNumber()} ({net}; our {pad.GetNumber()} is "
                    f"{'/'.join(expected)})")
        for pad in our_pads:
            if pad.GetAttribute() == PAD_ATTRIB_NPTH or not pad.GetNumber():
                continue
            if not any(pad.HitTest(other.GetPosition(), nanometres(CENTRE_TOLERANCE)) or other.HitTest(pad.GetPosition())
                       for other in their_pads):
                problems.append(f"{reference}: our pad {pad.GetNumber()} ({pad.GetNetname()}) has no JLCPCB pad on it")
        names = symbol_pins(part, arguments.footprints)
        mapping = ", ".join(f"{names.get(number, number)}={'/'.join(sorted(nets))}" for number, nets in
                            sorted(landing.items(), key=lambda item: (len(item[0]), item[0])))
        print(f"{reference} {part} {files[0].stem} (worst offset {worst:.3f} mm): {mapping}")
    print(f"\n{len(rows)} placed parts; {len(problems)} problem(s); {len(mismatches)} pin mismatch(es); "
          f"{len(unchecked)} not checked")
    for problem in dict.fromkeys(problems):
        print(f"  PROBLEM: {problem}")
    for part, pins in mismatches.items():
        print(f"  PIN MISMATCH: {part}: {len(pins)} pin(s): {'; '.join(pins[:6])}{' ...' if len(pins) > 6 else ''}")
    for line in unchecked:
        print(f"  NOT CHECKED: {line}")
    raise SystemExit(1 if problems or mismatches else 0)


if __name__ == "__main__":
    main()
