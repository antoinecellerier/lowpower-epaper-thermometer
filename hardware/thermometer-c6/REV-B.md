# Rev B: scope, layout state and research

Rev B of thermometer-c6 is designed and routed. **It is not ordered**; rev A is
the board in service. Rev B was scoped on 2026-11-12 and the scope table holds the
decision per item. A candidate row's observed cell is filled when a measurement
lands, with a link to the logbook entry that holds it. The supporting research
per item follows the tables, as researched on the dates given.

## Scope, decided 2026-11-12

Goals: lower cost, a smaller board, and removal of parts rev A did not need.
No spare parts are on hand, so no item may depend on a bench swap.

| Item | Decision | Note |
|---|---|---|
| Layout | full re-layout, no via in a signal pad, POFV dropped | GND vias in U1's ground pad stay allowed |
| Layer count | 4 layers: F.Cu parts and signals, In1 and In2 GND, B.Cu second signal layer and GND pour | see [order estimate](#order-estimate-against-the-150-threshold-2026-11-12) |
| Outline | 53.5×32mm rectangle since 2026-12-17, R2.2 corners, holes NW and SE; 45×32mm before | the width holds five buttons and the antenna land in one row on the north edge; see [discrete radio](#discrete-radio-and-new-outline-2026-12-17) |
| Booster | L2, R15, R16 and JP2–JP6 deleted with their copper | R14 0.47Ω and L1 10µH wired direct |
| Bench copper | JP1, J2, J5 and TP1–TP11 deleted; SW1/SW2 stay; eight bare bench pads added 2026-11-12 (GND ×2, panel bus less RES, UART TX), a ninth for UART RX 2026-11-13, +3V3 and radio RESET 2026-12-16; all eleven re-placed 2026-12-17; panel rail and panel RES 2026-12-17, radio chip select 2026-12-18, radio DIO2 2026-12-21; I2C, the panel gate line and the status LED line 2026-12-21, nineteen in all, with the panel's and the radio's pads regrouped in two silk boxes | rails are probed on component pads; pad table in [`README.md`](README.md#bench-pads-rev-b) |
| U6 site | deleted with C26 and C27 | removes the BMP585 stock fallback |
| GPIO8 | 10k pull-up added | BOOT download relies on a floating GPIO8 (`archive/rev-a/schematic-verification.md` finding 1) |
| Radio and buttons | SX1231H with its crystal and antenna network, a wire antenna land and three buttons on GPIO5, 2026-12-17 | optional thermostat function, [acova-x2d](https://github.com/antoinecellerier/acova-x2d) `docs/integration-hardware.md`, "Rev B"; the RFM69CW module variant is parked in `local/rev-b-rfm69cw-module/`, not in git |
| D2 | stays SS14, leakage checked to 43 °C on 2026-12-22 | the part the sleep floor was measured with; see [before ordering](#before-ordering-2026-12-21) |
| D4–D6 | stay MBR0530 | Basic tier saves no feeder, see [the diode swap](#mbr0530--b5819w-diode-swap) |
| D7, R9 | footprints stay, DNP | hot-plug ring and 32k cold start are both unmeasured |
| Charger input cap | C30 4.7µF/50V (C98192) added from VBUS to GND, 2.0mm from U4.4, 2026-11-12 | C5, the only other VBUS capacitor, is 29.4mm from the charger's VDD pin |
| C98192 caps | unchanged | the C440198 swap cannot be validated without spare parts |
| C10/C11 | stay 20pF | rev A's stray capacitance does not transfer to new copper |
| D3 | stays | firmware blinks it on an EPD fault |
| Pin map | rev A by default | matrix-routable signals may swap to remove a crossing |
| Antenna | on board, mid west edge as on rev A, end 0.3mm inside the edge | an overhang was declined as fragile; screw head 3.05mm from the strip |
| Sensor | NE corner island, 1.0mm L-slot, two 2.0mm bridges | traces cross the north bridge only; no pour on any layer |
| Connectors | FPC centred on the east edge; battery and USB on the south edge, 4.1mm apart since 2026-12-17 | gap is courtyard to courtyard, `verify/pads.py J1 J3` |
| Silkscreen | BOOT/RST sequences beside SW1/SW2 | see [key presses](#key-presses-on-silkscreen) |

Five candidate rows below describe rev A copper that the re-layout replaces:
board shrink, Q1 to H1, USB symmetry, sensor placement and GND under USB. A
read-only pcbnew audit on 2026-11-12 disputed several of their figures. The
disputed figures are noted in each section and were not re-proved.

## Before ordering, 2026-12-21

Four items can change a part, a footprint or a pin, so they close before the
order. Firmware can fix anything else still open. The RF network's part values
are the exception: they need a rev B board to tune.

| Item | State |
|---|---|
| [VBUS back-feed](#vbus-back-feed-on-battery-2026-12-22) | open, bench, may change U3's wiring |
| [Sleep-floor gap](#sleep-floor-gap) | open, bench; D2 cleared at room temperature, the panel ruled out |
| [Pins that rev B reuses](#pins-that-rev-b-reuses) | open, bench |
| [Schematic review](#schematic-review-2026-12-22), four part changes | R5 taken, R12 stays; U3 and R22 below |

### Sleep-floor gap

Rev A sleeps about 4 to 5 µA above the XIAO at the same battery voltage, and
part of that is unexplained. Rev B keeps rev A's power tree, so the gap is
attributed before the order.

| Floor at 4.2 V, battery input | Value | Source |
|---|---|---|
| XIAO + T81, radio-free build, 2026-12-21 | 14.08 µA | [validation log](../../docs/heater-control-validation.md#whole-xiao-board-on-its-bat-pads-radio-removed-step-by-step-2026-12-21) |
| Rev A board 1 + 200x200, 2026-07-29 | 18.3 µA | [notes.md](../../docs/notes.md#thermometer-c6-rev-a-board-1-hour-long-capture-2026-07-29-evening) |
| Rev A board 2 + T81, 2026-08-11 | 19.05 µA | [notes.md](../../docs/notes.md#first-power-figures-for-the-deployment-configuration-rev-a-board-2--t81-2026-08-11) |

None of the three has an ambient temperature logged beside the capture. The
XIAO draws 14.59 µA fed at 3.3 V past its regulator. That load plus the
RT9080's 2 µA typical makes 16.6 µA, so 1.7 to 2.5 µA of rev A's floor is
unattributed (estimate). Candidates are D2's reverse leakage, the MCP73831's
battery-pin leakage, and temperature.

| Gate | Expected | Observed | Date |
|---|---|---|---|
| VBUS to GND on a rev A board, battery in, USB out, DMM, ambient logged | R5 in parallel with R22 + R23 is 66.7 kΩ, so 1 µA into VBUS reads 67 mV; near 0 V clears D2 | **18 mV**, 0.27 µA, board 1 asleep at 4.155 V, 20 to 21 °C; 17 mV during and after 50 s of a fingertip on D2 | 2026-12-22 |
| The same at about 40 °C | D2's leakage rises with temperature; decides whether it stays SS14 | **89 mV**, 1.3 µA, at 40.0 °C, read as 44.3 mV on J5 pin 6; the floor is 22.2 µA there ([notes.md](../../docs/notes.md#board-1--t81-sleep-floor-and-d2s-leakage-from-33-to-43-c-2026-12-22)) | 2026-12-22 |
| Sleep floor of a rev A board on current firmware, 4.2 V at J1, ambient logged, FPC in then out | 19.05 µA with the FPC in, board 2 in August; the difference is the panel's share | **17.28 µA** in, 17.26 µA out, board 1, room thermostat 20.5 °C ([notes.md](../../docs/notes.md#board-1--t81-sleep-floor-with-the-panel-in-and-out-and-a-longer-redraw-2026-12-22)) | 2026-12-22 |

Vishay's typical curve for the SS14 (document 88746, figure 4) reads 2 to 3 µA
at 4 V and 25 °C, about the size of the gap, and about 100 µA at 75 °C. That
much through 66.7 kΩ puts 130 to 200 mV on VBUS. The curve is Vishay's; the
maker of the fitted C2480 was not checked.

The SS16 is on the same datasheet in the same SMA package. Its curve reads 0.3
to 0.5 µA at 4 V and 25 °C, so taking it keeps the footprint. Its forward drop is
higher, 0.75 V maximum at 1 A against 0.50 V, and D2 conducts on USB only. Its
LCSC number and stock are unchecked. The PMEG6010 class has no SMA drop-in.

The reading of 2026-12-22 clears D2 at room temperature: 0.27 µA against a gap
of 1.7 to 2.5 µA, and no rise when warmed. At 40 °C
it leaks 1.3 µA, 0.12 C/day, so D2 stays SS14. The gap is still unattributed.

### VBUS back-feed on battery, 2026-12-22

The chip's USB pull-ups put 2.5 V on VBUS while it is awake on battery, which
weakens Q1. Turning both off in firmware clears it. Rev B has the same circuit.

Conditions: rev A board 1 with a T81, `b5ca1aa` `thermometer_c6_debug`, on its
pack at 4.155 V, 20 to 21 °C, UT61E+ from VBUS to GND. Source:
`local/captures/revA-board1-20261222-dmm/EFG.json`.

| State | VBUS |
|---|---|
| Asleep | 17 to 18 mV |
| Three bursts; the first two are marked as screen refreshes in the recording | **2.51 V** |

Mechanism: the chip's USB pull-ups feed VBUS, by the circuit through U3's upper
clamp diode, whose cathode is pin 5. Firmware before `7e6822b` never turned them
off. VBUS is Q1's gate, so with them on, Q1's drive while awake falls from the
full battery voltage to about 1.6 V at 4.15 V, and to about 1.0 V at 3.55 V. The
AO3401A's threshold is 0.5 to 1.3 V. On a low battery Q1 would stop conducting
and the load would run through its body diode. That would be the series drop
between J1 and the LDO that the
[board 2 sweep](../../docs/notes.md#board-2--t81-battery-floor-sweep-and-the-boot-transients-2026-08-11)
asked for, and part of the 300 to 500 mV droop behind the 3550/3500 mV
thresholds.

| Gate, on rev A board 1, USB out | Expected if the reading is right | Observed | Date |
|---|---|---|---|
| VBAT to VSYS while awake, pack at 4.155 V | small, tens of mV or less | 4 mV on two of four wakes; 13 mV for 3 s, then 4 mV, on the other two, one of them after RST; 0.1 mV asleep | 2026-12-22 |
| The same at 3.6 V, bench supply at J1 | hundreds of mV | **about 90 mV** over one 9 s wake after RST, readings up to 175 mV; 0.1 mV asleep | 2026-12-22 |
| VBUS at 3.6 V with the USB pad's D+ pull-up turned off in firmware | near 0 V within 2 s | 2.516 V to **1.773 V** at the switch, then flat for 31 s | 2026-12-22 |
| VBUS, then VBAT to VSYS, at 3.6 V with the IO MUX pull-ups on D+ and D− off too, CPU busy | near 0 V; a smaller drop than with them on | VBUS 2.483 V on, 19 mV off; VBAT to VSYS **32 mV on, 2.3 mV off**, five cycles | 2026-12-22 |
| The same with the fix (`7e6822b`, WiFi on), through a real refresh at 3.6 V | near 0 V; well under 90 mV | VBUS 19 mV, with a spike at each boot, highest reading 2.1 V; VBAT to VSYS **2.5 mV** during a refresh, 8 mV for 3 s after RST, single readings of 57 and 75 mV at boot | 2026-12-22 |

The 3.6 V run holds one wake. The panel then showed `EMPTY BATTERY RECHARGE!`
and 3494 mV, under the 3500 mV cutoff, so the board had shut down.

A second 3.6 V run measured VBAT to GND at the IBAT hole (`K.json`): 3.601 V
asleep, 3.55 V through most of the wake, dips to 3.45 V in the meter's 0.3 s
readings. The supply and its leads sag 50 to 150 mV, which is enough to account
for 3494 mV. The accuracy of the board's own reading is still unmeasured, and
the 90 mV drop was taken with about 3.55 V at VBAT, not 3.60 V.

The drop grew about sevenfold or more for 0.55 V less battery, which fits a Q1
that is turning off. The load current was not measured in either run, and the
meter's 0.3 s readings hide millisecond peaks. Sources: `H.json` and `I.json` in
the same directory.

The step to 1.773 V shows that the USB pad's pull-up feeds VBUS, and that it is
not the only source. The second is the IO MUX pull-up: ESP-IDF's
`gpio_ll_pullup_dis()` clears both for D+, and with both off VBUS falls to
19 mV. The first test was meant to turn the pull-up back on every 12 s and never
did, so its VBAT to VSYS reading, 2.6 mV with the CPU idle, has nothing to
compare with. Sources: `LM.json`, `LM2.json`, `NO.json`, builds in
[the validation log](../../docs/history-store-validation.md).

Open:
- the boot before the firmware runs still has the pull-ups on; its length is
  not measured, as the meter takes 0.3 s per reading;
- how much lower the 3550/3500 mV thresholds could go: the restart edge moved
  down by about 200 mV
  ([sweep](../../docs/notes.md#board-1--t81-brownout-sweep-with-and-without-the-usb-pull-up-fix-2026-12-22)),
  and the cold run is still needed;
- the 3494 mV reading may have been one ADC sample in a load dip: the panel
  showed 3594 mV at 3.60 V on the later runs. A reading under the cutoff is now
  taken five times and the highest counts (`909fae5`).

Fixes: firmware turns the USB pull-ups off when VBUS is absent (`7e6822b`), which
also serves the rev A boards but not the ROM and early boot; or U3 pin 5 leaves VBUS, which is a
copper change. Firmware has to tell 2.5 V from USB: 1.25 V on GPIO4 is neither a sure
low nor a sure high, so a high level is confirmed with the ADC, against 1.75 V.
On board 1 (`e3f0105`, 2026-12-22) the check reports USB with the cable in and none
on a bench supply at 3.52 V. VBUS was not measured in either state, so the case
of a back-fed 2.5 V is not known to have been exercised.

### Pins that rev B reuses

Rev B puts the radio's chip select on GPIO8, a boot strap, its MISO on GPIO16,
the boot ROM's log output, and the three buttons on GPIO5. The XIAO rig used
other pins for the radio and has no buttons, so none of the three is tested.
Rev A brings all of them out on J5. The wiring is in
[`BRINGUP.md`](BRINGUP.md#phase-3--first-article-measurements-open-items-ppk2--scope).

| Gate | Expected | Observed | Date |
|---|---|---|---|
| Radio on J5: 20 power-ups and 20 EN resets | every one boots the app and reads the radio's version register, 0x24 | | |
| Same wiring: 200 radio reads between DMA blocks at 13.3 MHz, as the panel's are sent | no bad read | | |
| Same wiring: BOOT held through an EN reset, then a flash over USB | download mode, flash succeeds | | |
| Same wiring, DIO0 on J5 pin 6, USB out: radio in receive, PayloadReady on DIO0, chip in deep sleep | PayloadReady wakes the chip, here from received noise; a real burst confirmed on the FireBeetle, not on a C6 (acova-x2d, 2026-12-19) | | |
| Button ladder on J5 pin 7, ADC reading per button | 33, 300 and 595 mV (computed) | | |
| Same wiring: each button from deep sleep | wakes the chip, and the reading names the button | | |
| Same wiring: sleep floor, no button pressed | equal to the floor without the ladder | | |

### Schematic review, 2026-12-22

No wrong connection was found. Of the part changes proposed, each in the present
footprint, R5 is applied and R12 is declined (both 2026-12-22).

Conditions: `bb0504e`, schematic only, read against the datasheets, the
logbooks and the firmware. Every figure is computed or read from a datasheet;
none is measured.

| Part | Now | Proposed | Reason |
|---|---|---|---|
| R12 | 10k | 100k, declined 2026-12-22 | with R24 it halves Q2's gate drive |
| D2 | SS14 | no change, cleared 2026-12-22 | [sleep-floor gap](#sleep-floor-gap) |
| U3 pin 5 | VBUS | off VBUS, or a firmware change | [VBUS back-feed](#vbus-back-feed-on-battery-2026-12-22) |
| R5 | 10k | applied 2026-12-22, was 100k | slow handover from USB to battery |
| R22 | 100k | 68k, a new BOM line | VBUS_SENSE sits at the C6's input-high limit |

**R12.** R12 pulls Q2's gate to 3V3 on the gate side of R24, so with
EPD_PWR_EN low the two form a divider. Vgs is −1.65 V, and −1.5 V with 3V3 at
3.0 V. The AO3401A is specified down to −2.5 V, with a threshold of up to
−1.3 V. At 100k, Vgs is −3.0 V, and the divider's current during a refresh
falls from 165 to 30 µA. The weak drive may limit the inrush into C14 today,
so the gate-on transient is compared on rev A first. C28 is the part to raise
if it grows. `verify/invariants.py` asserts the present values.

**R5.** Q1's gate is VBUS, which discharges through 66.7 kΩ after an unplug.
C30 takes VBUS from 4.7 to 9.4 µF. Until Q1 turns on, VSYS is the battery less
Q1's body diode, about 3.0 V from a 3.7 V cell.

| Time on Q1's body diode, 3.7 V cell | Computed |
|---|---|
| Rev A, 4.7 µF and 66.7 kΩ | 0.14 to 0.20 s |
| Rev B with R5 at 100k | 0.28 to 0.41 s |
| Rev B with R5 at 10k, as drawn | 0.04 to 0.06 s |

R5 at 10k draws 0.5 mA on USB. On battery it also loads the back-feed below while
the chip is awake, unless that is fixed.

**R22.** The C6 guarantees a high above 0.75 × VDD, 2.475 V. The divider gives
2.50 V at VBUS 5.0 V, so any VBUS below 4.95 V is out of specification. At 68k
it gives 2.68 to 3.27 V for VBUS from 4.5 to 5.5 V. On hold: the back-feed below
puts 2.5 V on VBUS with USB out, which 68k would raise from 1.26 to 1.49 V at the
pin, towards a false USB detection.

| Gate, on rev A | Expected | Observed | Date |
|---|---|---|---|
| Q2 gate to 3V3 during a refresh, DMM | −1.65 V as built | **−1.644 V**, both of 2 refreshes | 2026-12-22 |
| Q2 source to drain during a refresh, DMM | tens of mV (estimate, wrongly taken at the 1 ms peak current) | 0.2 to 0.6 mV for about 3 s, then up to 3.4 mV in the last second; 4 refreshes alike | 2026-12-22 |
| Gate-on transient on the PPK2, R12 as built then 100k | no larger at 100k; otherwise raise C28 | dropped with the R12 change | 2026-12-22 |
| USB unplugged during a refresh, cell near 3.7 V on J1 | no reset | no `! BROWN` and `! USB` cleared, one try timed by hand, board 1 at `85ac4a7`, cell at 3.708 V before; not repeated | 2026-12-22 |
| VBUS and GPIO4 on USB, DMM | GPIO4 at half of VBUS; the margin over 2.475 V | 5.087 V and 2.530 V, a margin of 55 mV | 2026-12-22 |

Observed on rev A board 1 with a T81, `b5ca1aa` `thermometer_c6_debug`, on USB
without a pack, ambient not logged. The meter is a UT61E+ at 10 readings per
second, which averages out millisecond peaks. Source:
`local/captures/revA-board1-20261222-dmm/ABCD.json`.

The half gate drive is confirmed, and Q2 drops next to nothing with it on this
board. R12 would be a margin change for a worst-case part, not a fix for an
observed fault. It stays at 10k: 100k would turn Q2 on about 1.5 times as fast
(estimate), and testing that needs a resistor swapped on a rev A board. The
VBUS_SENSE margin is confirmed small, on a supply at 5.09 V.

Open: with the panel gated off, EPD_VCC sat 1.6 to 1.9 V below 3V3 instead of at
ground. The meter bridged Q2, so that level may be the meter's own. It sat about
0.7 V below 3V3 for 7.0 s and 5.5 s before two of the four refreshes. The first
starts at the RST tap marked in the recording. The second has no reset marked,
and the later refreshes are put down to the sensor warming near a hand. The
firmware drives the panel's pins only after the gate is on (`src/Display.cpp`),
so the cause of the 0.7 V level is unknown.

Lower priority, no change proposed for this order:
- Q6 blocks a reversed cell only with USB out. With USB in, the charger lifts
  Q6's source and Q6 conducts in part. The charger's 10 mA precharge current
  then over-discharges the cell (simulated, untested).
- D7, DNP, clamps too high to protect U4 (7.0 V absolute maximum) or U2 (6.5 V).
  Its clamp voltage, about 9 V, was not checked against a datasheet.
- U7's RESET reaches no processor pin, so a radio with a hung SPI port needs the
  power removed.
- BTN is a 100k node beside AE1 with no capacitor. 10 nF to ground would filter
  it and needs a placement.

BOM lines that can merge, about €1.40 per line and order: R28 to 5.1k (`+`
then reads 0.16 V, and C25768 needs no check), R10 and R11 to 5.1k, C36 to
C15195.

The review recommended a hand-soldered RFM69CW, on the boards that heat, over
the discrete radio, which is most of the growth from 74 to 102 placements. The
discrete radio stays, so that the fab places all of it (decided 2026-12-22).

### Panel SPI at 13.3 MHz, 2026-12-22

The layout suits the faster panel clock: no change. The firmware runs the T81 at
13.3 MHz since `852d168`; the layout review of 2026-11-12 assumed 4 MHz.

| Check, board of `3539021` | Result | Source |
|---|---|---|
| SCK and MOSI length, all branches | 58.1 and 57.9 mm, against 30.6 and 29.6 mm on rev A | pcbnew |
| Longest gap in the GND plane under either | 0.52 mm, a via's own hole; rev A has gaps of up to 5.4 mm and works at 13.3 MHz | pcbnew |
| Signal via to the nearest GND via | 1.5 to 4.1 mm | pcbnew |
| Setup and hold at the panel, 30 ns each required | **34 to 37 ns**, drive of 33 to 66 ohm, no skew | `verify/simulate.py spi` |

The plane slots that the layout review wanted closed are closed since `30a651b`.
The missing GND vias beside the clock's layer changes stay negligible: each edge
is as fast as at 4 MHz, and a redraw sends the same number of them.

A stronger driver than the chip's rating rings: 4.6 V at the panel at 20 ohm. The
next lower drive setting removes it in the model, for a skew margin of 4 ns.

### Simulations, 2026-12-22

Nothing found needs a change before the order. `verify/simulate.py` runs them in
ngspice. The transistor, regulator and driver models are fits to typical figures,
not vendor models: they compare variants, they do not replace a measurement.

| Circuit | Result |
|---|---|
| USB unplug, 3.7 V cell, 100 mA | about 12 ms on Q1's body diode with R5 at 10k, 72 ms at 100k; 22 and 143 ms with the weakest Q1 |
| The same, lowest 3V3 | 2.97 V; 2.76 V at 330 mA; 2.56 V at 330 mA from a 3.5 V cell, against a reset at 2.51 V. R5 shortens the dip, not its depth |
| Panel switch-on, R12 at 10k | 1.0 A and a dip of 0.32 V on 3V3; gate drive 1.65 V, as measured on rev A |
| The same, R12 at 100k | 1.7 A and 0.52 V, so R12 stays |
| Reversed cell, USB out | blocked, no current |
| Reversed cell, USB in | Q6 conducts: the charger's 10 mA discharges the cell for as long as USB is in, and VBAT sits at 0.8 V |
| Antenna network, 50 ohm antenna | 0.9 dB lost in the parts; second harmonic down 27 dB, third 53 dB |
| The same, 1 pF of plane under AE1 (estimate), parts at 5 % | −0.16 dB median, −0.42 dB worst |
| The same, antenna off by VSWR 3 | −0.8 to −1.7 dB |
| Buttons, 1 % resistors | MODE 31 to 38 mV, MINUS 282 to 321, PLUS 561 to 633: apart, and under the 825 mV wake level |
| Sensor on USB while charging (`verify/thermal.py --h 8.14`) | 5.2 K, unchanged |

Not simulated: the panel's booster, which the panel controls and rev A has shown
to work; the antenna itself; radiated emissions.

Open:
- the harmonics that U7 itself produces, so whether the second meets the limit;
- the regulator's real response in the switch-on case: with none at all the dip
  would be 1.1 V.

## Layout state, 2026-11-13

Rev B is fully routed and passes every gate at `18dcdd3`, `make fab` included.
It has not been ordered. The layout was redone on 2026-12-17:
[discrete radio and new outline](#discrete-radio-and-new-outline-2026-12-17).

Conditions: `make drc`, `verify/drc_summary.py --gate`, `make check`,
`verify/check_pcb.py`, and `make fab` (stamp `rev B 18dcdd3 2026-11-13`).
The 2-layer pricing variant was checked with `make drc2`.

| Figure | 4-layer board | 2-layer variant | Source |
|---|---|---|---|
| DRC violations / unconnected | 0 / 0 | 0 / 0 | `make drc`, `make drc2` |
| Vias | 115 | 108 | `verify/via_rules.py` |
| Vias at 0.6 / 0.5 mm pad, 0.3 mm drill | 104 / 11 | 98 / 10 | pcbnew tally |
| Placements / BOM lines / unique parts | 74 / 34 / 32 | same | `out/fab/`, `generator/fab_cpl.py` |
| Track, F.Cu / B.Cu | 581 mm / 483 mm | same signal copper | `verify/copper_stats.py` |
| U5 rise on USB, model estimate | **6.66 K** | 5.74 K | `verify/thermal.py --h 8.14` |

The 2-layer variant is `PCB_LAYERS=2`, rendered by `make pcb2` into
`out/2layer/`. `make gerbers4` and `make gerbers2` write the quote zips. The
variant has no reference plane under F.Cu, and its via sizes are unchecked
against JLC's 2-layer process.

The thermal entry below predates three changes. The GND zone clearance went
from 0.5 mm to 0.2 mm, which raised the modelled rise by 0.30 K. Narrowing the
In1 bridge strip from 1.0 mm to 0.3 mm lowers it by 0.07 K in the model. A
copper patch on the island, as TI SNOA967A section 2.1 recommends with the
mask opened, reads 0.1 K worse in the model, which does not distinguish bare
copper from masked board.

A shorter I2C route was tried and not found. SDA and SCL are 55 mm and 54 mm,
almost all on B.Cu. The only F.Cu gap through the EPD lane band west of L1 is
0.48 mm between Q2.3 and the +3V3 trunk, and the pair needs 1.0 mm. East of it
the path crosses C16, which is on the switching node.

Open:
- User review of the routed board in the GUI.
- `ORDERING.md` rewritten for 4 layers and plugged vias.
- Rev B first-article plan in `BRINGUP.md`: floor, refresh, RSSI against rev A,
  32k rate, self-heat on USB. A nylon screw at H1 is advised, since the hole is
  about 5 mm from the antenna's north end.
- Rev A self-heat against time since plug-in, to recalibrate the model.
- Untried, from SNOA967A: hatched GND planes on the main board (2.1), a bare
  copper patch on the island (2.1), a 0.8 mm board (2.6).
- LCSC stock check on the thin parts.

## Discrete radio and new outline, 2026-12-17

The SX1231H radio, its crystal, its antenna network, a wire antenna land and
three buttons fit on a 53.5×32mm rectangle, fully routed and gate-clean,
`make fab` included. The whole board was placed and routed again around them.
Nothing here is measured on hardware, and the board is not ordered.

Conditions: `6ec65fa` on branch `wip/rev-b-sx1231h-discrete`. `make gate`
(the 4-layer board and the 2-layer variant) and `make fab` (stamp
`rev B 6ec65fa 2026-12-21`) pass. Both pass again at `6487669`. The board to
order from is `3539021`, which changed R5 to 10k; `make gate` passes on it
(2026-12-23), `make fab` was not rerun. The table is as of `6ec65fa`.

| Figure | `18dcdd3`, no radio | `6ec65fa` | Source |
|---|---|---|---|
| Outline | 45×32 mm | **53.5×32 mm** | `pcb_layout.BOARD` |
| Board area | unrecorded | 1699 mm² | `verify/thermal.py` |
| DRC violations / unconnected | 0 / 0 | 0 / 0 | `make drc` |
| Vias | 115 | 149 | `verify/via_rules.py` |
| Placements / BOM lines / unique parts | 74 / 34 / 32 | 102 / 49 / 44 | `out/fab/`, `bom/thermometer-c6-bom.csv` |
| Track, F.Cu / B.Cu | 581 mm / 483 mm | 742 mm / 860 mm | `verify/copper_stats.py` |
| Copper on B.Cu, tracks and pour | unrecorded | 1170 mm² | `verify/thermal.py` |
| 2-layer variant, DRC violations / unconnected | 0 / 0 | 0 / 0 | `make drc2` |
| Tracks on In2.Cu | 0 | 0 | `generator/pcb_routes.py` |
| U5 rise on USB, model estimate | 6.66 K | 5.21 K | `verify/thermal.py --h 8.14` |
| AE1 to the 2.4GHz antenna keep-out | n/a | 23.2 mm | `archive/proofs/ae1-wire-land/` |
| Battery to USB connector gap | 3 mm | 4.1 mm | `verify/pads.py J1 J3` |

Placement, from the west: U1 with its antenna on the west edge, U7 east of
it, the booster and the panel socket on the east edge. The five buttons and
the antenna land form one row along the north edge. The sensor island keeps
the north-east corner, its slot and its two bridges. The power parts, the
battery connector and the USB connector keep the south edge.

The radio's parts and values are Semtech's +13dBm reference design, SX1231H
datasheet rev 1, figure 41 and table 32, 868MHz column. The RF path from U7
to AE1 is on F.Cu over the solid In1 plane, 12.9 mm of track in five nets.
In2 carries no signal. RF_DIO crosses U1's east pad column on F.Cu through
NC pad 21, and VDIV_EN crosses its south pad row through NC pad 7. The
module datasheet, v1.5 figure 8-1, shows its NC pins open inside. U1's
symbol is a local copy with those pins made passive.

Those two tracks and the SDA and SCL lanes under the module enclose U1's
centre ground pad on F.Cu and B.Cu. The pad has a sixth in-pad via at
(11.35, 16.5), south of a jog in the SDA lane, so the 2-layer variant's pour
reaches it. Ten variant-only ties in `pcb_layout.TRACKS_2L` join the other
ground islands.

For bench handling, the four lanes along the north edge run 1.0 mm or more
inside the outline, and track corners are 45 degree chamfers. Bench pads on
the back are 1.0 mm or more apart edge to edge, and the GND and 3V3 pads
2.2 mm. The back silk names each pad and both antennas in full; the
battery label sits beside J1's pins, clear of the connector body. D3 is
labelled `STATUS`.

R10 sits on the sensor island, between the slot and U5's SDA and +3V3 pads.
U5 moved 0.3 mm east and 0.2 mm south to make the strip wide enough. +3V3
changes to F.Cu at a via west of the bridge, at (46.26, 0.84). F.Cu carries
+3V3 at 1.0 mm and SDA at 1.55 mm from the north edge, and B.Cu carries SCL at
1.05 mm. That via's copper is 0.54 mm from the north edge, the nearest copper
to it in this corner. The 2-layer variant's ground track holds it there: SCL
has to pass between the via and that track, and the track between SCL and the
slot.

Land patterns and orientations are proven from the datasheets in
`archive/proofs/u7-sx1231h-land/`, `y2-crystal-pads/` and `ae1-wire-land/`.

Deviations from `INTEGRATION.md`: the radio is the bare chip instead of the
module, MODE grounds BTN through 1k instead of a short, and the SCK and MOSI
pull-downs are fitted. DIO2 goes to a bench pad only. DIO0 is on GPIO3, a low-power
pin, so the radio can wake the chip from deep sleep. VDIV_EN moves to GPIO14
and EPD_PWR_EN to GPIO17 to make room. R32, 100k, pulls EPD_CS up to the
switched panel rail.

Open, radio:
- The antenna match is untuned. The values are the reference design's, on a
  different stack-up and with a wire antenna.
- In1 is solid under AE1. The shunt capacitance it adds at the antenna node
  is unmeasured; 1 pF would cost 0.16 dB
  ([simulations](#simulations-2026-12-22)).
- The antenna node has no ESD part and no DC path to ground. The wire is
  insulated, so none is added (decided 2026-12-17). U7's pins are rated
  class 2 human body model (datasheet rev 1, section 2.1).
- U7 has no power switch and no reset line to U1. Its sleep current on this
  board is unmeasured.
- U7 powers up in standby, 1.25 mA typical, with a 1 MHz clock on DIO5
  (datasheet rev 1, table 4 and the RegDioMapping2 reset value). Firmware
  has to put it to sleep on every boot, with or without a radio feature.
- R32 is fitted on reasoning. Whether radio traffic on SCK and MOSI
  back-feeds a gated-off panel is unmeasured. The rev A test is in
  `BRINGUP.md`.
- RF_DIO floats when U7 is not fitted.
- Firmware and `INTEGRATION.md` still carry the old pins for DIO0, VDIV_EN
  and EPD_PWR_EN.
- Plan V3 shares SCK and MOSI with the panel and is untested.
- Crystal load: 15 pF per side against a 10 pF crystal, with RF_XTA 8.0 mm
  and RF_XTB 5.0 mm of track. The frequency error is unmeasured.
- 2.4GHz RSSI with U7 13 mm east of U1's centre, against rev A.

Open, layout:
- The crystal's two ground groups have one tie each. Y2.4, C38.2, R30.2 and
  R31.2 reach ground through one 0.2 mm F.Cu neck.
- `verify/gnd_islands.py` counts 46 single-via ground ties and 15 narrow
  necks on the board. J1.2, Q6.1, the SW3 to SW5 rail, U4.2, C33.2, C39.2
  with C5.2, C19.2 with C20.2 and C14.2 with TP2 have a second via. No
  legal spot was found for a second via on the sensor island, at Y2.2 and
  C37.2, at Q5.2 clear of the back-side text, or at the rail's east end.
  The audit's own "stitch-fixable" sites all lie in a pad.
- EN is 73 mm long at `35f1b25`, 56 mm of it on B.Cu along the west and
  north edges to SW1. C9 filters it at the pin.
- AE1 is 0.79 mm from SW1.2 and 0.80 mm from SW5.2, both ground pads.
- A press on BOOT is 19 mm off the H1 to H2 axis, computed from
  `pcb_layout.PLACE`. There is no third mounting hole.
- Three signal tracks cross the sensor's north bridge, as at `18dcdd3`.
  `verify/check_pcb.py` caps the count at three on any layer.
- The 2-layer variant has no ground plane under the radio's RF path. Its
  ground reaches U7 through one 0.2 mm F.Cu tie from pin 20 to C39.2. Its
  radio performance is unassessed.
- A later module revision that assigns a function to pin 7 or pin 21 would
  conflict with VDIV_EN or RF_DIO.
- Three B.Cu lanes north of U7 fill the gap between two vias at 0.4 mm
  pitch. RF_DIO runs 0.2 mm from U1's west ground-via annuli.
- 28 mm of signal and power track still has less than 1.0 mm of board
  outside it, down from 94 mm at `634d825`. The sensor bridge, the lanes
  north of AE1's pad and Q4's gate account for it.
- 23 right-angle corners remain of 80: 15 pad-entry stubs under 0.25 mm,
  4 on a pad or via centre and 4 at junctions.

Open, ordering:
- Stock at JLC on 2026-12-16: SX1231HIMLTRT C3606792 8 pieces, SX1231IMLTRT
  C2654649 10 pieces. Other distributors were not checked. The two pin
  tables are identical (both datasheets, compared 2026-12-17), and this
  board leaves PA_BOOST and RXTX open, so either part fits.
- C25768 for the 22k part is unverified.
- The placement rotations of U7 and Y2 are medium confidence: pad geometry
  against JLC's footprints gives 0 for both
  (`archive/proofs/u7-y2-cpl-rotation/`). U7 carried 270 until then. No JLC
  preview was walked for the new placement.
- The bare-PCB quotes and the order estimate below are for 45×32mm.
- `ORDERING.md` and the first-article plan do not cover the radio.
- `out/hand/` predates this layout.

## Candidates

| Candidate | Gate | Expected | Observed | Date |
|---|---|---|---|---|
| [Panel readback (SDO)](#panel-readback-sdo) | probe a T81 with `display_probe_readback()` behind `EPD_PROBE` | per-controller; no board change buys anything | UC8151 answers on the wiring as built (board 2, GDEY0213M21, 2026-08-05); SSD2677 untested; the LUT consequence is fixed in firmware | 2026-08-11 |
| [Board shrink east, 48×35 → 47×35 or further](#board-shrink-east-4835--4735-or-further) | superseded by the re-layout, 2026-11-12 | no fab saving, 1680 → 1645mm² is the same JLC tier | H1's screw-head keepout would overlap Q1's courtyard by 0.806mm; study in `out/east-shave/` | — |
| [Q1 to H1 screw-head keepout](#q1-to-h1-screw-head-keepout) | superseded by the re-layout, 2026-11-12 | — | 0.105mm clearance on rev A; disputed, about 0.67mm | — |
| [USB connector-segment symmetry](#usb-connector-segment-symmetry) | taken in the re-layout, 2026-11-12 | 1.90mm of skew removed by swapping USBLC6 channels | +2.31mm (B-row mated) / +5.21mm (A-row) skew, irrelevant at 12 Mbps | — |
| [Sensor placement against heat sources](#sensor-placement-against-heat-sources) | a clean equilibrium delta per mode, `BRINGUP.md` Phase 3 | close to a wash thermally (calculated, none measured) | unmeasured; board 1's 33.9°C vs 29.8°C is not evidence | — |
| [GND reference under the USB path](#gnd-reference-under-the-usb-path) | superseded by the re-layout, 2026-11-12 | acceptable at full speed | pour coverage 16.8% / 0.0% / 2.4% / 0.0% on the four USB nets vs 28%/40% board-wide | — |
| [Key presses on silkscreen](#key-presses-on-silkscreen) | taken, 2026-11-12 | recovery obvious from the silk | — | — |
| [POFV removal by re-route](#pofv-removal-by-re-route) | taken, 2026-11-12; the quote at 5/10/20 is still wanted | −€44.07/order, the single largest line | 81 vias in solderable pads, 26 hard-boxed | 2026-07-23 |
| [Panel-lock BOM collapse](#panel-lock-bom-collapse) | taken with the copper deleted, 2026-11-12 | −€3–9/order | no sag on the universal config under LUT 235, board 2 + T81 ([notes.md](../../docs/notes.md#boost-rails-under-the-worst-case-waveform-board-2--t81-2026-08-11)) | 2026-08-11 |
| [MBR0530 → B5819W diode swap](#mbr0530--b5819w-diode-swap) | dropped 2026-11-12: feeders bill per line, Basic included | −~€2.75/order, withdrawn | B5819W C8598 Basic tier, 621k stock, $0.029 | 2026-07-23 |
| [C98192 → C440198 capacitor swap](#c98192--c440198-capacitor-swap) | dropped 2026-11-12: no spare parts to validate, and no feeder saving | −~€2.75/order, withdrawn | C440198 10µF 50V X5R 0805 Basic, 2.4M stock | 2026-07-23 |
| [Production-copper trim](#production-copper-trim) | taken, 2026-11-12: all bench copper except SW1/SW2 | −~€1–6/order, mainly routing room | — | — |
| [Order quantity](#order-quantity) | none | qty 15–20 takes unit cost from ~€51 to ~€20–25 | ~€78/order fixed | 2026-07-22 |
| [32k load caps](#32k-load-caps) | not taken, 2026-11-12; load-cap bench test on a retired board (`BRINGUP.md`) | re-centre the fleet's shared slow offset | three FC-135 rates all negative, 2026-08-23 ([clock-drift.md](../../docs/clock-drift.md#fc-135-first-record-bias-and-load-cap-hypothesis-2026-08-23)) | 2026-08-23 |
| [J1 to LDO series drop](#j1-to-ldo-series-drop) | a multimeter reading across the path under load | — | unmeasured | — |

## Research per candidate

None of these was taken for rev A.

### Panel readback (SDO)

Whether a panel can answer the host depends on its controller, not on this
board. The per-controller findings, the UC8151 probe on board 2 (2026-08-05)
and the T81's untested position are in
[`../datasheets/README.md`](../datasheets/README.md). What matters for a rev
B: the LUT consequence of the T81's failed read is fixed in firmware since
2026-08-11 (upstream's guarded 20–30 °C fallback, then the BMP581 value fed in
directly), and a calibrated ambient reading beats any readback of a
self-heating die. Neither 3-wire mode (a 9-bit protocol GxEPD2's 4-wire path
does not implement) nor an SDO on the FPC buys anything a rev B should pay
for. A probe is still worth running for the cross-check alone:
`display_probe_readback()` behind `EPD_PROBE`.

### Board shrink east, 48×35 → 47×35 or further

J4's mouth is at x46.40, already 1.60mm inboard of the east edge, and there is
no copper east of x46.0 (easternmost feature: the GND via at (45.60, 28.25)).
The binding constraint on the 48.0 edge is **H1**, not J4: a ⌀2.2 hole at (45.8,
2.2) with the R2.2 corner arc concentric with it, giving a uniform 1.100mm ring
of FR4 around the corner. Shrinking means moving H1 west with the edge and
re-centring both east corner arcs — the FR4 ring survives at 1.100mm, but H1's
⌀4.993 screw-head keepout then overlaps Q1's courtyard by 0.806mm. No fab saving
(1680 → 1645mm² is the same JLC tier), so this is only worth doing as part of a
placement pass that gives Q1 somewhere to go. Study, scripts and renders:
`out/east-shave/`.

Superseded by the re-layout. Disputed 2026-11-12, not re-proved: C24 at (45.6,
27.3) has pads reaching x46.325, so copper does exist east of x46.0. The ⌀4.993
figure is the bounding box of H1's courtyard circle, and the footprint's M2
head marker is ⌀4.4. The 0.806mm overlap is measured to the bounding box of
Q1's courtyard; against the courtyard outline the audit read about 0.04mm.

### Q1 to H1 screw-head keepout

Q1 clears H1's ⌀4.993 screw-head keepout by only 0.105mm on the
current board (nearest Q1 courtyard corner (43.345, 3.062) is 2.602mm from
H1's centre). Independent of any shrink; worth a deliberate look in a rev B
placement pass.

Superseded by the re-layout. Disputed 2026-11-12, not re-proved: (43.345,
3.062) is a corner of the courtyard's bounding box. The audit read the nearest
point of the courtyard outline at (43.295, 4.142), 3.170mm from H1's centre,
which is about 0.67mm clear of the same keepout. Nothing in `verify/` checks a
courtyard against a mounting-hole keepout, so rev B adds that check.

### USB connector-segment symmetry

`USB_D+`/`USB_D-` (U3→U1) are matched to 0.024mm, but the connector segment is
not: D+ is daisy-chained *through* B6 to A6 (a series node, not a tap) while D-
gets a balanced tee, so end-to-end skew is +2.31mm (B-row mated) or +5.21mm
(A-row). 1.90mm of that is pure USBLC6 pinout — pins 1 and 3 sit 1.90mm apart on
the same SOT-23-6 edge — and would vanish for free by swapping which (symmetric)
channel carries which polarity. Irrelevant at the C6's 12 Mbps full speed (~31ps
against an 83,333ps bit period, 4–20ns edges); it would start to matter only if
this path ever carried High Speed.

Superseded by the re-layout, which takes the channel swap for free.

### Sensor placement against heat sources

Edge-to-edge courtyard gaps:

| heat source | → U5 (fitted) | → U6 (DNP alt) |
|---|---|---|
| U1 ESP32-C6 module | 2.25mm | 4.25mm |
| U2 RT9080 LDO | 4.90mm | 3.00mm |
| U4 MCP73831 charger | 36.8mm | 38.0mm |

Disputed 2026-11-12, not re-proved: the audit read U5 → U1 at about 0.46mm,
not 2.25mm, which agrees with the 0.45mm of headroom quoted further down. The
other five cells agreed within 0.25mm.

Populating U6 instead of U5 gains 2.0mm from the module and gives back 1.9mm
to the LDO, so as a thermal move it is close to a wash — the obvious "put the
default sensor at the far site" is not obviously an improvement.

Which source matters depends on the mode, and duty cycle dominates the
arithmetic (all figures below are calculated, none measured):
- **Charging**: (5.0−3.7)V × 100mA ≈ **130mW continuous** at U4 for the whole
  CC phase — much the largest steady source, and 37mm from both sites, so it
  reaches the die as whole-board bulk warming through the pour rather than as
  a local gradient. **Sensor placement cannot fix this one**; a thermal moat,
  a lower charge current, or suppressing/flagging readings while charging are
  the levers.
- **Deployed on battery**: the CPU is awake ~1s per wake, so ~100mW while
  awake time-averages to single-digit mW, and the LDO is sub-mW. Nothing here
  needs fixing — this is the mode the device actually lives in.
- **Parked on USB** (the service window, `BRINGUP.md` Phase 3):
  the CPU is continuously awake, ~100mW at 2.25mm, plus ~50mW at the LDO
  (1.7V drop at ~30mA) 3–5mm away. This is the mode where local placement
  would actually pay, and it is a bench mode, not a deployment one.

The no-pour keep-outs under both sensors already remove the plane coupling
(Bosch thermal-fidelity guidance) but buy no distance.

**There is no usable measurement yet.** Board 1's 33.9°C-vs-29.8°C is not
evidence: it mixes bench sun, USB self-heat and the operator's fingers on the
board (it decayed afterwards). Get a clean equilibrium delta per mode before
anyone moves a footprint — `BRINGUP.md` Phase 3.

One figure with an ambient reading exists, and it is not an equilibrium delta:
board 2 read 32.57°C against about 26°C ambient on USB with the pack charging,
2026-08-11 (`../../docs/notes.md`). Rev B places U4 and U2 at the far end of
the outline from U5 and isolates the sensor with a slot or a copper neck.

If placement is revisited, the target is a site far from **both** U1 and U2 —
the south/south-west edge — not U6's slot. Note a literal U5/U6 coordinate
swap is infeasible anyway: U6's courtyard is 3.5mm square against U5's 2.2mm,
and the northern slot has 0.45mm of headroom with the antenna keep-out and C12
boxing it in, so it wants a re-flow of the sensor picket (U5/U6 +
C12/C13/C26/C27), which is also what would let both move away from the LDO.
Rev A can still bound the U1-proximity term on its own: the sites are
populate-exactly-one and the driver reads the chip ID (0x50/0x51), so a board
built with U6 gives an A/B on the same rig (confounded by the different package
and die-to-pad path). Boards 1–4 were factory-assembled with U5, so only bare
board 5 can take U6. Two vias and a trace run under the U6 land
(`archive/rev-a/review-kicad-happy.md`, deferred row), which Bosch's
guidance forbids. Needs a BMP585 (C18184976). Rev B deletes the U6 site, so this A/B is a rev A
exercise only.

### Thermal model of the sensor bridge, 2026-11-12

The model puts the routed rev B sensor at +6.4 K on USB with the pack
charging, against the +6.5 K it is calibrated to on rev A. Every figure in this
section is a model estimate.

Conditions: `verify/thermal.py`, a 2D steady-state sheet model with one film
coefficient. The fit is h = 8.14 W/m²K per face, from the board 2 reading of
2026-08-11 taken as a steady-state rise. Sources are estimates: U4 130 mW, U1
53 mW, U2 22 mW, R4 9 mW, D1 5 mW, D2 5 mW. Charge current, pack voltage and
time on USB were not recorded for that reading.

| Rev B case | U5 rise, K |
|---|---|
| No copper across the bridge (not functional) | 5.5 |
| Planes cut, four 0.2 mm tracks | 6.3 |
| In1 GND strip under three 0.2 mm F.Cu tracks, as routed at `3daba41` | **6.4** |
| In1 continuous onto the island, three tracks | 6.6 |
| Four layers solid across, island poured | 6.9 |
| Slot filled with bare FR4, four tracks | 6.8 |
| As routed, charger off (U4 = 0), before bridge copper | 2.5 |

The functional bridge options span 0.6 K, so the bridge was chosen for its I2C
return path. The slot is worth about 0.5 K. The four copper layers make the
board nearly isothermal, so U5 follows the board mean.

Warm-up, laminate and copper heat capacity only: the board mean reaches 50% of
its rise at 129 s and U5 at about 180 s. On rev A the model gives 132 s and
156 s. Parts, battery and panel add heat capacity, so these times are lower
bounds.

Open:
- Rev A rise against time since plug-in, to equilibrium, with charge current.
  The model has rev A at 3.7 K after 180 s, so a reading taken early
  understates the steady-state rise and the fitted h.
- Rev B measured rise at first article.
- Enclosure, panel and battery are not modelled.

### GND reference under the USB path

Opposite-layer pour coverage is 16.8% / 0.0% / 2.4% / 0.0% across the four USB
nets against 28%/40% board-wide — the 0.5mm zone clearance starves the pour out
in the dense x18–27, y6.7–15 window. The long D+ vertical crosses six foreign
nets on B.Cu in 4.9mm and the two western signal vias have no GND stitch within
4mm. Acceptable at full speed and the EPD boost switching nodes are not among
the crossings, but it is the condition the path runs in.

Superseded by the re-layout. Rev B reports pour coverage under the USB and
booster nets against these figures, and the layer-count gate exists largely
because of them.

### Key presses on silkscreen

It would make it obvious how to recover. Especially: download mode, restarting
firmware, as those are not software defined. The shutdown sequence would be
interesting as well but might not be a good idea as it could change.

### 32k load caps

Filed 2026-08-23 from the FC-135 harvest: the three rates are all negative,
which a symmetric initial tolerance would not produce. The bench test (a few
pF across one crystal leg on a retired board, re-measure the rate) is a
[`BRINGUP.md`](BRINGUP.md) item, and the order-of-magnitude pulling argument
is in
[clock-drift.md](../../docs/clock-drift.md#fc-135-first-record-bias-and-load-cap-hypothesis-2026-08-23).
The trim is conditional on that test confirming the slope.

Not taken for rev B. The test needs capacitors that are not on hand, and the
offset depends on rev A's stray capacitance, which new copper changes. C10/C11
stay 20pF and the rates are re-measured on rev B before any trim.

### J1 to LDO series drop

Unmeasured. The open-items table in `../../docs/notes.md` files it as the
reason the BOD edge moved 270 mV. The logbook holds any rev B part change on
this path until the drop is measured. Filed 2026-11-12.

## Layout constraints for the re-layout (looked up 2026-11-12)

Fab and vendor figures the placement study works to. Each is quoted from the
source named; none is measured.

| Constraint | Figure | Source |
|---|---|---|
| Solder mask bridge, white mask, 1oz | 0.13mm minimum | JLC PCB capabilities page |
| Mask opening to neighbouring trace | 0.09mm minimum | same |
| Tented via hole | 0.4mm or less preferred, 0.5mm maximum | JLC via-covering article, updated 2026-11-10 |
| Plugged via to a mask opening | 0.35mm minimum, so plugging is not usable beside pads | same |
| Via hole to track | 0.2mm | JLC PCB capabilities page |
| Non-plated slot width | 1.0mm minimum | same |
| Standard PCBA single board | **70×70mm minimum**, edge rails and fiducials necessary | JLC assembly capabilities page |
| Antenna placement | antenna outside the base board, feed point close to the board edge; not in the board centre with cut-outs on four sides | ESP32-C6 Hardware Design Guidelines, "Positioning a Module on a Base Board" |
| Antenna clearance | at least 15mm in all directions, stated for the housing | same |
| U1 ground pad | soldering it "is not a must"; it improves thermal performance | ESP32-C6-MINI-1 datasheet v1.5 (2026-06-16), section 9 |
| 32k crystal traces | no vias on the clock traces; load capacitors on the two sides of the crystal; no signal trace under it | Hardware Design Guidelines, "Crystal" |
| 32k crystal ESR | 70kΩ maximum | datasheet v1.5, figure 9-1 |

Consequences. Tented vias are the via covering, and a dog-bone via needs 0.13mm
of mask between its annulus and the pad opening. JLC already grew rev A's panel
to 70×71mm (`ORDERING.md` §8), so a smaller board changes neither the panel JLC
builds nor its price. The no-via rule on the clock traces puts Y1 on U1's layer
beside pins 12 and 13; rev A has a via in each crystal pad. The guidelines'
placement figure ticks two of five positions. Both put the module at a board
corner with the antenna overhanging the edge and the feed point on the corner
side. Mid-edge positions and the corner with the feed point inboard are not
ticked. The keep-out figure gives the antenna strip as 6.00mm deep. It allows
the board edge at most 2mm beyond the feed-point side and at most 1mm beyond the
antenna tip, and it wants at least 15mm clear of board on the far side of the
antenna. Rev A's module sits mid-edge on the west side with the antenna over the
board. Figures read 2026-11-12 from
`_images/esp32c6-module-place-on-base-board-right.png` and
`_images/esp32c6-module-clearance.png` on the guidelines page.

## Bare-PCB quotes, 2026-11-12

A 2-layer board without filled vias is €48.80 cheaper per order than rev A's
build at qty 5, and the filled-via charge is close to flat with quantity. A
4-layer board costs €15.69 more than that at qty 10.

Conditions: jlcpcb.com quote form, rev A panel gerbers (detected 71×70mm),
FR-4 1.6mm, white mask, 1oz, 0.3mm via, 3-day build, web price before shipping
and coupons. Read from the operator's screenshots, which are not archived.

| # | Layers | Finish | Via covering | Qty | Price | Lines |
|---|---|---|---|---|---|---|
| 1 | 2 | OSP | tented | 5 | €3.60 | base 3.60 |
| 2 | 2 | ENIG | tented | 5 | €19.08 | base 3.60, ENIG 15.48 |
| 3 | 2 | ENIG | epoxy filled & capped | 5 | €67.88 | base 3.60, ENIG 15.48, via covering 45.77, via plating 3.03 |
| 4 | 2 | ENIG | tented | 10 | €20.43 | base 4.50, ENIG 15.93 |
| 5 | 2 | ENIG | epoxy filled & capped | 10 | €70.40 | base 4.50, ENIG 15.93, via covering 46.88, via plating 3.09 |
| 6 | 2 | ENIG | tented | 20 | €29.25 | engineering 3.60, board 8.64, ENIG 17.01 |
| 7 | 2 | ENIG | epoxy filled & capped | 20 | €81.55 | engineering 3.60, board 8.64, ENIG 17.01, via covering 49.10, via plating 3.20 |
| 8 | 4 | HASL | plugged | 10 | €20.19 | base 12.60, colour 4.50, via plating 3.09 |
| 9 | 4 | ENIG | plugged | 10 | €36.12 | base 12.60, ENIG 15.93, colour 4.50, via plating 3.09 |

| Derived | Qty 5 | Qty 10 | Qty 20 |
|---|---|---|---|
| Filled vias over tented, 2-layer ENIG | **€48.80** | €49.97 | €52.30 |
| The same per board | €9.76 | €5.00 | €2.62 |
| 4-layer over 2-layer, tented or plugged, ENIG | unmeasured | €15.69 | unmeasured |

Filled vias force the "Horizontal Electroless Copper Plating" line. Quote 9
carries that line too, and whether a 4-layer board needs it is unchecked, so
the 4-layer premium is €12.60 without it. The 4-layer form greys out "Tented"
and defaults to "Plugged". It charges €4.50 for white mask, which the 2-layer
form does not. JLC's via-covering article says a via closer than 0.35mm to a
pad cannot be plugged with ink.

Open:
- 4-layer at qty 20; qty 5 is in `ORDERING.md` §8, 2026-11-13;
- what JLC does with a 4-layer via that sits closer than 0.35mm to a pad.

## Order estimate against the €150 threshold, 2026-11-12

Estimate, not a quote: neither layer count fits under €150 at 4 assembled
boards before a coupon. Assembly overhead decides it, not the layer count.

Basis: the 2026-07-20 itemised quote (`ORDERING.md` §8) for the assembly lines,
with feeders rescaled to 32 parts at €1.336, and today's bare-PCB quotes. The
4-layer qty 5 price is taken as the qty 10 price. Components are held at the
rev A €49.62; the three deleted parts are worth cents. The rev B rows include
the €2.58 depanel line, which the rev A quote total left out.

| Build, 5 PCBs | PCB | Assembly + depanel | Total |
|---|---|---|---|
| Rev A as quoted, 4 assembled, without depanel | 64.49 | 140.46 | 204.94 |
| 2-layer tented, 4 assembled | 19.08 | 139.04 | 158 |
| 4-layer white, 4 assembled | 36.12 | 139.04 | **175** |
| 4-layer white, 3 assembled | 36.12 | 123.77 | 160 |
| 4-layer white, 2 assembled | 36.12 | 108.50 | 145 |

Each assembled board carries about €12.41 of components and €2.87 of X-ray.
Levers on a 4-layer order, each an estimate: green mask −€4.50, no
electroless-plating line −€3.09 if the form accepts it, no confirm fees −€1.30.
Rev A used a €17.46 coupon, and the quote form showed €27 and €18 coupons on
2026-11-12 with their conditions unread.

Open:
- whether JLC measures the threshold before or after a coupon, and in which
  currency: `ORDERING.md` records the cheap shipping line as capped at $150
  and the import rule at €150;
- whether JLC collects VAT at checkout under the threshold. `ORDERING.md` says
  so of LCSC and DigiKey, not of JLC;
- answered 2026-11-13: the 4-layer quote with the assembly dialog is in
  `ORDERING.md` §8.

## Cost reduction (researched 2026-07-22)


Baseline: the €204.94 qty 5 PCB / 4 assembled itemised quote in ORDERING.md §8.
The order landed at €273.93 (€211.93 JLC invoice 2026-07-27 + €62.00 DHL) ≈
€68.50/assembled board — breakdown in ORDERING.md; the per-unit analysis below
reasons from the quote. Three structural facts frame everything: **Economy PCBA
is unreachable regardless of PCB options** (U1 and U5 are Standard-PCBA-only
parts, both locked; Economy is also single-sided-placement, ≤50pcs), **X-Ray is
mandatory** for U5's LGA and U1's shield (tiered per inspected piece — $1.57/pc
at 1–10; the €11.46 ≈ 2 parts × 4 boards — so it scales with quantity, it is not
a flat order fee), and **no wireless SoC or environmental sensor exists in the
JLC Basic tier at all** (verified 2026-07-23: Basic-filtered library probes for
ESP32/ESP8266/nRF/BL602/ W800/CH57x/CC25xx/RTL87xx all return zero) — so
feeder-fee optimisation is small-bore and the real levers are POFV, quantity,
and BOM-line count. Tier/stock facts below re-verified 2026-07-23 against JLC's
own part API (`getComponentDetail`); fee-policy facts against jlcpcb.com's live
assembly-price page. The order dialog remains ground truth at order time.

### POFV removal by re-route

Not a touch-up: a full via audit of the committed board found **81 vias in
solderable pads** (independently reproduced 2026-07-23 with a pcbnew
script: 84 via centres in mask-open SMD pads, 81 excluding the JP2/3/5
copper-jumper pads) — via-in-pad is the board's core 2-layer escape
strategy.
~50 have a legal dog-bone spot against today's copper (FPC-east fanout
column, central EPD-driver discretes, all GND stitches); **26 are
hard-boxed** with no clear spot within 1mm — dominated by 12 ESP32-C6 module
pads (0.4mm pads narrower than the 0.6mm via; U1 is the MINI-1 module, not a
QFN, and 16 of its pads carry a via per the 2026-11-12 audit), the 32k crystal pair, the
sensor pins, and the USB-C VBUS/CC joints. J4 (0.5mm FPC) and U5 (LGA)
are already via-in-pad-free, so nothing is geometrically impossible.
Opportunity cost: days — grow the outline (free up to JLC's 100×100mm
tier), re-place the west/module cluster, re-route essentially from scratch,
full-severity DRC again, and a fresh first-article risk. Best bundled
with the Q1/H1 placement pass above and the production-copper trim below
(the freed bench-pad corridors are exactly where the dog-bones must go).
Before committing to it, confirm POFV is a flat charge vs qty (quote at
5/10/20) — if flat, large orders amortise it and weaken the case. The
scaling is not documented anywhere public (checked 2026-07-23: JLC's
extra-charges article doesn't list POFV; the only official pricing fact
is that POFV is free on 6–20-layer boards, paid on 2/4-layer), so the
quote calculator is the only oracle.

### Panel-lock BOM collapse

Locking the panel family to the proven 10µH/0.47Ω config deletes L2 (47µH,
Extended), R15 (2.2Ω) and R16 (3Ω) plus their placements; JP2–JP6 are
copper-only and can stay. Opportunity cost: the board loses the
GDEH0576T81-datasheet booster option (47µH + 2.2Ω RESE) and the 3Ω SSD16xx leg —
fine iff the panel choice is final; the copper jumpers keep a hand-solder escape
hatch. **The evidence this was waiting on landed 2026-08-11: no sag.** PREVGH
+20.031 V and PREVGL −19.380 V, means repeating to 20 mV and 73 mV
across refreshes, both flat for the whole ~3.03 s drive of the **LUT 235
waveform** — the heaviest the T81 can be given — on the factory JP2/JP5 bridges
with nothing reworked. A pump short of the load would decay across that window;
neither rail does. With GDEM0154I61, GDEY0213M21 and now the T81 all working on
the universal config, the datasheet pair is margin nothing has needed. Numbers
and the two limits (measured ahead of the panel's internal regulation; 10 Hz
sees nothing under ~100 ms) in `../../docs/notes.md`.

The logbook entry labels the probed pads C5 and C11. Those are DESPI-C02
designators. On rev A, PREVGH and PREVGL sit on C17 and C18 (TP6 and TP7), C5
is the VBUS capacitor and C11 a 32k load capacitor. Which pad was probed is not
recorded.

### MBR0530 → B5819W diode swap

Same
SOD-123 package, 40V/1A vs 30V/0.5A. Verified 2026-07-23 via the JLC
part API: **Basic tier, 621k stock, $0.029** (MBR0530 C5204746 confirmed
Extended). Vf 600mV@1A vs 500mV@500mA costs a hair of refresh
efficiency; reverse leakage is irrelevant (the whole booster hangs off
gated EPD_VCC). Caveat: the −€2.75 assumes the per-Extended-line feeder
billing the 2026-07-20 quote exhibited — under JLC's *documented*
Standard-PCBA policy ($1.50 × every unique line, Basic included) the
swap is feeder-neutral and saves only pennies of part cost. Resolve the
feeder question (ORDERING.md §3/§4) before counting this saving.

Resolved 2026-11-12: the documented policy is the one that billed rev A
([feeder billing](#feeder-billing-resolved-2026-11-12)). The swap is
feeder-neutral and is dropped.

### C98192 → C440198 capacitor swap

C98192 (4.7µF/50V, 10 placements, one Extended line) → C440198 is a
candidate Basic swap: −~€2.75/order, with the same feeder caveat as the diode
swap. There is no Basic 4.7µF ≥50V 0805 (verified 2026-07-23; the only Basic 4.7µF
0805 is 25V), but **C440198 10µF 50V X5R 0805 is Basic** with 2.4M stock.
The ten placements are C5 and C30 (VBUS), C6 (VBAT) and the booster's C16–C20,
C23 and C24, per `bom/thermometer-c6-bom.csv`; C21 and C22 are 1µF parts and not in
the swap. Doubling them needs booster
re-validation (startup surge, pump timing) — try only with a bench board to
compare against, and mind X5R DC-bias derating at the ~22V rails is similar for
both parts.

### Production-copper trim

The board already carries its debug features as DNP/copper-only (J5, J2, JP1–6,
all TPs, R9, U6), so they cost nothing at assembly. What a production variant
can still cut: SW1/SW2 → tweezer-shortable pads (keeps the unbrick path —
USB-Serial-JTAG download works but the device deep-sleeps ~99% of the time, so a
physical BOOT-at-power-on path is worth keeping in some form) and D3 (status is
the EPD's job). D3 stays on rev B: firmware blinks it on an EPD fault
(`src/Thermometer.cpp`), the one state the panel cannot report. Keep D1:
CHG_STAT reaches no GPIO, so it is the only charge indication. The real value is
deleting TP/J5/J2/U6 copper in the same pass — TP7 alone pinches the B.Cu
channel south of the booster to a 0.30mm slot, and the bench pads impose 2.1mm
HV keepout walls — which is exactly the room the POFV dog-bones need.
Opportunity cost: the PPK2 bench procedures in `README.md` stop working on that
variant; only strip after the rev-A first-article campaign is done.

### Order quantity

~€78/order is fixed (setup 22.32, feeders 46.75, stencil 7.17, confirm
fees 1.30); X-Ray (€11.46) is tiered per inspected piece so it shrinks
per-board with volume but never disappears. At qty 4 assembled that is
~€20–23/board of pure overhead. Qty 15–20 takes unit cost from ~€51 to
~€20–25 with the design untouched (modulo how POFV scales — see above).

Ruled out, with reasons (don't re-research):

- **SoC alternatives — U1 stays.** Requirements bar (docs/notes.md): hold
  the 14–16µA system deep-sleep floor, sample I2C every 60s in deep sleep
  at ~50nA average without booting the HP core (LP core), 32.768kHz XTAL,
  WiFi. ESP32-C3/C2/ESP8685/ESP8266/BL602/W800 all fail the LP-sampling
  bar (no LP/ULP coprocessor; ESP8266 also ~20µA floor) and save ≤€1.
  Nordic nRF52x has best-in-class sleep and a CPU-off TWIM sampling path
  but is BLE-only — fails WiFi outright. Bare ESP32-C6FH4 saves ~$0.5 and
  costs antenna design + modular RF certification. No wireless part is
  Basic tier, so there is no feeder-fee escape either.
- **Sensor alternatives — U5 stays.** BMP581 is ~$1.44 at LCSC ($2.35–3.03
  through JLC assembly) — already the cheapest pressure-capable part that
  passes the power bar (~0.5µA standby, ~3µC/forced reading). BMP390L costs *more* (~$5) despite the
  existing driver; BMP280 saves pennies and is equally Standard-only.
  SHT40 is the standout if pressure were expendable (80nA, ~2.4µC, ±0.2°C,
  ~$1.3) but its Economy-capability is moot (U1 forces Standard) and it
  drops pressure. AHT20/21 fail per-reading energy (~80ms conversions);
  MCP9808 (~50µC/reading at 0.1°C res), STTS22H (1.75µA standby), LM75B
  (±2°C) all fail the bars. An NTC divider (~$0.01, GPIO-gated → zero
  standby, like the battery divider) passes the power bars trivially but
  is ±0.5–1°C uncalibrated (±0.2–0.3°C with single-point cal), needs C6
  SAR ADC characterisation to reach 0.1°C resolution, and drops pressure.
- **ENIG stays** (€14.84): the locked 0.5mm-pitch LGA and FPC sit at JLC's
  0.20mm HASL clearance floor, and dropping it cannot unlock Economy
  anyway. **X-Ray stays**: mandatory for LGA. **D1, USBLC6, Q6, Y1 stay**:
  charge indication, ESD, reverse-battery survival and timekeeping are
  functionality, and each saves pennies at best.

Net: cheap wins (panel lock + diode swap + production trim) ≈ €15–25/order
with rev-A-class effort; the POFV rev B adds ~€44/order more but is a real
re-layout; quantity halves unit cost on its own. The diode swap's share of that
figure is withdrawn, see below.

### Feeder billing, resolved 2026-11-12

Rev A was billed one feeder per unique part line, Basic included. Deleting or
merging a BOM line saves about €1.34 per order ($1.53 at the quote's rate,
derived). Moving a line from Extended to Basic saves only part cost.

| Model | Lines × rate | Implied USD/EUR against €46.75 |
|---|---|---|
| Standard PCBA, every line | 35 × $1.53 | **1.1455** |
| Economic PCBA, Extended only | 17 × $3.07 | 1.1164 |
| Setup fee, for reference | $25.56 against €22.32 | 1.1452 |
| Stencil, for reference | $8.21 against €7.17 | 1.1450 |

Source: USD rates from jlcpcb.com/help/article/pcb-assembly-price, last updated
2026-10-22, read 2026-11-12. EUR figures and the 35 billed parts from the
2026-07-20 quote in `ORDERING.md` §8. The check assumes the USD rates did not
change between the quote and the page. The page gives the fee as "Per system"
and does not define the unit; per unique line is the reading the quote fits.
