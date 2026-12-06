# Hardware review skill

A Claude Code skill that reviews a KiCad PCB / PCBA design and its JLCPCB order files before the board is ordered,
at one of three levels, plus a check of the fab's returned CAM files:

| Level | Question |
| :--- | :--- |
| `check` | Are the order files safe to upload? (DRC/ERC, files against the board, vias in pads, fab limits, parts and stock) |
| `review` (default) | Is the board built correctly? (pinouts, JLCPCB footprints against the placement file, ratings, current paths, sensing, decoupling, routing, default states, mechanical) |
| `audit` | Will the circuit work? (every IC against its datasheet, worst-case calculations, straps, power-up) |
| `production` | Did the fab make what was sent? |

## Install

As a Claude Code plugin, straight from this repository:

```sh
claude plugin marketplace add simonsben/hardware-review-skill
claude plugin install hardware-review@hardware-review-skill
```

(or `/plugin marketplace add simonsben/hardware-review-skill` and `/plugin install hardware-review@hardware-review-skill`
in a session). Or, from a clone, link the skill folder: `ln -s "$PWD/hardware-review" ~/.claude/skills/hardware-review`.

Needs KiCad 10 (its Python with `pcbnew`, and `kicad-cli`), `pdftoppm` for layer images, and optionally
`easyeda2kicad` (to fetch JLCPCB's footprints) and a local JLCPCB parts database.

## Tests

`tests/run.sh` runs the tests with KiCad's Python (found as `scripts/run.sh` finds it; set `KICAD_PYTHON` to choose).
They build small invented boards with `pcbnew`, so they need no board files; the `kicad-cli` and `pdftoppm` tests are
skipped when those are missing. `tests/test_skill_files.py` needs only Python and checks the files people install:
`python3 -m unittest tests/test_skill_files.py`.

CI (`.github/workflows/ci.yml`) runs on pull requests and on `main`, in three jobs:

- **Lint**: `ruff` (pinned in `requirements-lint.txt`) and `shellcheck`.
- **Skill and plugin files**: `tests/test_skill_files.py`, `claude plugin validate . --strict`, and an install of the
  plugin from the checkout, checking the files arrive and `run.sh` stays executable.
- **Tests**: the whole suite in the `kicad/kicad:10.0.8` image.

Actions, ruff and the KiCad image are pinned to exact versions. Dependabot raises monthly pull requests for new
actions and ruff releases; the KiCad image is bumped by hand (the tests job's `image` and its apt cache key).

## License

Copyright (C) 2026 simonsben

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
version. It is distributed WITHOUT ANY WARRANTY; see [LICENSE](LICENSE) for the full terms.
