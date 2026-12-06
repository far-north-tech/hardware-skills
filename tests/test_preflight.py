from collections import Counter
from json import dumps
from os import environ
from pathlib import Path
from sqlite3 import connect
from subprocess import run
from sys import executable
from unittest import TestCase
from zipfile import ZipFile

from support import SCRIPTS, ScratchTestCase, captured, needs_kicad_cli

import preflight
from boards import Builder
from pcbnew import CAPPING_MODE_CAPPED, FILLING_MODE_FILLED, VECTOR2I, FromMM, LoadBoard

EXCELLON = """M48
{units}
T1C{size}
%
G90
T1
X10.0Y-5.0
X20.0Y-5.0
M30
"""


class PreflightTestCase(ScratchTestCase):
    def setUp(self) -> None:
        super().setUp()
        preflight.results.clear()


class TextTest(PreflightTestCase):
    def test_gerber_function(self) -> None:
        self.assertEqual(preflight.gerber_function("%TF.FileFunction,Copper,L1,Top*%\nG04*"), "Copper,L1,Top")
        self.assertEqual(preflight.gerber_function("G04 no attributes*"), "")

    def test_normalised_drops_dates_and_versions(self) -> None:
        first = "%TF.CreationDate,2026-01-01*%\nX1Y1D01*\n%TF.GenerationSoftware,KiCad,10.0.1*%"
        second = "%TF.CreationDate,2026-02-02*%\nX1Y1D01*\n%TF.GenerationSoftware,KiCad,10.0.7*%"
        self.assertEqual(preflight.normalised(first), preflight.normalised(second))
        self.assertNotEqual(preflight.normalised(first), preflight.normalised(first.replace("X1", "X2")))

    def test_drill_holes(self) -> None:
        metric = preflight.drill_holes([EXCELLON.format(units="METRIC", size="0.300")])
        self.assertEqual(metric, Counter({(0.3, 10.0, -5.0): 1, (0.3, 20.0, -5.0): 1}))
        inch = preflight.drill_holes([EXCELLON.format(units="INCH", size="0.0118")])
        self.assertEqual(sorted(inch), [(0.3, 254.0, -127.0), (0.3, 508.0, -127.0)])

    def test_column(self) -> None:
        self.assertEqual(preflight.column({"LCSC Part #": " C1 "}, "lcsc part #"), "C1")

    def test_violations(self) -> None:
        output = captured(preflight.report_violations, "DRC", [
            {"severity": "warning", "type": "silk_overlap", "description": "Silk", "items": []},
            {"severity": "error", "type": "clearance", "description": "Too close", "excluded": True,
             "items": [{"description": "Track [A]"}]}])
        self.assertIn("[WARN] DRC: 1 finding(s)", output)
        self.assertIn("[INFO] DRC: 1 excluded in the project", output)
        self.assertIn("error clearance: Too close [Track [A]]", output)
        output = captured(preflight.report_violations, "ERC", [{"severity": "error", "type": "pin", "items": []}])
        self.assertIn("[FAIL] ERC: 1 finding(s)", output)
        self.assertEqual(captured(preflight.report_violations, "X", []), "[OK] X: 0 finding(s)\n")

    def test_long_details_are_cut(self) -> None:
        output = captured(preflight.report, "INFO", "Many", "", [str(number) for number in range(45)])
        self.assertIn("- ... 5 more", output)

    def test_only_file(self) -> None:
        self.assertEqual(captured(preflight.only_file, None, self.scratch, ["*bom*.csv"], "BOM"),
                         "[SKIP] BOM: no file found\n")
        (self.scratch / "a-bom.csv").write_text("")
        self.assertEqual(preflight.only_file(None, self.scratch, ["*bom*.csv"], "BOM"), self.scratch / "a-bom.csv")
        (self.scratch / "b-bom.csv").write_text("")
        output = captured(preflight.only_file, None, self.scratch, ["*bom*.csv"], "BOM")
        self.assertIn("[SKIP] BOM: several candidates, name one", output)
        self.assertEqual(preflight.only_file("given.csv", self.scratch, [], "BOM"), Path("given.csv"))


