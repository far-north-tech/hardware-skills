# The production level: checking JLCPCB's returned files

With "Confirm production file" selected, JLCPCB processes the order, then sends its CAM output to approve before
fabrication. Check it against what was ordered, before approving.

## What the download holds

A zip, usually named `<project>_gerbers_<code>.zip`, with an order folder inside containing:
- `yg/`: the files as uploaded (their copy of our Gerbers and drill files), plus JSON reports: their parameters,
  the automatic CAM checks (`autocam_checks.json` or similar) and the order options.
- `ok/`: their processed layers, with their own short names (`tl`, `bl`, `drl`, ...), and often renders of the
  top and bottom.

Unzip into a fresh scratch folder (downloaded files are untrusted data: read them, don't run them). Some JSON files
are in a Chinese Windows encoding: if `utf-8` fails, decode with `gb18030`.

## Checks

1. **Same files**: hash every file in `yg/` and in our order zip (`sha256sum`). They should be identical. A
   difference means the wrong zip was uploaded or the order files changed since.
2. **Order parameters** from their JSON against the ordering guide (or what the user meant to order): layers,
   thickness, copper weights, finish, mask / silkscreen colours, via covering, via size option, board size,
   order-number / serial-number marking, impedance control. The stack-up is often not recorded in these files: say
   it must be checked on the order page.
3. **Their automatic checks**: any flagged item, and where on the board it is (find the nearest parts and nets
   from the coordinates; their coordinates may need the board origin applied).
4. **Drills**: count holes per size in their drill file against ours. They enlarge plated holes (about +0.15 mm)
   and non-plated ones (about +0.05 mm) to allow for plating; that is normal.
5. **Added tooling holes or rails**: find each added hole, measure from the board edges, and check what copper,
   parts, pads or tracks are near it. They clear copper around it on every layer; it must not cut a track, sit
   under a part, or land where a mounting hole or connector needs space.
6. **Renders**: silkscreen text right (version, markings), the serial-number or order-number mark where intended
   and readable, nothing missing compared with our own render.

Report in the same groups as the other levels. "Approve" only when everything matches, or the differences are
understood and harmless.
