# Rev B status

Rev B is designed, routed and gate-clean. **It is not ordered.** The board to
order from is `3539021`. `make gate` passes on it (2026-12-23); `make fab` last
ran at `6487669`. How the board is wired: [`REV-B.md`](REV-B.md). The
investigations behind each line here:
[design log](archive/rev-b/design-log.md).

Contents: [before ordering](#before-ordering) ·
[pins to test](#pins-that-rev-b-reuses) · [scope](#scope) · [layout](#layout) ·
[open items](#open-items)

## Before ordering

Four items can change a part, a footprint or a pin, so they close before the
order. Firmware can fix anything else still open. The RF network's part values
are the exception: they need a rev B board to tune.

| Item | State | Detail |
|---|---|---|
| VBUS back-feed | cause found; the firmware fix `7e6822b` is confirmed on rev A board 1. Taking U3 pin 5 off VBUS, a copper change, is undecided | [log](archive/rev-b/design-log.md#vbus-back-feed-on-battery-2026-12-22) |
| Sleep-floor gap | 1.7 to 2.5 µA of rev A's floor unattributed (estimate); D2 is cleared at room temperature and the panel is ruled out | [log](archive/rev-b/design-log.md#sleep-floor-gap) |
| Pins that rev B reuses | untested | [below](#pins-that-rev-b-reuses) |
| Schematic review, four part changes | R5 taken, R12 stays; U3 pin 5 and R22 undecided | [log](archive/rev-b/design-log.md#schematic-review-2026-12-22) |

[`ORDERING.md`](ORDERING.md) also has to be rewritten for this board first. Its
settings are rev A's.

## Pins that rev B reuses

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

## Scope

Decided 2026-11-12, radio and buttons added 2026-12-17. Goals: lower cost, a
smaller board, and removal of parts rev A did not need. Dates and reasons per
row: [design log](archive/rev-b/design-log.md#scope-decided-2026-11-12).

| Item | Rev B |
|---|---|
| Outline | 53.5×32mm rectangle, R2.2 corners, holes NW and SE |
| Layers | 4: F.Cu parts and signals, In1 and In2 GND, B.Cu second signal layer and GND pour |
| Vias | none in a signal pad, POFV dropped; GND vias in U1's ground pad stay allowed |
| Radio and buttons | SX1231H, wire antenna land, three buttons on GPIO5; an optional thermostat function |
| Booster | fixed at R14 0.47Ω and L1 10µH; L2, R15, R16 and JP2–JP6 deleted |
| Bench access | JP1, J2, J5 and the rev A test points deleted; nineteen bare pads instead |
| Sensor | BMP581 only, on a slotted island in the NE corner; the BMP585 site is deleted |
| GPIO8 | 10k pull-up added for download boot |
| Charger input cap | C30 4.7µF/50V added beside U4 |
| Unchanged | D2 SS14, D3, D4–D6 MBR0530, C98192 capacitors, C10/C11 20pF |
| Not fitted | D7 and R9, footprints kept |
| 2.4GHz antenna | on board, mid west edge as on rev A |
| Connectors | panel socket centred on the east edge; battery and USB on the south edge |

The RFM69CW module variant of the radio is parked in
`local/rev-b-rfm69cw-module/`, not in git.

## Layout

Fully routed since 2026-12-17. As of `6ec65fa`: 102 placements, 49 BOM lines, 149
vias, 0 DRC violations and 0 unconnected on the 4-layer board and on the 2-layer
pricing variant. Full table, placement notes and conditions:
[design log](archive/rev-b/design-log.md#discrete-radio-and-new-outline-2026-12-17).

## Open items

### Radio

- The antenna match is untuned. The values are the reference design's, on a
  different stack-up and with a wire antenna.
- In1 is solid under AE1. The shunt capacitance it adds at the antenna node
  is unmeasured; 1 pF would cost 0.16 dB
  ([simulations](archive/rev-b/design-log.md#simulations-2026-12-22)).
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

### Layout and thermal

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
- User review of the routed board in the GUI (filed 2026-11-13, before the
  radio layout).
- Rev A self-heat against time since plug-in, to recalibrate the model.
- Untried, from SNOA967A: hatched GND planes on the main board (2.1), a bare
  copper patch on the island (2.1), a 0.8 mm board (2.6).

### Ordering and first article

- Stock at JLC on 2026-12-16: SX1231HIMLTRT C3606792 8 pieces, SX1231IMLTRT
  C2654649 10 pieces. Other distributors were not checked. The two pin
  tables are identical (both datasheets, compared 2026-12-17), and this
  board leaves PA_BOOST and RXTX open, so either part fits.
- C25768 for the 22k part is unverified.
- The placement rotations of U7 and Y2 are medium confidence: pad geometry
  against JLC's footprints gives 0 for both
  (`archive/proofs/u7-y2-cpl-rotation/`). U7 carried 270 until then. No JLC
  preview was walked for the new placement.
- The bare-PCB quotes and the order estimate in the design log are for 45×32mm.
- `ORDERING.md` and the first-article plan do not cover the radio.
- `out/hand/` predates this layout.
- `ORDERING.md` rewritten for 4 layers and plugged vias.
- Rev B first-article plan in `BRINGUP.md`: floor, refresh, RSSI against rev A,
  32k rate, self-heat on USB. A nylon screw at H1 is advised, since the hole is
  about 5 mm from the antenna's north end (filed 2026-11-13).
- LCSC stock check on the thin parts.