class ProjectSettingsTest(PreflightTestCase):
    def test_loose_rules_and_switched_off_checks(self) -> None:
        board = self.scratch / "settings.kicad_pcb"
        board.with_suffix(".kicad_pro").write_text(dumps({
            "board": {"design_settings": {"rule_severities": {"silk_overlap": "ignore", "clearance": "error"},
                                          "rules": {"min_clearance": 0.05, "min_track_width": 0.1}}},
            "erc": {"rule_severities": {"pin_not_connected": "ignore"}}}))
        output = captured(preflight.check_project_settings, board)
        self.assertIn("[INFO] Checks switched off: 2", output)
        self.assertIn("- DRC silk_overlap", output)
        self.assertIn("- ERC pin_not_connected", output)
        self.assertIn("[WARN] DRC minimums against JLCPCB", output)
        self.assertIn("copper clearance: project allows 0.05 mm, JLCPCB's limit is 0.09 mm", output)
        self.assertNotIn("track width:", output)

    def test_no_project(self) -> None:
        output = captured(preflight.check_project_settings, self.scratch / "none.kicad_pcb")
        self.assertIn("[SKIP] Project settings: no .kicad_pro", output)


class ViasInPadsTest(PreflightTestCase):
    """U1's small pads at (10, 10) and (12, 10), a 2 x 2 mm thermal pad at (20, 10)."""

    def board(self, vias: list[tuple[float, float]], sealed: bool = False):
        builder = Builder()
        builder.footprint("U1", 10, 10, [(1, 0, 0, "A"), (2, 2, 0, "B"), (3, 10, 0, "GND", 2.0, 2.0)])
        for x, y in vias:
            via = builder.via("A", x, y)
            if sealed:
                via.SetFillingMode(FILLING_MODE_FILLED)
                via.SetCappingMode(CAPPING_MODE_CAPPED)
        return builder.save(self.scratch / "vias.kicad_pcb")

    def check(self, board) -> str:
        return captured(preflight.check_vias_in_pads, board,
                        [item for item in board.GetTracks() if item.GetClass() == "PCB_VIA"])

    def test_via_in_a_pad(self) -> None:
        output = self.check(self.board([(10, 10)]))
        self.assertIn("[FAIL] Vias in soldered pads: 1 via(s) open into a soldered pad", output)
        self.assertIn("via at (10.00, 10.00) A, 0.30 mm hole: U1 pad 1 (centre in the pad)", output)

    def test_hole_cutting_into_a_pad(self) -> None:
        output = self.check(self.board([(10.5, 10)]))
        self.assertIn("U1 pad 1 (hole cuts 0.050 mm into the pad)", output)

    def test_via_near_a_pad(self) -> None:
        output = self.check(self.board([(10.7, 10)]))
        self.assertIn("[OK] Vias in soldered pads", output)
        self.assertIn("[INFO] Vias near soldered pads: 1", output)
        self.assertIn("U1 pad 1 (hole edge 0.150 mm from the pad)", output)

    def test_thermal_pads_are_not_counted(self) -> None:
        output = self.check(self.board([(20, 10), (20.5, 10.5)]))
        self.assertIn("[OK] Vias in soldered pads: none outside thermal pads (2 in thermal pads, not counted)", output)

    def test_filled_and_capped(self) -> None:
        output = self.check(self.board([(10, 10)], sealed=True))
        self.assertIn("[OK] Vias in soldered pads", output)
        self.assertIn("[INFO] Filled and capped vias in pads: 1", output)

    def test_small_vias_need_a_paid_option(self) -> None:
        builder = Builder()
        builder.via("A", 5, 5, drill=0.15, diameter=0.35)
        builder.via("A", 8, 5)
        output = captured(preflight.check_geometry, builder.save(self.scratch / "small.kicad_pcb"))
        self.assertIn("[INFO] Board: 2 layers, 40.1 x 30.1 mm, 2 vias", output)
        self.assertIn("[WARN] Via sizes: some need a paid JLCPCB option", output)
        self.assertIn("- 0.15 mm hole in 0.35 mm: 1", output)
        self.assertNotIn("0.3 mm hole", output)


