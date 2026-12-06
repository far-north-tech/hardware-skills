from os import environ
from pathlib import Path
from subprocess import run
from sys import executable
from unittest import TestCase

from support import SCRIPTS, ScratchTestCase

import assembly_fit
from boards import Builder

# Two-pad footprints as easyeda2kicad writes them, pad 1 on the left.
TWO_PADS = """(footprint "{name}"
  (layer "F.Cu")
  (pad "1" smd rect (at -0.8 0) (size 0.8 0.8) (layers "F.Cu" "F.Paste" "F.Mask"))
  (pad "2" smd rect (at 0.8 0) (size 0.8 0.8) (layers "F.Cu" "F.Paste" "F.Mask"))
)
"""
DIODE_SYMBOL = """(kicad_symbol_lib
  (symbol "D"
    (pin passive line (at -2.54 0 0) (length 2.54)
      (name "K" (effects (font (size 1 1))))
      (number "1" (effects (font (size 1 1)))))
    (pin passive line (at 2.54 0 180) (length 2.54) (name "A" (effects (font (size 1 1)))) (number "2"))))
"""
HEADER = "Designator,Mid X,Mid Y,Layer,Rotation\n"


class HelpersTest(ScratchTestCase):
    def test_column_ignores_case_and_spaces(self) -> None:
        row = {" Mid X ": " 1.5mm ", "Designator": "R1"}
        self.assertEqual(assembly_fit.column(row, "mid x", "posx"), "1.5mm")
        self.assertEqual(assembly_fit.column(row, "rotation"), "")

    def test_nanometres(self) -> None:
        self.assertEqual(assembly_fit.nanometres(1.2345), 1_234_500)

    def test_footprint_folders(self) -> None:
        (self.scratch / "C1" / "lib.pretty").mkdir(parents=True)
        (self.scratch / "C1" / "lib.pretty" / "A.kicad_mod").write_text("")
        (self.scratch / "C2.pretty").mkdir()
        (self.scratch / "C2.pretty" / "B.kicad_mod").write_text("")
        self.assertEqual([path.name for path in assembly_fit.footprint_files("C1", self.scratch)], ["A.kicad_mod"])
        self.assertEqual([path.name for path in assembly_fit.footprint_files("C2", self.scratch)], ["B.kicad_mod"])
        self.assertEqual(assembly_fit.footprint_files("C3", self.scratch), [])

    def test_symbol_pins(self) -> None:
        (self.scratch / "C9").mkdir()
        (self.scratch / "C9" / "lib.kicad_sym").write_text(DIODE_SYMBOL)
        self.assertEqual(assembly_fit.symbol_pins("C9", self.scratch), {"1": "K", "2": "A"})
        self.assertEqual(assembly_fit.symbol_pins("C10", self.scratch), {})


class FitTest(ScratchTestCase):
    """R1 and D1 at (10, 10) and (20, 10), pad 1 on the left; U1 without a part number."""

    def setUp(self) -> None:
        super().setUp()
        builder = Builder()
        builder.footprint("R1", 10, 10, [(1, -0.8, 0, "A"), (2, 0.8, 0, "B")], fields={"LCSC": "C100"})
        builder.footprint("D1", 20, 10, [(1, -0.8, 0, "K"), (2, 0.8, 0, "B")], fields={"LCSC": "C200"},
                          library_id="Diode_SMD:D_0603")
        builder.footprint("U1", 30, 10, [(1, 0, 0, "A")])
        self.board = self.scratch / "fit.kicad_pcb"
        builder.save(self.board)
        self.footprints = self.scratch / "jlc"
        for part, name in (("C100", "R0603"), ("C200", "D0603")):
            folder = self.footprints / part / "lib.pretty"
            folder.mkdir(parents=True)
            (folder / f"{name}.kicad_mod").write_text(TWO_PADS.format(name=name))
        (self.footprints / "C200" / "lib.kicad_sym").write_text(DIODE_SYMBOL)

    def fit(self, rows: str) -> tuple[int, str]:
        placement = self.scratch / "cpl.csv"
        placement.write_text(HEADER + rows)
        process = run([str(SCRIPTS / "run.sh"), "assembly_fit.py", str(self.board), str(placement),
                       str(self.footprints)], capture_output=True, text=True,
                      env={**environ, "KICAD_PYTHON": executable})
        self.assertIn(process.returncode, (0, 1), process.stderr)
        return process.returncode, process.stdout

    def test_parts_that_fit(self) -> None:
        code, output = self.fit("R1,10mm,-10mm,Top,0\nD1,20mm,-10mm,Top,0\n")
        self.assertEqual(code, 0, output)
        self.assertIn("R1 C100 R0603 (worst offset 0.000 mm): 1=A, 2=B", output)
        self.assertIn("D1 C200 D0603 (worst offset 0.000 mm): K=K, A=B", output)
        self.assertIn("2 placed parts; 0 problem(s); 0 pin mismatch(es); 0 not checked", output)

    def test_non_polar_part_turned_round_is_fine(self) -> None:
        code, output = self.fit("R1,10,-10,Top,180\n")
        self.assertEqual(code, 0, output)

    def test_polar_part_turned_round(self) -> None:
        code, output = self.fit("D1,20,-10,Top,180\n")
        self.assertEqual(code, 1)
        self.assertIn("PIN MISMATCH: D1 (C200, D0603): 2 pin(s): their 1 on our 2 (B; our 1 is K)", output)

    def test_wrong_rotation(self) -> None:
        code, output = self.fit("R1,10,-10,Top,90\n")
        self.assertEqual(code, 1)
        self.assertIn("PROBLEM: R1 (C100): JLCPCB pad 1 lands 1.13 mm from our nearest pad", output)
        self.assertIn("PROBLEM: R1: our pad 1 (A) has no JLCPCB pad on it", output)

    def test_parts_that_cannot_be_checked(self) -> None:
        code, output = self.fit("U1,30,-10,Top,0\nR1,10,-10,Bottom,0\nQ7,1,1,Top,0\n")
        self.assertEqual(code, 1)
        self.assertIn("NOT CHECKED: U1: no LCSC number on the board", output)
        self.assertIn("NOT CHECKED: R1 (C100): bottom side", output)
        self.assertIn("PROBLEM: Q7: in the placement file, not on the board", output)

    def test_missing_footprint(self) -> None:
        (self.footprints / "C100" / "lib.pretty" / "R0603.kicad_mod").unlink()
        code, output = self.fit("R1,10,-10,Top,0\n")
        self.assertIn("NOT CHECKED: R1 (C100): 0 JLCPCB footprints in the folder, need exactly 1", output)


class CommandLineTest(TestCase):
    def test_help(self) -> None:
        process = run([str(SCRIPTS / "run.sh"), "assembly_fit.py", "--help"], capture_output=True, text=True,
                      env={**environ, "KICAD_PYTHON": executable})
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("placement file", process.stdout)
        self.assertTrue(Path(SCRIPTS / "run.sh").stat().st_mode & 0o111, "run.sh is not executable")
