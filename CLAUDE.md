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
