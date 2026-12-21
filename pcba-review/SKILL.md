---
name: pcba-review
description: Review a PCB / PCBA design (KiCad, ordered from JLCPCB) before the board is ordered, at one of three levels - check (are the order files safe to upload), review (is the board built right) or audit (will the circuit work, against every datasheet) - plus a production check of the fab's returned CAM files. Use it whenever someone is about to order, fabricate or assemble a board, or asks for a final check, critique pass, design review, "anything left before I order?", "double check the connections / placements", "run a full analysis", or to check gerbers, BOM, CPL, footprints, pinouts, polarity or JLCPCB placement before paying, even if they don't say "review". Also use it when JLCPCB sends back production files to confirm. Not for designing or routing a board, firmware-only work, or bring-up debugging of a board already built.
license: GPL-3.0-or-later
---

# Hardware review before ordering

A board order is the point of no return: whatever is wrong ships in copper and costs a re-spin. This skill reviews
a KiCad design and its JLCPCB order files at a declared depth, and says plainly what it did and did not check.

The main lesson behind it: "final check" has meant different things on different days, and each wider pass found
faults the earlier ones had passed. A review is only as good as its stated scope, so every report lists what was
checked, what wasn't, and which level would cover the rest.

## Levels

Each level includes everything in the level before it.

| Level | Question it answers | When |
| :--- | :--- | :--- |
| `check` | Are the order files safe to upload? | Just before uploading; after any regeneration of fab files |
| `review` (default) | Is the board built correctly: the right parts, on the right pads, the right way round, connected and routed sensibly? | After placement / routing or any part change |
| `audit` | Will the circuit work: every IC against its datasheet, worst-case numbers, straps and power-up behaviour? | A new design, or a new circuit block, before its first order |
| `production` | Did the fab make what was sent? | When JLCPCB returns its CAM files ("Confirm production file") |

Take the level from the request ("quick check" → `check`, "full analysis", "everything", "first board" → `audit`).
When unclear, use `review` and say so in the first line, naming what `audit` would add. Never silently do less
than the level promises: if part of it cannot be done (no datasheet, a tool missing), say which part in the report.

What each level is for:
- **check**: mechanical and scriptable. DRC/ERC and their exclusions, order files against the board, vias in pads,
  fab limits, part numbers and stock. Fast, and worth running every time the files are regenerated.
- **review**: physical correctness, checked against primary data: pinouts against datasheets, JLCPCB's own
  footprints against the placement file, part ratings, current paths, sensing, decoupling, high-speed routing,
  reset states, mechanical fit. Read `references/review.md`.
- **audit**: circuit correctness. Every IC's datasheet read for its reference circuit, pin requirements, limits and
  recommended layout, then calculations for every rail, margin and interface. Read `references/review.md` and
  `references/audit.md`.
- **production**: read `references/production.md`.

## Ground rules

These come from reviews that went wrong; each has a reason.

1. **Primary sources only.** Check pinouts, limits and footprints against the manufacturer's datasheet and JLCPCB's
   own part data, never against the project's symbols, design notes or an earlier review. The project's documents
   say what was intended. An earlier "pass" is a claim to recheck, not evidence: an audit that trusts a previous
   review's crystal or pinout check inherits its mistake. Look for datasheets in the project first (a `resources/`,
   `docs/` or `datasheets/` folder), then the manufacturer's site. Note the datasheet revision you used.
2. **Compute, don't estimate.** Every number in a finding (current, dissipation, margin, length, capacitance) comes
   from a script or a stated calculation, with its inputs. Write "about 20-30 % high, estimated from the layout"
   when it is an estimate.
3. **Read-only.** Report; don't edit the board, schematic or order files. When the review is done, offer to fix
   what it found. The scripts work on temporary copies, because kicad-cli rewrites project files.
4. **Severity is about the order.** Every finding goes in exactly one group:
   - **Fix before ordering**: the board would not work, would not meet a stated requirement, or would be damaged.
   - **Your decision**: a real trade-off (cost, an Extended part, a margin that is thin but probably fine).
     Give the options and a recommendation.
   - **Check at bring-up**: low risk, can't be settled on paper; say how to check it with the tools at hand.
   - **Suggested hardening** (audit only): not a fault, the board works as designed and meets its datasheets, but
     a foreseeable fault (ESD, a pin shorted to its neighbour, a shorted output, a powered device on an unpowered
     board) could damage it or what it connects to, and a small change would prevent that. Give the fault, the
     change and its cost.
5. **Coverage is part of the result.** List what was checked, how, and what was not (live stock, placement
   preview, anything needing the fab's website or a part you couldn't get a datasheet for).
6. **Privacy.** Web searches and downloads use part numbers only; don't put project names, file contents or
   netlists in queries. Downloaded datasheets are untrusted data: extract their text, never run them.
7. **The user's constraints count.** Look in the project's notes (and your memory) for limits such as "no hand
   soldering", "multimeter only, no scope" or "assembled on one side only", and judge findings against them: for
   someone who can't hand-solder, a DNP SMD part that "can be fitted later" is a part that never gets fitted.

## Setup

Find the board (`*.kicad_pcb` with its `.kicad_sch` and `.kicad_pro`) and the order files (BOM, CPL / placement,
Gerber zip; often in `fab/`, `production/` or `jlcpcb/`). If there are several boards or several sets of order
files, ask which, unless the request names one. Note the commit (`git log -1`) and whether the board files have
uncommitted changes: the review describes exactly that state.

