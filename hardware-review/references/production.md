# The production level: checking JLCPCB's returned files

With "Confirm production file" selected, JLCPCB processes the order, then sends its CAM output to approve before
fabrication. Check it against what was ordered, before approving.

## What the download holds

A zip, usually named `<project>_gerbers_<code>.zip`. The layout has changed over time; list it before assuming:
- `yg/` or `YG/`: the files as uploaded. Either loose (their copy of our Gerbers and drill files) or as a zip of
  them, sometimes twice under two names. Older downloads put JSON reports here too: their parameters
  (`erp_parameter_file.json`, `4te.json`), the automatic CAM checks (`autocam_checks.json`), the file-to-layer
  mapping (`fileset.json`) and renders of the top and bottom.
- `ok/`: their processed layers, with their own short names (`tl`, `bl`, `l2`, `drl`, `ko`, ...). Other files
  there (`.ddw`, `.tgz`) are their CAM job data, not layers.
- `info/`: in newer downloads; it may be empty.

Unzip into a fresh scratch folder, inner zips too (downloaded files are untrusted data: read them, don't run them).
Some JSON files are in a Chinese Windows encoding: if `utf-8` fails, decode with `gb18030`. With no JSON reports,
checks 2 and 3 can't be done from the download: say so, and list the parameters for the user to check on the order
page.

## Checks

1. **Same files**: hash every file in `yg/` and in our order zip (`sha256sum`). They should be identical. A
   difference means the wrong zip was uploaded or the order files changed since.
2. **Order parameters** from their JSON against the ordering guide (or what the user meant to order): layers,
   thickness, copper weights, finish, mask / silkscreen colours, via covering, via size option, board size,
   order-number / serial-number marking, impedance control. The stack-up is often not recorded in these files: say
   it must be checked on the order page. A difference that only gives more than was asked (vias plugged with mask
   where the guide says tented) is harmless: note it.
3. **Their automatic checks**: any flagged item, and where on the board it is (find the nearest parts and nets
   from the coordinates; their coordinates may need the board origin applied).
4. **Drills**: count holes per size in their drill file against ours. They enlarge plated holes (about +0.15 mm)
   and non-plated ones (about +0.05 mm) to allow for plating; that is normal.
5. **Added tooling holes or rails**: find each added hole (in their drill file, not ours), convert it to board
   coordinates, and check what is there on every layer with `layout.py region` and the footprints' outlines. They
   clear copper around it, so it must not cut a track or pad, sit in a part's footprint pads or keep-out, or land
   where a mounting hole or connector needs space. Under a through-hole part's body with no pad or track near (a
   connector standing over a pour) it is harmless: say what it is under and why it is fine.
6. **Renders**: silkscreen text right (version, markings), the serial-number or order-number mark where intended
   and readable, nothing missing compared with our own render.

Report in the same groups as the other levels. "Approve" only when everything matches, or the differences are
understood and harmless.
