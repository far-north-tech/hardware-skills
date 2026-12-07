# CLAUDE.md

This repo develops the `hardware-review` Claude Code skill: a pre-order review of KiCad boards for JLCPCB at three
levels (check, review, audit) plus a production-file check.

## Layout

- `hardware-review/SKILL.md`: levels, ground rules, setup, the check level, the report format, reviews.md.
- `hardware-review/references/`: `review.md`, `audit.md`, `production.md`, `reviews-file.md`, `jlcpcb.md`.
- `hardware-review/scripts/`: `run.sh` (finds KiCad's Python), `preflight.py` (check level), `board_facts.py`
  (netlist, nets, decoupling, pairs, images), `layout.py` (tracks, copper paths, planes under tracks, region
  images), `copper_graph.py` (a net's copper as a graph, for the two before), `assembly_fit.py` (placement file
  against JLCPCB's footprints).
  Python style: full-word names, type hints, `from X import Y` imports.
- `.claude-plugin/marketplace.json`: makes the repo a plugin marketplace of its own (`hardware-review-skill`), used by
  CI and to install from a clone. Users install from the organization's marketplace instead,
  `far-north-tech/claude-plugins` (`hardware-review@far-north-tech`), whose entry points at this repo's default branch
  and acts as the plugin's manifest: keep its `skills`, description, license and keywords in step with this file.
  Only tracked files are installed, and with their git modes: `run.sh` must stay committed executable.
- `tests/`: unittest tests of the scripts, run with `tests/run.sh` (KiCad's Python). They build small invented boards
  with pcbnew (`tests/boards.py`), never real ones. `tests/test_skill_files.py` checks the installed files (frontmatter,
  references and scripts named and present, marketplace entry, no board data tracked) with plain Python.
- `.github/workflows/ci.yml`: ruff and shellcheck, the skill-file tests, `claude plugin validate` and an install from
  the checkout, and the tests in the `kicad/kicad:10.0.8` container. Caches pip (ruff pinned in
  `requirements-lint.txt`), npm and apt downloads; the KiCad image is pulled each run. Actions, ruff and the image are
  pinned to exact versions: Dependabot bumps actions and ruff; the image is bumped by hand, in the
  tests job's `image` and its apt cache key.
  The repository uses SHA-256 object names, so `actions/checkout` must be v6.0.3 or later.
  Checkout runs with `persist-credentials: false`: no step pushes. KiCad 10 is required
  (preflight uses its `kicad-cli` options and via properties).

## Keep board data out of this repo

No board files, test cases built from real boards, project names or findings from them go in this repo; examples
in the skill are invented. Test cases and eval results sit in the working tree but are gitignored (`evals/`,
`*-workspace/`): never commit them or copy anything from them into the skill.

## Workflow

Built with `anthropic-skills:skill-creator`. Test runs: a with-skill and a no-skill run per case, graded against
the case's graders, aggregated with skill-creator's `scripts.aggregate_benchmark` and reviewed in its
`eval-viewer/generate_review.py`. Don't link the skill into `~/.claude/skills` while baseline runs are going, or
they can pick it up.

Where eval files live (both gitignored):

- `evals/<case>/`: one folder per test case: `case.yaml` (expected outcome), `prompt.md`, `graders/*.md`, and
  `place-files.sh`, which builds the case's project copy from a commit of the board's own repo.
- `hardware-review-workspace/`: run history. `shared/` holds inputs common to runs (`jlc_footprints_nt`, JLCPCB's
  footprints for the test boards). `iteration-N/` is one round: `<case>/{with,without}_skill/` (project copy,
  `outputs/`, `grading.json`, `timing.json`), `prompts/` (the exact run prompts), `grades.py`, `runs/` (the
  aggregator's layout, symlinks), `benchmark.json`/`.md` and `review.html`. `HISTORY.md` logs each round:
  skill commit, results, and grader changes that make rounds not directly comparable. `BACKLOG.md` lists
  suggested skill changes from past rounds, with their evidence: check it before changing the skill.

Start a new round as the next `iteration-N`, reusing the previous round's `prompts/` with paths updated; save
each run's tokens and duration from its task notification into `timing.json` straight away. Add the round to
`HISTORY.md` when it is graded.

Run the eval runs one at a time, never in parallel: concurrent runs (each loading KiCad and the board) run the
machine out of memory and crash the session. That includes the with-skill and no-skill runs of a case, and
subagents: start the next run only after the previous one has finished.
