# The audit level

Will the circuit work? Everything in `review`, then this. The review level asks whether the board matches the
design; the audit asks whether the design is right, and what it survives. Faults found only at this level are
typically things like an LDO whose output capacitor is outside the range it needs to be stable, a strap pin sampled
at reset and left floating, or a 5 V output driving an input that tolerates 3.6 V.

Work from the datasheets, not from the design notes. The notes tell you what the designer meant. Your job is to
find where that meaning disagrees with the manufacturer, so derive each requirement fresh and only then compare.

## 1. Every IC, datasheet by datasheet

For each IC and active part (regulators, switches, protection, oscillators, transistors with a non-trivial role),
read the datasheet's:

- **Absolute maximum and recommended operating conditions**: every pin's voltage, at the worst case of every
  connected rail (USB 5.5 V, battery full charge), and in transients: at plug-in, at unplug under load, and when
  a switch or fuse cuts off a short (cable inductance drives the output below ground or the input above its rail).
- **Pin descriptions**, all of them, especially pins that are:
  - sampled at power-on or reset (straps, mode, address, boot pins): which level selects what, and is it tied?
  - "must be connected to", "do not leave floating", "connect to GND through" pins;
  - pins with internal pulls (whether the default suits the design without an external part);
  - outputs that need a pull-up (open-drain flags).
- **The typical application / reference circuit**: compare part by part. Every difference is either deliberate
  (say why it is fine) or a finding. Pay attention to where protection parts sit (before or after a switch,
  which way a FET's body diode faces), and to the values (feedback divider, compensation, soft-start, limits).
  Read the application section's conditional advice too ("if the output can go below ground, add a Schottky
  diode", "for long cables, add a TVS"): decide whether the board meets the condition, and say so.
- **Layout guidelines**: placement and routing the datasheet asks for (decoupling at named pins, thermal vias,
  Kelvin connections, keep-outs).
- **Errata** for MCUs and complex parts: anything affecting the pins or peripherals used.

Record a line per IC: datasheet and revision, what was checked, what differed and why it's fine. That list is the
audit's coverage.

Datasheets: the project's own folder first, then the manufacturer. The local JLCPCB database has a `datasheet` URL
for each LCSC number. `pdftotext -layout` keeps tables readable; when a page is an image (pinout drawings often
are), render it with `pdftoppm -png -r 150 -f N -l N` and read the image.

## 2. Clocks

- Crystals: the chip's required load capacitance and maximum ESR, whether it has load capacitors built in, the
  crystal's CL and ESR, and the external capacitors: C_ext = 2 × (CL - C_stray) - C_internal, with stray about
  2-5 pF. Extra load on a chip with internal caps, or an ESR above its limit, cuts the oscillator's start-up
  margin. Drive level within the crystal's rating.
- The frequency tolerance the interface needs (USB full speed ±0.25 %, high speed ±500 ppm) against crystal
  tolerance plus pulling.
- Oscillators: supply voltage, enable pin state, output level against the input's thresholds.

## 3. Power

For every rail, write out with numbers:
- Source, worst-case input range, and every drop in the path (diodes, body diodes before a FET turns on, shunts,
  cable and connector resistance).
- Each consumer's maximum current; the regulator or switch's limit and dissipation at that current
  (LDO: (Vin - Vout) × I; its package's thermal resistance gives the rise).
- Undervoltage lockouts and thresholds against the lowest input after drops: a switch that sees its input
  through a diode drop may never reach its UVLO on a weak supply.
- Start-up: inrush into the output capacitance against current limits (a switch may report a fault starting into
  a large capacitor), soft-start, sequencing requirements between rails, and what happens with only one of several
  supplies present (back-powering through I/O or ESD diodes).
- Protection: reverse polarity, reverse current from a powered load, over-voltage, ESD on every external pin.
  Section 7 goes through the fault conditions one pin at a time.
- Output discharge: when a rail is switched off, how fast it falls with no load (matters for power-cycling a device).

## 4. Interfaces and signals

- Logic levels between every pair of connected parts at their actual supply voltages (VOH / VIH, VOL / VIL), and
  5 V-tolerance where a pin can see 5 V.
- Pull-ups and pull-downs: present where needed, values right for the bus speed and the specification
  (I2C rise time, USB-C CC Rp / Rd values for the role and advertised current).
- Any input that can be driven while its chip is unpowered: injected current within the datasheet's limit.
- Analog chains: amplifier gain, offset and input common mode; ADC range and resolution against the stated
  requirement; tolerances combined worst case (or RSS, said which).

## 5. Firmware and requirements

- If firmware exists: its pin map, peripheral choice, alternate functions, clock source and boot configuration
  agree with the board. Any value the firmware hard-codes from the hardware (divider ratios, shunt value, gains)
  matches the parts.
- If the project has requirements: go through each and say whether the design meets it, with the number.

## 6. Thermal

Parts dissipating more than about 0.25 W: temperature rise from the datasheet's thermal resistance, adjusted for
the copper actually under them, and neighbours that mind heat (crystals, sensors, electrolytics).

## 7. Fault conditions

The sections above check the board in use as designed. This one checks what it survives: the faults a board
meets on a bench or in a bag. Go connector by connector, pin by pin, and for each condition say what the parts
see, with numbers, against their absolute maximums:

- **ESD** on every pin a finger or cable can reach: is there a clamp, between the connector and everything else
  on the line (flow-through, not a branch), close to the connector, with its supply pin decoupled?
- **A short to the neighbouring pin or to the supply** in the connector or a damaged cable. On USB-C, CC and SBU
  sit beside VBUS: a CC or SBU line wired straight to an MCU pin or a 3.3 V part sees 5 V (20 V with USB PD). A
  series resistor that keeps the injected current within the pin's limit, or a part rated for VBUS, protects it.
- **Shorts on outputs** the board supplies: the current limit's response time and the peak before it acts; the
  inductive swing when the limit cuts the current off (output below ground, input above its rail), against the
  switch's ratings; the stress on FETs in the path while it lasts (gate-source voltage as the gate driver sees
  the source fall).
- **Partial power**: each supply present without the others, and a powered device plugged into an unpowered
  board. Current through ESD and I/O clamp diodes into an unpowered rail, and whether it holds the rail up or
  pulls a signal out of its valid range (a CC line pulled low by an unpowered pin's clamp diode).
- **Hot-plug** of each connector in any order: inrush against upstream limits, and signals arriving before
  the chip they enter is powered (use parts whose pins tolerate that, or series resistance).
- **Wrong or worst-case sources**: a supply at the top of its range or over it (a charger at 5.5 V, a USB PD
  source offering 9-20 V if nothing stops it), reversed polarity on non-keyed connectors.

What to report:
- Protection the datasheet asks for under conditions the board will meet: a difference from the reference
  circuit, so "Fix before ordering" or "Your decision" like any other.
- Protection beyond the datasheets: "Suggested hardening", with the fault it covers, how likely the board is to
  meet it (a test fixture meets shorts every day; a sealed sensor never sees an unplug under load), the change
  (part, LCSC number, Basic or Extended) and what it costs in space and money. Leave out what the user's notes
  already rule out.
