# JLCPCB: limits, options and assembly conventions

Figures from JLCPCB's capability pages (pcb-capabilities and pcb-assembly-capabilities), read 2026-12-02. They
change: when a finding depends on a limit, say it is from that date, or check the live page.

## PCB limits (FR-4, 1 oz outer)

| Item | Limit |
| :--- | :--- |
| Track / space | 0.10 / 0.10 mm on 1-2 layers; 0.09 / 0.09 mm multilayer |
| Via hole / diameter | 0.15 / 0.25 mm minimum; 0.2 mm hole preferred; diameter at least hole + 0.1 mm (0.15 preferred) |
| Via size cost | 0.1-0.15 mm holes, and 0.2-0.25 mm holes with diameter under 0.45 mm, cost extra (choose the matching via option). A 0.3 mm hole with a 0.4-0.45 mm pad is the free default |
| Annular ring | multilayer 0.15 mm absolute, 0.2 mm recommended; 2-layer 0.18 / 0.25 mm |
| Hole to hole | 0.2 mm via to via; 0.45 mm between plated pad holes |
| Via hole to track | 0.2 mm; plated pad hole to track 0.28 mm (0.35 recommended) |
| Copper to edge | 0.2 mm routed edge; 0.4 mm V-cut |
| Solder mask bridge | 0.10 mm (green and most colours), 0.13 mm (black, white) |
| Silkscreen | line 0.15 mm, text height 1.0 mm, 0.15 mm from pads |
| Non-plated hole | 0.5 mm minimum |

**Vias in pads**: on standard boards vias are tented or plugged with solder mask, not filled, so a via in an SMD pad
draws solder from the joint. Filled and capped vias (epoxy filled, plated over) are a paid option on smaller
layer counts and JLCPCB's default for 6 layers and up. Treat vias in soldered pads as a fault unless the order has
them filled.

**Stack-up**: trace widths chosen for impedance are only right on the stack-up they were computed for (for example
JLC04161H-7628 for a 1.6 mm 4-layer board). The stack-up is chosen on the order page and does not appear in the
Gerbers, so the order guide must name it.

## Assembly: Economic and Standard

| | Economic | Standard |
| :--- | :--- | :--- |
| Sides | one | one or two |
| Layers | 2, 4, 6 | 1-32 |
| Thickness | 0.8-1.6 mm | any |
| Smallest part | 0402; pitch 0.4 mm; BGA 0.5 mm | 01005; pitch 0.35 mm; BGA 0.3 mm |
| Edge rails, fiducials | not needed | needed |
| Finish / colour | limited combinations (green HASL is the safe choice) | any |
| Quantity | 2-50 | 2 and up |
| Gold fingers, castellated holes, edge plating | no | yes |

Options that push an order from Economic to Standard (a second side, a finish or colour outside the list,
castellations) are worth flagging: they change cost and lead time.

## Parts

- **Basic** parts carry no setup fee; **Extended** parts cost about $3 each per order (setup); **Preferred**
  Extended parts waive it. Every Extended line is a cost decision, worth a Basic substitute check when one fits.
- Stock moves: the local database is a snapshot, dated per line. Check the live stock of every Extended part and
  any line under a few times the order quantity, before ordering.
- Don't accept JLCPCB's suggested substitute for an out-of-stock part without checking it: variants (auto-retry
  vs latch-off, voltage suffix, package) matter.
- Parts not in stock can come through "parts sourcing" (bought in before assembly, slower).

## Placement (CPL)

- JLCPCB uses its own EasyEDA footprint for each LCSC number. Its origin and 0° differ from KiCad's per part, not per
  package: two SOT-23 parts can need different corrections. `assembly_fit.py` checks the placement file against
  those footprints.
- Many LEDs and diodes in JLCPCB's library number the cathode as pad 2, so a pad-number fit says 180° when 0° is
  right. Settle polarity from the marking, not the pad number.
- Connectors often have their EasyEDA origin offset from KiCad's (a USB-C receptacle by about 1.5 mm).
- The placement preview on the order page is the last chance to see each part's rotation: the order guide should
  list which parts to check there (every polarised part, every IC's pin 1).

## Order options that aren't in the files

- Layer stack-up, impedance control, copper weights, finish, colours, via covering, via size option.
- "Confirm production file": select it, so the CAM output can be checked before fabrication (`production` level).
- Marking: JLCPCB no longer adds an order number on request (May 2026); a serial-number or 2D-barcode mark can be
  placed at a position marked on the silkscreen. Check their current help page if the board carries a placeholder.
- Tooling holes or edge rails: JLCPCB adds tooling holes where it chooses; note where they must not go.
