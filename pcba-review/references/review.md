# The review level

Is the board built correctly? Everything in `check`, then each area below. Work from the facts files and JLCPCB's
own data, and keep a list of what you covered for the report's coverage section.

## Contents

1. Gather the facts
2. Placement against JLCPCB's footprints
3. Pinouts
4. Parts and ratings
5. Current paths
6. Sensing and measurement
7. Decoupling
8. High-speed and sensitive signals
9. Default states
10. Mechanical
11. Manufacturing details

## 1. Gather the facts

```bash
$SKILL/scripts/run.sh board_facts.py <board.kicad_pcb> <scratch>/facts --images 2>&1 | grep -v Debug:
```

- `parts.txt`: every part, every pad: pin name, pin type and net. This is the netlist you check against datasheets.
- `nets.txt`: every net with its pads, routed length per layer, track widths, via count and pours.
- `decoupling.txt`: each supply pin's nearest capacitor on the same net.
- `pairs.txt`: differential pairs: for each two parts both lines reach, each line's length, layers and vias between
  them, with stubs to the other parts. Match the driver-to-connector row; ESD parts and test points are stubs.
- PNGs of each copper layer and silkscreen, and 3D renders. Look at them: pours, plane gaps under fast signals,
  polarity marks and connector positions are faster to judge by eye than by numbers.

For what the files don't cover, `layout.py` (zones refilled in memory, the board file untouched):
- `layout.py tracks <board> NET...`: every track and via on the nets, with widths, ends and layers.
- `layout.py path <board> NET U4.1 J1`: the copper path between two pads through tracks, vias and pours: each
  step, the narrowest track and the vias in parallel at each layer change.
- `layout.py planes <board> NET...`: what pour lies under each track on the next layers; gaps and net changes.
- `layout.py region <board> F.Cu,Edge.Cuts X1 Y1 X2 Y2 <out.png>`: a close-up picture of one area.

Write a pcbnew snippet only for what these don't answer.

## 2. Placement against JLCPCB's footprints

JLCPCB places parts using its own EasyEDA footprint for each LCSC number, with its own origin and 0°. So the
placement file is only right if JLCPCB's footprint, placed as the file says, lands on our pads pin for pin.

```bash
$SKILL/scripts/run.sh assembly_fit.py <board> <cpl.csv> <footprint folder> --easyeda2kicad <path>
```

- `easyeda2kicad` (pip package) fetches JLCPCB's footprint and symbol per LCSC number into the folder. If it isn't
  installed, ask before installing it. Reuse a folder the project already has.
- **PROBLEM**: a JLCPCB pad lands off our pads, or one of our pads gets none. Wrong rotation, wrong origin, or a
  footprint that doesn't match the part. Fix before ordering.
- **PIN MISMATCH**: JLCPCB's pin N lands on our pin M with a different net. Real faults look like this (a part
  turned 180°), and so do numbering conventions: JLCPCB numbers many LEDs and diodes with the cathode as pad 2.
  Settle each from the part's polarity mark (JLCPCB's footprint silkscreen, the datasheet's marking drawing), and
  record how.
- **NOT CHECKED**: say so in the report. Those parts' rotation and polarity rest on the placement preview.

If the footprints can't be fetched at all, say so, and check polarity and pin 1 of each polarised part by hand,
from the datasheet against the board, not against the project's rotation table.

## 3. Pinouts

For every IC, connector, transistor, regulator, crystal / oscillator and switch:
- Get the datasheet's pin table for the exact package (and suffix: pinouts differ between packages and variants).
  Compare it pin by pin with `parts.txt`, and that each pin's net is the right signal. Custom symbols and
  footprints first: those are where errors live. Library parts are not exempt.
- Exposed / thermal pads: connected where the datasheet says (GND, or a specific pin, or left floating).
- Unconnected pins: the datasheet allows them to float, or says how to tie them.
- Pads with no number or no net (paste openings, mechanical pads) are what they appear to be.
- MCU pins: the function used is available on that pin in that package, including remaps (some USB, SWD or boot
  pins need a remap bit). If firmware exists, its pin map matches the board.
- Connectors: pin 1 orientation, mating side (a header seen from the top or from the cable), and gender.
- Switches and multi-pin passives: which pins are joined internally (tactile switches pair their four pins).

## 4. Parts and ratings

From `parts.txt` and the catalogue lines from `preflight.py`:
- Capacitors: voltage rating with margin over the rail's maximum (USB VBUS can reach 5.5 V; ceramics lose most of
  their capacitance near rated voltage; tantalums are usually derated to about half). Dielectric for timing
  and filter parts (C0G / NP0).