class AssemblyFilesTest(PreflightTestCase):
    def setUp(self) -> None:
        super().setUp()
        builder = Builder()
        builder.footprint("R1", 10, 10, [(1, 0, 0, "A")], fields={"LCSC": "C100"}, value="10k")
        builder.footprint("R2", 20, 10, [(1, 0, 0, "A")], fields={"LCSC": "C100"}, value="10k")
        builder.footprint("C1", 30, 10, [(1, 0, 0, "A")], fields={"LCSC": "C300"}, value="1u")
        builder.footprint("TP1", 5, 25, [(1, 0, 0, "A")]).SetDNP(True)
        self.board = builder.save(self.scratch / "assembly.kicad_pcb")
        self.database = self.scratch / "parts.db"

    def check(self, bom: str | None, cpl: str | None) -> str:
        paths = []
        for name, text in (("bom.csv", bom), ("cpl.csv", cpl)):
            if text is not None:
                (self.scratch / name).write_text(text)
            paths.append(self.scratch / name if text is not None else None)
        return captured(preflight.check_assembly_files, self.board, *paths, self.database)

    def test_files_that_match(self) -> None:
        output = self.check("Comment,Designator,Footprint,LCSC Part #\n10k,\"R1,R2\",R0603,C100\n1u,C1,C0603,C300\n",
                            "Designator,Mid X,Mid Y,Layer,Rotation\nR1,10,-10,Top,0\nR2,20mm,-10mm,top,0\n"
                            "C1,30,-10,Top,90\n")
        self.assertIn("[INFO] Not assembled: 1 footprint(s)", output)
        self.assertIn("- TP1", output)
        self.assertIn("[OK] BOM against board: same 3 parts", output)
        self.assertIn("[OK] BOM part numbers: match the board", output)
        self.assertIn("[OK] Placement file against board: same 3 parts", output)
        self.assertIn("[OK] Placement positions: match the board", output)
        self.assertIn("[SKIP] Parts catalogue: no local JLCPCB database", output)

    def test_files_that_differ(self) -> None:
        output = self.check("Designator,LCSC Part #\nR1,C100\nR2,C999\nTP1,C5\n",
                            "Designator,Mid X,Mid Y,Layer,Rotation\nR1,10,-10,Top,0\nR2,26,-10,Top,0\n"
                            "C1,30,-10,Bottom,0\n")
        self.assertIn("[FAIL] BOM against board: parts differ", output)
        self.assertIn("- only in the file: TP1", output)
        self.assertIn("- missing from the file: C1", output)
        self.assertIn("[FAIL] BOM part numbers: differ", output)
        self.assertIn("- R2: BOM C999, board C100", output)
        self.assertIn("- TP1: BOM C5, board none", output)
        self.assertIn("[WARN] Placement positions: another origin was used, or the file is stale", output)
        self.assertIn("- R2: 6.0 mm from the board's position (top)", output)
        self.assertIn("- C1: 0.0 mm from the board's position (top)", output)

    def test_catalogue(self) -> None:
        database = connect(self.database)
        database.execute("create table components (lcsc text, library_type text, stock integer, mfr_part text, "
                         "package text, description text, last_updated integer)")
        database.execute("insert into components values ('C100', 'Basic', 5000, 'RES-10K', '0603', '10k 1%', 0)")
        database.commit()
        database.close()
        output = self.check("Designator,LCSC Part #\nR1,C100\nR2,C100\nC1,C300\n", None)
        self.assertIn("C100 Basic, stock 5000 on 1970-01-01, needs 2 a board | board: 10k, R1,R2 | catalogue: "
                      "RES-10K, 0603, 10k 1%", output)
        self.assertIn("[WARN] Part numbers in the catalogue: some not found", output)
        self.assertIn("- C300: C1", output)


class DrillComparisonTest(PreflightTestCase):
    def test_same_holes(self) -> None:
        holes = Counter({(0.3, 10.0, -5.0): 1})
        self.assertIn("[OK] Drill files against board: same 1 holes",
                      captured(preflight.compare_drills, holes, holes, None))

    def test_moved_hole(self) -> None:
        builder = Builder()
        builder.via("A", 10, 5)
        board = builder.save(self.scratch / "drills.kicad_pcb")
        ordered = Counter({(0.3, 12.0, -5.0): 1})
        fresh = Counter({(0.3, 10.0, -5.0): 1})
        output = captured(preflight.compare_drills, ordered, fresh, board)
        self.assertIn("[FAIL] Drill files against board: 1 hole(s) only in the files, 1 only on the board: same "
                      "count per size, so moved holes or another origin", output)
        self.assertIn("only in the files: 0.3 mm at (12.00, 5.00) - nearest on the board: via on A, 2.00 mm away",
                      output)
        self.assertIn("only on the board: 0.3 mm at (10.00, 5.00) - via on A", output)


class GitTest(PreflightTestCase):
    def test_outside_git(self) -> None:
        board = self.scratch / "nogit" / "board.kicad_pcb"
        board.parent.mkdir()
        self.assertEqual(captured(preflight.check_git, board), "[INFO] Commit: not in git\n")

    def test_in_git(self) -> None:
        folder = self.scratch / "repository"
        folder.mkdir()
        (folder / "board.kicad_pcb").write_text("")
        identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
        for command in (["init", "-q"], ["add", "."], [*identity, "commit", "-qm", "First"]):
            run(["git", "-C", str(folder), *command], check=True, capture_output=True)
        (folder / "notes.txt").write_text("")
        output = captured(preflight.check_git, folder / "board.kicad_pcb")
        self.assertRegex(output, r"\[INFO\] Commit: [0-9a-f]+ \d{4}-\d\d-\d\d, 1 uncommitted change\(s\)")


