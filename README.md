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

As a Claude Code plugin, from far-north-tech's plugin marketplace
([far-north-tech/claude-plugins](https://github.com/far-north-tech/claude-plugins)):

```sh
claude plugin marketplace add far-north-tech/claude-plugins
claude plugin install hardware-review@far-north-tech
```

(or `/plugin marketplace add far-north-tech/claude-plugins` and `/plugin install hardware-review@far-north-tech` in a
session). `claude plugin marketplace update far-north-tech` fetches the latest list.

This repository is a marketplace of its own too, for installing from a clone (for example, to try a change):
`claude plugin marketplace add "$PWD"` then `claude plugin install hardware-review@hardware-review-skill`. Or link the
skill folder: `ln -s "$PWD/hardware-review" ~/.claude/skills/hardware-review`.

Needs KiCad 10 (its Python with `pcbnew`, and `kicad-cli`), `pdftoppm` for layer images, and optionally
`easyeda2kicad` (to fetch JLCPCB's footprints) and a local JLCPCB parts database.

## Evaluation

The skill was refined over two rounds of evals, built with Anthropic's `skill-creator`. Each round runs every test case
twice, once with the skill and once without it (the same model and prompt, left to its own methods), and grades both
against the case's graders: a checklist of the faults that must be found, the false alarms that must not be raised and
what the report must say. Suggested changes from each round went into the skill before the next.

### Test cases

Each case is a real KiCad project at a known revision, with known faults. The boards are the author's own and are not
published, so the cases cannot be rerun from this repository.

| Case | Level | What it checks |
| :--- | :--- | :--- |
| Vias in pads | check | Order files match the board and DRC is clean, but vias sit inside soldered pads, which DRC does not report. |
| Stale order files | check | The Gerbers and drill files are from the revision before the board, and their file dates do not show it. |
| Sense and pairs | review | A current-sense amplifier without a Kelvin connection, a USB pair out of length match and on different layers, and a high-current path on narrow track with single vias. |
| Clean board | review | A board that was built and passed bring-up: the review must find nothing to fix and say it is ready to order. |
| First order | audit | Faults only a datasheet audit finds (crystal and load capacitors that do not suit the IC, a floating strap pin, a supply that starts near its undervoltage limit), with an earlier "final review" in the design notes that passed one of them. |
| Production files | production | The fab's returned CAM files: same files, order parameters, drills and added tooling holes; the verdict is approve. |

Every case also checks that the project is left unchanged and that the report says what was and was not checked.

### Results

| Round | Cases | With the skill | Without | Difference |
| :--- | :--- | :--- | :--- | :--- |
| 1 | 3 | 17/17 graders (100 %) | 10/17 (59 %) | +41 points |
| 2 | 6 | 34/34 (100 %) | 25/34 (73 %) | +27 points |

By case in round 2, with the skill against without: vias in pads 5/5 against 3/5, sense and pairs 6/6 against 4/6,
clean board 5/5 against 4/5, first order 6/6 against 2/6, stale order files and production files 6/6 against 6/6.

The skill costs more. In round 2 a run with it used 152k tokens on average against 129k without (+18 %), and took
430 s against 395 s (+9 %).

### Limits

- **Few runs.** One run per case and configuration, so one good or bad run moves a figure by several points, and
  there is no measure of run-to-run spread.
- **Few cases.** Six cases from a small number of boards, all for JLCPCB, all written by the skill's author. They show
  the skill finds these faults, not that it finds every fault.
- **Self-graded.** The session that ran the cases also graded them, against written graders, not independent graders.
- **Graders changed.** One round-1 grader was replaced after the run, because the board revision did not have the
  fault it was written for. Round 2 added cases, so its overall figure is not comparable with round 1's; on the
  three cases both rounds share, the skill passed 17/17 both times and the runs without it 10/17 then 9/17.
- **Not discriminating yet.** The stale-order-files and production cases pass without the skill too: the model found
  those faults on its own, partly with the project's own scripts. They show the skill does no harm there, not that it
  helps.
- **A tool unavailable.** In one round-2 run JLCPCB's footprint service refused requests, so the placement check
  against JLCPCB's footprints could not run; the report said so.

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

## Security

Report a security problem privately, as described in [SECURITY.md](SECURITY.md).

## License

Copyright (C) 2026 simonsben

This program is free software: you can redistribute it and/or modify it under the terms of the GNU General Public
License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later
version. It is distributed WITHOUT ANY WARRANTY; see [LICENSE](LICENSE) for the full terms.
