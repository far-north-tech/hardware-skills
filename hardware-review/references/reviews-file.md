# reviews.md

One file beside each board's KiCad files, newest entry first. It records what each `review` and `audit` checked
and found, so the next review knows what changed and what the user already decided.

## Entry format

The example is invented; follow its shape.

```markdown
# Design reviews: <board name>

## 1.2.0, audit, 2026-03-14 (commit a1b2c3d, uncommitted changes to the PCB)

**Verdict:** one finding to fix before ordering (1); the rest decided or for bring-up.

| # | Finding | Group | Outcome |
| :- | :- | :- | :- |
| 1 | U3 (buck regulator): feedback divider gives 3.6 V, not 3.3 V (R7 should be 22.1k for 3.3 V per datasheet eq. 1) | Fix before ordering | Fixed in d4e5f6a |
| 2 | C14 is 6.3 V on the 5 V rail (5.5 V worst case on USB) | Your decision | Accepted 2026-03-14: 10 V part is Extended (+$3), derating judged fine |
| 3 | No discharge on the switched output: off-times under ~1 s may not reset a device | Check at bring-up | Open |

**Checked:** ERC/DRC and order files (preflight); placement against JLCPCB footprints (all 64 parts); pinouts of
U1-U6, J1-J3 against datasheets (U1 rev C, U3 rev F, ...); ratings; power path; decoupling; USB pair; reset states;
datasheets read in full for U1-U6 (reference circuits, straps, limits); clock; power tree; logic levels.
**Not checked:** live stock; JLCPCB placement preview; U5 errata (none published).
```

- **Header line**: board version, level, date, the commit reviewed, and whether board files had uncommitted changes.
- **Finding**: specific enough to recognise later: references, pins, values, evidence.
- **Outcome**: `Open`, `Fixed in <commit>`, `Accepted <date>: <the user's reason>`, or `Not a fault: <why>`. Only
  the user accepts a finding; record their reason in their words.
- **Checked / Not checked**: what this level covered and how, so a later reader knows what the entry vouches for.

## Using earlier entries

- **What changed**: `git diff <recorded commit> -- <board files>` and the changelog show what moved since. A
  `review` gives changed areas and everything connected to them the closest look, but still runs every check: a
  change in one place breaks things elsewhere (a re-route around a new part, a pour that lost a piece).
- **Decisions**: an `Accepted` finding is listed briefly under "Checked, no change needed" with its date, not raised
  as new, unless the parts, values or layout behind it changed. Then raise it again and say what changed.
- **Open findings** from earlier entries: check whether each is still there, and carry it forward.
- **Earlier passes are not evidence.** "Checked" in an old entry says what someone looked at, not that it was
  right. An `audit` checks everything again from the datasheets. A `review` re-runs its checks rather than citing
  old results.

When findings are fixed later in the same session, update their outcome in the entry rather than adding a new one.