def clean_board(folder: Path) -> Path:
    """Two resistors joined by a track and a via, with a part number each."""
    builder = Builder()
    builder.footprint("R1", 10, 10, [(1, 0, 0, "A")], fields={"LCSC": "C100"})
    builder.footprint("R2", 30, 10, [(1, 0, 0, "A")], fields={"LCSC": "C100"})
    builder.track("A", (10, 10), (20, 10))
    builder.via("A", 20, 10)
    builder.track("A", (20, 10), (30, 10))
    board = folder / "clean.kicad_pcb"
    builder.save(board)
    return board


@needs_kicad_cli
class KicadCliTest(PreflightTestCase):
    def test_custom_rules(self) -> None:
        board = clean_board(self.scratch)
        rules = board.with_suffix(".kicad_dru")
        rule = '(version 1)\n(rule "{name}" (condition "A.NetName == \'A\'") (constraint {constraint} (min 0.1mm)))\n'
        rules.write_text(rule.format(name="wide", constraint="track_width"))
        output = captured(preflight.check_custom_rules, board, self.scratch)
        self.assertIn("[OK] Custom rules: loaded", output)
        self.assertNotIn("review_canary", rules.read_text())
        rules.write_text(rule.format(name="broken", constraint="nonsense"))
        output = captured(preflight.check_custom_rules, board, self.scratch)
        self.assertIn("[FAIL] Custom rules: clean.kicad_dru is not applied", output)

    def test_gerbers_against_the_board(self) -> None:
        board_path = clean_board(self.scratch)
        files = self.scratch / "files"
        files.mkdir()
        cli = environ["KICAD_CLI"]
        run([cli, "pcb", "export", "gerbers", "-o", f"{files}/", str(board_path)], check=True, capture_output=True)
        run([cli, "pcb", "export", "drill", "--excellon-separate-th", "-o", f"{files}/", str(board_path)], check=True,
            capture_output=True)
        archive = self.scratch / "gerbers.zip"
        with ZipFile(archive, "w") as zip_file:
            for path in files.iterdir():
                zip_file.write(path, path.name)
        output = self.compare(archive, board_path)
        self.assertIn("[OK] Gerber layers", output)
        self.assertIn("[OK] Gerbers against board: identical to a fresh plot", output)
        self.assertIn("[OK] Drill files against board: same 1 holes", output)

        board = LoadBoard(str(board_path))
        via = next(item for item in board.GetTracks() if item.GetClass() == "PCB_VIA")
        via.Move(VECTOR2I(0, FromMM(1)))
        board.Save(str(board_path))
        output = self.compare(archive, board_path)
        self.assertIn("[FAIL] Gerbers against board: differ from a fresh plot", output)
        self.assertIn("[FAIL] Drill files against board: 1 hole(s) only in the files, 1 only on the board", output)

    def compare(self, archive: Path, board_path: Path) -> str:
        scratch = self.scratch / f"plot{len(list(self.scratch.glob('plot*')))}"
        scratch.mkdir()
        return captured(preflight.check_gerbers, archive, LoadBoard(str(board_path)), board_path, scratch)

    def test_whole_run(self) -> None:
        (self.scratch / "project").mkdir()
        board = clean_board(self.scratch / "project")
        (board.parent / "board-bom.csv").write_text("Designator,LCSC Part #\n\"R1,R2\",C100\n")
        before = sorted(path.name for path in board.parent.iterdir())
        process = run([str(SCRIPTS / "run.sh"), "preflight.py", str(board), "--parts-db", str(self.scratch / "none")],
                      capture_output=True, text=True, env={**environ, "KICAD_PYTHON": executable})
        self.assertIn(process.returncode, (0, 1), process.stderr)
        output = process.stdout
        for check in ("Commit", "ERC", "DRC", "Unconnected items", "Board", "Via sizes", "Vias in soldered pads",
                      "BOM against board", "BOM part numbers", "Placement file", "Gerbers"):
            self.assertRegex(output, rf"\[(OK|INFO|WARN|FAIL|SKIP)\] {check}")
        self.assertIn("[OK] BOM part numbers: match the board", output)
        self.assertRegex(output.splitlines()[-1], r"^\d+ (OK|INFO|WARN|FAIL|SKIP)")
        self.assertEqual(process.returncode, 1 if "[FAIL]" in output else 0)
        self.assertEqual(sorted(path.name for path in board.parent.iterdir()), before, "the project was changed")


class CommandLineTest(TestCase):
    def test_help(self) -> None:
        process = run([str(SCRIPTS / "run.sh"), "preflight.py", "--help"], capture_output=True, text=True,
                      env={**environ, "KICAD_PYTHON": executable})
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("--gerbers", process.stdout)
