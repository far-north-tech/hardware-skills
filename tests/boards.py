"""Small invented boards for the tests, built with pcbnew's own API and saved as real .kicad_pcb files.

Nothing here comes from a real design: each test builds just the copper it needs, in board millimetres (y down).
"""

from pathlib import Path

from pcbnew import (BOARD, EDA_ANGLE, FOOTPRINT, NETINFO_ITEM, PAD, PAD_ATTRIB_PTH, PAD_ATTRIB_SMD,
                    PAD_SHAPE_CIRCLE, PAD_SHAPE_RECTANGLE, PCB_SHAPE, PCB_TRACK, PCB_VIA, SHAPE_T_SEGMENT, VECTOR2I,
                    ZONE, ZONE_FILLER, B_Cu, Edge_Cuts, F_Cu, FromMM, LoadBoard, SaveBoard)


def point(x: float, y: float) -> VECTOR2I:
    return VECTOR2I(FromMM(x), FromMM(y))


class Builder:
    """A board under construction. Pads are (number, x offset, y offset, net) or with width and height after the net;
    SMD pads unless a drill is given."""

    def __init__(self, width: float = 40.0, height: float = 30.0):
        self.board = BOARD()
        self.nets: dict[str, NETINFO_ITEM] = {}
        if width and height:
            corners = [(0, 0), (width, 0), (width, height), (0, height)]
            for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
                edge = PCB_SHAPE(self.board, SHAPE_T_SEGMENT)
                edge.SetLayer(Edge_Cuts)
                edge.SetStart(point(x1, y1))
                edge.SetEnd(point(x2, y2))
                edge.SetWidth(FromMM(0.1))
                self.board.Add(edge)

    def net(self, name: str) -> NETINFO_ITEM:
        if name not in self.nets:
            self.nets[name] = NETINFO_ITEM(self.board, name)
            self.board.Add(self.nets[name])
        return self.nets[name]

    def footprint(self, reference: str, x: float, y: float, pads: list[tuple], value: str = "",
                  fields: dict[str, str] | None = None, rotation: float = 0.0, bottom: bool = False,
                  drill: float = 0.0, library_id: str = "") -> FOOTPRINT:
        footprint = FOOTPRINT(self.board)
        footprint.SetReference(reference)
        footprint.SetValue(value or reference)
        if library_id:
            footprint.SetFPIDAsString(library_id)
        for name, text in (fields or {}).items():
            footprint.SetField(name, text)
        footprint.SetPosition(point(x, y))
        for number, dx, dy, net, *size in pads:
            width, height = size or ((drill + 0.6, drill + 0.6) if drill else (0.8, 0.8))
            pad = PAD(footprint)
            pad.SetNumber(str(number))
            if drill:
                pad.SetAttribute(PAD_ATTRIB_PTH)
                pad.SetShape(F_Cu, PAD_SHAPE_CIRCLE)
                pad.SetDrillSize(point(drill, drill))
                pad.SetLayerSet(PAD.PTHMask())
            else:
                pad.SetAttribute(PAD_ATTRIB_SMD)
                pad.SetShape(F_Cu, PAD_SHAPE_RECTANGLE)
                pad.SetLayerSet(PAD.SMDMask())
            pad.SetSize(F_Cu, point(width, height))
            pad.SetPosition(point(x + dx, y + dy))
            if net:
                pad.SetNet(self.net(net))
            footprint.Add(pad)
        if rotation:
            footprint.SetOrientation(EDA_ANGLE(rotation))
        self.board.Add(footprint)
        if bottom:
            footprint.Flip(footprint.GetPosition(), False)
        return footprint

    def track(self, net: str, start: tuple[float, float], end: tuple[float, float], layer: int = F_Cu,
              width: float = 0.25) -> PCB_TRACK:
        track = PCB_TRACK(self.board)
        track.SetStart(point(*start))
        track.SetEnd(point(*end))
        track.SetLayer(layer)
        track.SetWidth(FromMM(width))
        track.SetNet(self.net(net))
        self.board.Add(track)
        return track

    def route(self, net: str, points: list[tuple[float, float]], layer: int = F_Cu, width: float = 0.25) -> None:
        for start, end in zip(points, points[1:]):
            self.track(net, start, end, layer, width)

    def via(self, net: str, x: float, y: float, drill: float = 0.3, diameter: float = 0.6) -> PCB_VIA:
        via = PCB_VIA(self.board)
        via.SetPosition(point(x, y))
        via.SetLayerPair(F_Cu, B_Cu)
        via.SetDrill(FromMM(drill))
        via.SetWidth(F_Cu, FromMM(diameter))
        via.SetNet(self.net(net))
        self.board.Add(via)
        return via

    def zone(self, net: str, layer: int, corners: list[tuple[float, float]]) -> ZONE:
        zone = ZONE(self.board)
        zone.SetLayer(layer)
        zone.SetNet(self.net(net))
        outline = zone.Outline()
        outline.NewOutline()
        for x, y in corners:
            outline.Append(FromMM(x), FromMM(y))
        self.board.Add(zone)
        return zone

    def save(self, path: Path, fill: bool = False) -> BOARD:
        """Save and load back, as the scripts would read it. With fill, the pours are filled and saved filled (on the
        loaded board: filling one built in memory crashes KiCad 9)."""
        SaveBoard(str(path), self.board)
        board = LoadBoard(str(path))
        if fill:
            ZONE_FILLER(board).Fill(board.Zones())
            SaveBoard(str(path), board)
        return board
