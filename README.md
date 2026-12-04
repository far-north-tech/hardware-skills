# Hardware review skill

A Claude Code skill that reviews a KiCad PCB / PCBA design and its JLCPCB order files before the board is ordered,
at one of three levels, plus a check of the fab's returned CAM files:

| Level | Question |
| :--- | :--- |
| `check` | Are the order files safe to upload? (DRC/ERC, files against the board, vias in pads, fab limits, parts and stock) |
| `review` (default) | Is the board built correctly? (pinouts, JLCPCB footprints against the placement file, ratings, current paths, sensing, decoupling, routing, default states, mechanical) |
| `audit` | Will the circuit work? (every IC against its datasheet, worst-case calculations, straps, power-up) |
| `production` | Did the fab make what was sent? |

Install by linking the skill folder: `ln -s "$PWD/hardware-review" ~/.claude/skills/hardware-review`.

Needs KiCad 8 or later (its Python with `pcbnew`, and `kicad-cli`), `pdftoppm` for layer images, and optionally
`easyeda2kicad` (to fetch JLCPCB's footprints) and a local JLCPCB parts database.