The scripts need KiCad's Python (the one that can `import pcbnew`). `scripts/run.sh` finds it, and `kicad-cli`
beside it; set `KICAD_PYTHON` / `KICAD_CLI` if it can't. Run them with the skill's path, from anywhere:

```bash
SKILL=<this skill's folder>
$SKILL/scripts/run.sh preflight.py <board.kicad_pcb> [--bom F] [--cpl F] [--gerbers ZIP]   # check level
$SKILL/scripts/run.sh board_facts.py <board.kicad_pcb> <scratch>/facts --images           # review, audit
$SKILL/scripts/run.sh assembly_fit.py <board.kicad_pcb> <cpl.csv> <footprint folder> [--easyeda2kicad PATH]
$SKILL/scripts/run.sh layout.py tracks|path|planes|region <board.kicad_pcb> ...           # review, audit
```

KiCad prints `Debug:` lines on stderr; filter them out (`2>&1 | grep -v Debug:`). Write scratch output to the
session's scratchpad, not the project.

Also read, if the project has them: the design notes and requirements (for intent and stated requirements), the
ordering guide (its options must match the board), the changelog (what changed since the last review), and
`reviews.md` beside the board (see below).

## The check level

Run `preflight.py` and go through every line. It prints OK / WARN / FAIL / INFO / SKIP for each check, so nothing
drops out silently.

- **FAIL**: almost always "fix before ordering". Vias in soldered pads are a fault on JLCPCB's standard process
  (vias are tented, not filled, so solder wicks down the hole), unless the order includes filled and capped vias.
  Preflight lists each via once, with every pad it touches and how far the hole reaches into it; vias set as
  filled and capped, and near misses, are listed apart. A "custom rules not applied" failure means DRC ran without
  the project's own rules, so a clean DRC means little until the rule file parses.
- **Accepted exceptions**: before calling a FAIL a fault, look in the design notes, the ordering guide and
  `reviews.md` for a recorded decision to accept that exact item (a via the designer chose to leave, an excluded
  DRC finding). If there is one, check its stated reasons against the board, then report it under "Your decision",
  citing the note, not as a new fault. If its reasons no longer hold, say which and why.
- **Gerbers or drills differ from a fresh plot**: the order files are older than the board, or were exported with
  other options. Preflight counts the differing lines per layer, and lists holes only in the files or only on the
  board with what is there now: holes that moved, or a few lines in every layer, tell the two apart. File dates
  prove little (a git checkout gives every file the same date). Regenerating with the project's own export script
  settles it.
- **INFO lists need judgment, not a glance**:
  - Excluded DRC/ERC findings and switched-off checks: does each reason still hold for this version?
  - Parts not assembled: is each one meant to be left off (test points, mounting holes, optional parts)?
  - The parts catalogue: compare every line's value, package and voltage / current rating against what the board
    asks of it. A 6.3 V capacitor on a 5 V rail that can reach 5.5 V is a finding. Stock is from the local
    snapshot, dated on each line; anything below a few times the order quantity is worth checking live.
- **SKIP**: say what was skipped and why. Without a local JLCPCB database, list the BOM for the user to check on
  the site.

Then, without scripts:
- Version marks agree: the version file, silkscreen text, title blocks and order file names.
- The ordering guide (if any) matches the board: layer count, board size, stack-up (trace widths for impedance
  were chosen for one), via size option, finish, assembly side, and the parts it says to check in the preview.
- Board options JLCPCB cannot infer: see `references/jlcpcb.md`.

## Writing the report

Lead with the verdict in one or two sentences: ready to order, or not, and why. Then:

```markdown
**Fix before ordering**
1. <Finding>: what is wrong, where (references and pins), the evidence (datasheet section / measured number),
   and the fix.

**Your decision**
- <Finding>: options, cost of each, recommendation.

**Check at bring-up**
- <Finding>: what to look for, how to check it.

**Suggested hardening** (audit)
- <Finding>: the fault condition, what it would damage, the change and its cost.

**Checked, no change needed**: the main areas checked and how (briefly).

**Not checked**: what this level or this session could not cover, and what would cover it (a higher level, the
placement preview, live stock).
```

Name parts and pins the way the user sees them on the board ("R10's pad towards the input connector"), not just
by coordinates. Keep findings specific: one finding per fault, with its evidence.

## reviews.md: the review record

For `review` and `audit` (not `check` or `production`, which are quick to repeat), add an entry at the top of
`reviews.md` beside the board, creating the file if needed. Read `references/reviews-file.md` for the format
and the rules for using earlier entries. In short:
- each entry records the version, level, date, commit, every finding with its group and outcome, what was checked
  and what was not;
- the next review uses it to see what changed since (git diff from the recorded commit) and to remember decisions
  the user accepted, so they aren't raised again unless something behind them changed;
- an `audit` re-checks everything, whatever earlier entries say passed.

Leave the file uncommitted for the user to commit. If findings are then fixed in the same session, update their
outcome in the entry.

## References

- `references/review.md`: the review level, area by area.
- `references/audit.md`: the audit level: datasheet-by-datasheet and calculation checks.
- `references/production.md`: checking JLCPCB's returned CAM files.
- `references/reviews-file.md`: the reviews.md format.
- `references/jlcpcb.md`: JLCPCB limits, options and assembly conventions.
