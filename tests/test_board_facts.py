from os import environ
from pathlib import Path
from subprocess import run
from sys import executable
from unittest.mock import patch

from support import SCRIPTS, ScratchTestCase, captured, needs_kicad_cli, needs_pdftoppm

import board_facts
from boards import Builder
from pcbnew import B_Cu

# One node per line, then one field per line as KiCad 10 writes it.
NETLIST = """(export (version "E")
  (nets
    (net (code "1") (name "+3V3") (class "Default")
      (node (ref "U1") (pin "1") (pinfunction "VDD") (pintype "power_in"))
      (node (ref "C1") (pin "1") (pintype "passive")))
		(net
			(code "2")
			(name "GND")
			(node
				(ref "U1")
				(pin "2")
				(pinfunction "GND")
				(pintype "power_in")
			)
			(node
				(ref "C1")
				(pin "2")
				(pintype "passive")
			)
		)))
"""


def example_board(builder: Builder) -> None:
    """An IC with a supply pin, a decoupling capacitor, a USB pair to a connector (one line longer) and an ESD part on
    one line, a supply pin with no capacitor and a part left unfitted."""
    builder.footprint("U1", 10, 10, [(1, -1, -1, "+3V3"), (2, 1, -1, "GND"), (3, 1, 1, "USB_D+"),
                                     (4, 1, 3, "USB_D-"), (5, -1, 1, "VBUS")],
                      fields={"LCSC": "C123"}, value="MCU")
    builder.footprint("C1", 9, 6, [(1, 0, 0, "+3V3"), (2, 2, 0, "GND")], value="100n")
    builder.footprint("J1", 30, 11, [(1, 0, 0, "USB_D+"), (2, 0, 2, "USB_D-")])
    builder.footprint("D1", 15, 7, [(1, 0, 0, "USB_D+"), (2, 2, 0, "USB_D-")])
    builder.footprint("R1", 35, 25, [(1, 0, 0, "VBUS"), (2, 2, 0, "")]).SetDNP(True)
    builder.track("USB_D+", (11, 11), (30, 11))
    builder.track("USB_D+", (15, 11), (15, 7))
    builder.route("USB_D-", [(11, 13), (20, 13), (20, 15), (25, 15), (25, 13), (30, 13)])
    builder.zone("GND", B_Cu, [(0, 0), (40, 0), (40, 30), (0, 30)])


class FactsTest(ScratchTestCase):
    def setUp(self) -> None:
        super().setUp()
        builder = Builder()
        example_board(builder)
        self.board = builder.save(self.scratch / "facts.kicad_pcb")

    def read(self, name: str) -> str:
        return (self.scratch / name).read_text()

    def test_parts(self) -> None:
        board_facts.write_parts(self.board, {("U1", "1"): ("VDD", "power_in")}, self.scratch)
        parts = self.read("parts.txt")
        self.assertIn("U1  MCU", parts)
        self.assertIn("LCSC=C123  top (10.00, 10.00) rot 0", parts)
        self.assertRegex(parts, r"R1 .*no part number.*DNP")
        self.assertRegex(parts, r"\n\s+1  VDD\s+power_in\s+\+3V3\n")
        self.assertRegex(parts, r"\n\s+2  -\s+-\s+\(no net\)\n")

    def test_nets(self) -> None:
        board_facts.write_nets(self.board, self.scratch)
        nets = self.read("nets.txt")
        self.assertIn("USB_D+: 3 pads, routed mm F.Cu 23.0, track width 0.25-0.25, 0 vias", nets)
        self.assertIn("USB_D-: 3 pads, routed mm F.Cu 23.0", nets)
        self.assertIn("GND: 2 pads, routed mm none, track width -, 0 vias, zones B.Cu priority 0", nets)
        self.assertIn("    D1.1 J1.1 U1.3", nets)

    def test_decoupling(self) -> None:
        pins = {("U1", "1"): ("VDD", "power_in"), ("U1", "2"): ("GND", "power_in"), ("U1", "5"): ("VBUS", "power_in")}
        board_facts.write_decoupling(self.board, pins, self.scratch)
        lines = self.read("decoupling.txt").splitlines()[1:]
        self.assertIn("U1.1 VDD (+3V3): C1 100n at 3.0 mm", lines)
        self.assertIn("U1.5 VBUS (VBUS): no capacitor on this net", lines)
        self.assertFalse(any("GND" in line for line in lines))

    def test_pairs(self) -> None:
        board_facts.write_pairs(self.board, self.scratch)
        pairs = self.read("pairs.txt")
        self.assertIn("USB_D: USB_D+ / USB_D-", pairs)
        self.assertIn("J1 to U1: difference 4.0 mm", pairs)
        self.assertIn("USB_D+: 19.0 mm (F.Cu 19.0), 0 via(s); stubs: D1 4.0 mm", pairs)
        self.assertIn("USB_D-: 23.0 mm (F.Cu 23.0), 0 via(s); stubs: D1 not joined by tracks", pairs)

    def test_pin_names_from_the_netlist(self) -> None:
        board_path = self.scratch / "facts.kicad_pcb"
        board_path.with_suffix(".kicad_sch").write_text("")

        def export(command: list[str], **_) -> None:
            Path(command[command.index("-o") + 1]).write_text(NETLIST)

        with patch.object(board_facts, "run", export):
            pins = board_facts.schematic_pins(board_path)
        self.assertEqual(pins, {("U1", "1"): ("VDD", "power_in"), ("C1", "1"): ("", "passive"),
                                ("U1", "2"): ("GND", "power_in"), ("C1", "2"): ("", "passive")})

    def test_without_a_schematic(self) -> None:
        output = captured(lambda: self.assertEqual(board_facts.schematic_pins(self.scratch / "facts.kicad_pcb"), {}))
        self.assertIn("no schematic beside the board", output)

    def test_command_line(self) -> None:
        output = self.scratch / "facts"
        process = run([str(SCRIPTS / "run.sh"), "board_facts.py", str(self.scratch / "facts.kicad_pcb"), str(output)],
                      capture_output=True, text=True, env={**environ, "KICAD_PYTHON": executable})
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("no schematic beside the board", process.stdout)
        self.assertEqual(sorted(path.name for path in output.iterdir()),
                         ["decoupling.txt", "nets.txt", "pairs.txt", "parts.txt"])

    @needs_kicad_cli
    @needs_pdftoppm
    def test_layer_images(self) -> None:
        board_facts.write_images(self.board, self.scratch / "facts.kicad_pcb", self.scratch)
        for name in ("F_Cu.png", "B_Cu.png", "F_Silkscreen.png", "B_Silkscreen.png"):
            self.assertTrue((self.scratch / name).stat().st_size > 0, name)