- Resistors: power at worst case, tolerance where it sets a threshold or a measurement.
- Inductors, ferrites, fuses: saturation and rated current against the real peak current.
- Transistors: Vgs / Vds / current ratings, gate drive voltage enough for the stated Rds(on).
- LEDs: current per LED from supply, forward voltage and resistor; similar perceived brightness across colours if
  that matters.
- Package sizes JLCPCB's chosen tier can place (Economic: 0402 and up, pitch 0.4 mm and up).

## 5. Current paths

For every path carrying more than a few hundred mA (input to regulator, switch, connector, motor, load):
- Trace it pad by pad with `layout.py path`: tracks, pours, vias and layer changes. Find the narrowest copper
  along it (pour pieces count: look at each one with `layout.py region`; a pour that never got filled on one piece
  is a real fault) and check width and via count against the current. Rough guide on 1 oz outer copper for about
  10 °C rise: 0.5 mm per amp short runs, and 0.3 mm vias carry about 1 A each; use a calculator (IPC-2152) when
  margin matters.
- The return path: the ground current flows back under or beside the path, not round a slot.
- Hot parts: dissipation of regulators, switches, shunts and FETs at full current, and enough copper and vias
  under them.

## 6. Sensing and measurement

- **Current shunts**: the amplifier's inputs must connect at the shunt's own pads, on separate tracks that carry no
  load current (Kelvin connection, ideally with net ties at the pad edges). If any load current flows through
  the copper between a sense input and the shunt, the reading includes that copper's resistance: 1 oz copper is
  about 0.5 mΩ per square, so each mm of 0.5 mm track adds about 1 mΩ, 10 % of a 10 mΩ shunt. Trace both inputs.
- Voltage dividers and ADC inputs: range fits the ADC reference at the maximum input, divider impedance suits the
  ADC's sampling, and no input is driven above the unpowered chip's rail (back-powering).
- Reference and analog grounds: where they join, and that no high current crosses the join.

## 7. Decoupling

From `decoupling.txt`, then the datasheets:
- Each supply pin has its capacitor close (a few mm, on the same side, with a short path to ground). Anything at
  10 mm or more needs a look, especially at chips that draw fast bursts (SD cards, radios, USB PHYs, MCUs).
- The values and count the datasheet asks for, per pin or per group, plus bulk capacitance at regulators and
  connectors. Regulator input / output capacitors within the datasheet's required range (some LDOs need a minimum
  ESR or capacitance to be stable).
- Total capacitance on a USB device's VBUS within the USB limit (10 µF at attach for USB 2.0).

## 8. High-speed and sensitive signals

From `pairs.txt`, `layout.py planes` and the layer images:
- Differential pairs (USB, Ethernet, LVDS, MIPI): routed together, length-matched (USB 2.0 High Speed: within a
  few mm is plenty, far tighter than needed; a 10 mm mismatch is a finding), the same layers and the same number
  of vias on both lines, and the trace width / gap the stack-up needs for the impedance (90 Ω for USB).
- An unbroken reference plane under every fast line: no gaps, splits or other layers' tracks cutting the plane
  under it. `layout.py planes` lists each stretch with no pour beneath and each change of net beneath; look at the
  plane layer image too.
- ESD protection in the line (flow-through where the part allows), close to the connector, with short stubs.
- Crystals: short traces, ground underneath, nothing fast routed past them.
- Switching regulators: the hot loop (input capacitor, switch, diode / low-side FET) tight; the feedback trace
  away from the inductor and switch node.

## 9. Default states

With the MCU unpowered or held in reset, every pin floats. Check what each controlled function does then:
- Every enable, chip select, power switch, reset and LED driver has a pull resistor that puts it in its safe
  state (load power off, outputs off, PHYs in reset).
- Boot pins pulled to the normal boot mode, and the recovery method works (button, jumper, pad).
- Strap pins on other chips (sampled at power-on) are tied to the intended level, not left floating.

## 10. Mechanical

- Connectors overhang the edge the right amount and face the right way; nothing tall near a connector that a plug
  would hit.
- Mounting holes: clearance for screw heads and nuts; no copper (other than intended ground) inside the keep-out.
- Part heights and 3D models against the enclosure, if there is one (check the 3D models are the real parts:
  a wrong-height model gives a wrong case).
- Courtyards cover their parts' pads; no overlaps.
- Test points reachable with a probe; buttons and LEDs where the enclosure expects them.
- Silkscreen: readable size, not on pads, polarity and pin 1 marks visible, version text present.

## 11. Manufacturing details

- Thermal reliefs on hand-soldered through-hole pads in large pours.
- Small passives (0402) with very unequal copper on their two pads tombstone; a pad joined straight into a big
  pour on one side only is worth a note.
- Fiducials and tooling holes: not needed for JLCPCB Economic assembly; JLCPCB adds tooling holes, so leave space
  or note where they must not go.
- Parts on both sides need Standard assembly; Economic is one side only.
