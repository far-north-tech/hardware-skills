from os import environ
from struct import unpack
from subprocess import run
from sys import executable

from support import SCRIPTS, ScratchTestCase, captured, needs_kicad_cli, needs_pdftoppm

import layout
from boards import Builder
from pcbnew import B_Cu


class LayoutTest(ScratchTestCase):
    """A supply from J1 to U1: a wide front track, a via, a narrow back track and a via into U1's pad. A signal on the
    front over a back ground pour with a 5 mm gap in it, another wholly over the pour, and two pads left unrouted."""

    def setUp(self) -> None:
        super().setUp()
        builder = Builder()
        builder.footprint("J1", 5, 5, [(1, 0, 0, "PWR")], drill=1.0)
        builder.footprint("U1", 25, 5, [(1, 0, 0, "PWR", 1.5, 1.5)])
        builder.footprint("R1", 5, 20, [(1, 0, 0, "SIG")])
        builder.footprint("R2", 35, 20, [(1, 0, 0, "SIG")])
        builder.track("PWR", (5, 5), (15, 5), width=1.0)
        builder.via("PWR", 15, 5)
        builder.track("PWR", (15, 5), (25, 5), B_Cu, width=0.5)
        builder.via("PWR", 25, 5)
        builder.track("SIG", (5, 20), (35, 20))
        builder.footprint("R3", 3, 25, [(1, 0, 0, "SIG2")])
        builder.footprint("R4", 15, 25, [(1, 0, 0, "SIG2")])
        builder.track("SIG2", (3, 25), (15, 25))
        builder.footprint("R5", 30, 26, [(1, 0, 0, "SIG3")])
        builder.footprint("R6", 36, 26, [(1, 0, 0, "SIG3")])
        builder.zone("GND", B_Cu, [(0, 12), (20, 12), (20, 28), (0, 28)])
        builder.zone("GND", B_Cu, [(25, 12), (40, 12), (40, 28), (25, 28)])
        self.board_path = self.scratch / "layout.kicad_pcb"
        builder.save(self.board_path)
        self.board = layout.load(self.board_path)

    def test_tracks(self) -> None:
        output = captured(layout.tracks, self.board, ["PWR", "NOPE"])
        self.assertIn("track F.Cu (5.00, 5.00) to (15.00, 5.00) width 1.000 length 10.00", output)
        self.assertIn("track B.Cu (15.00, 5.00) to (25.00, 5.00) width 0.500 length 10.00", output)
        self.assertIn("via (15.00, 5.00) hole 0.30 diameter 0.60 F.Cu-B.Cu", output)
        self.assertIn("NOPE: no tracks or vias", output)

    def test_path(self) -> None:
        output = captured(layout.path, self.board, "PWR", "J1", "U1.1")
        self.assertIn("PWR: J1.1 to U1.1, 20.0 mm of track", output)
        self.assertIn("1 via(s) in parallel between a track on F.Cu and a track on B.Cu", output)
        self.assertIn("1 via(s) in parallel between a track on B.Cu and U1.1", output)
        self.assertIn("narrowest track: 0.500 mm on B.Cu at (15.00, 5.00)", output)
        self.assertIn("fewest vias at one layer change: 1", output)

    def test_path_to_a_missing_pad(self) -> None:
        output = captured(layout.path, self.board, "PWR", "J1", "U9")
        self.assertIn("no pad U9 on PWR; pads on it: J1.1 U1.1", output)

    def test_path_not_joined(self) -> None:
        output = captured(layout.path, self.board, "SIG3", "R5", "R6")
        self.assertIn("R5 and R6 are not joined by tracks, vias or pours on SIG3", output)

    def test_gap_in_the_plane(self) -> None:
        output = captured(layout.planes, self.board, ["SIG"], 0.2)
        self.assertIn("SIG: 1 track(s)", output)
        self.assertIn("F.Cu track (5.00, 20.00) to (35.00, 20.00), under it on B.Cu:", output)
        self.assertRegex(output, r"GND \(5\.00, 20\.00\)-\(\d+\.\d+, 20\.00\) \(\d+\.\d+ mm\); NO POUR")
        gap = output.split("NO POUR ")[1].split(";")[0]
        self.assertRegex(gap, r"\(4\.\d\d mm\)|\(5\.\d\d mm\)")

    def test_no_gap_reported_over_a_whole_plane(self) -> None:
        output = captured(layout.planes, self.board, ["SIG2"], 0.2)
        self.assertEqual(output, "SIG2: 1 track(s)\n")

    def test_command_line(self) -> None:
        process = run([str(SCRIPTS / "run.sh"), "layout.py", "tracks", str(self.board_path), "SIG"],
                      capture_output=True, text=True, env={**environ, "KICAD_PYTHON": executable})
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("track F.Cu (5.00, 20.00) to (35.00, 20.00)", process.stdout)

    @needs_kicad_cli
    @needs_pdftoppm
    def test_region_image(self) -> None:
        image = self.scratch / "region.png"
        output = captured(layout.region, self.board_path, "F.Cu,Edge.Cuts", [0, 0, 20, 10], image, 254)
        self.assertIn("10.0 pixels per mm", output)
        width, height = unpack(">II", image.read_bytes()[16:24])
        self.assertEqual((width, height), (200, 100))
