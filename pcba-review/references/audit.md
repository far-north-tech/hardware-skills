# The audit level

Will the circuit work? Everything in `review`, then this. The review level asks whether the board matches the
design; the audit asks whether the design is right. Faults found only at this level are typically things like a
crystal outside the chip's ESR limit with load capacitors the chip already has inside, a strap pin sampled at reset
and left floating, or a blocking FET placed where its body-diode drop holds a switch below its undervoltage lockout
on a weak supply.

Work from the datasheets, not from the design notes. The notes tell you what the designer meant. Your job is to
find where that meaning disagrees with the manufacturer, so derive each requirement fresh and only then compare.

## 1. Every IC, datasheet by datasheet

For each IC and active part (regulators, switches, protection, oscillators, transistors with a non-trivial role),
read the datasheet's:

- **Absolute maximum and recommended operating conditions**: every pin's voltage, at the worst case of every
  connected rail (USB 5.5 V, battery full charge, transients at plug-in).
- **Pin descriptions**, all of them, especially pins that are:
  - sampled at power-on or reset (straps, mode, address, boot pins): which level selects what, and is it tied?
  - "must be connected to", "do not leave floating", "connect to GND through" pins;
  - pins with internal pulls (whether the default suits the design without an external part);
  - outputs that need a pull-up (open-drain flags).
- **The typical application / reference circuit**: compare part by part. Every difference is either deliberate
  (say why it is fine) or a finding. Pay attention to where protection parts sit (before or after a switch,
  which way a FET's body diode faces), and to the values (feedback divider, compensation, soft-start, limits).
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
