# Heater control validation log

What has been proven on hardware about [heater control](heater-control.md).
Flashes are logged as device-state rows in
[history-store-validation.md](history-store-validation.md), as for every build.

Addresses are the made-up `1234/00` unless an entry says otherwise. Pass anything
pasted from a decoder through `sanitize.py` from
[acova-x2d](https://github.com/antoinecellerier/acova-x2d) first.

## Results

| Question | Result | Entry |
|---|---|---|
| Radio answers and sleeps after boot | yes, version 24; lost at times: [SCK stuck high](#sck-stuck-high-xiao-rig-2026-12-20) | [first power](#first-power-xiao-rig-2026-12-19) |
| GPIO22 quiet at early boot (NSS) | untested | |
| Bursts decode with the unpowered panel on the bus | 8 of 8 sent, both copies | [first power](#first-power-xiao-rig-2026-12-19) |
| Bursts decode right after a panel refresh | untested | |
| Panel renders correctly with the radio fitted | yes, heat block included | [first power](#first-power-xiao-rig-2026-12-19) |
| Duration of a control step with a burst | 91.2 to 92.9 ms | [first power](#first-power-xiao-rig-2026-12-19) |
| Cycle timing on air over a few hours | 35 orders of 35 decoded, awake and from deep sleep | [awake](#three-hours-with-radio-module-1-xiao-rig-2026-12-20), [deep sleep](#deep-sleep-with-radio-module-1-xiao-rig-2026-12-20) |
| Sensor self-heating on USB on this rig | unmeasured | |
| Full-demand limit, hold and retry on the board | yes, awake on USB; replay 976 of 976 | [overnight](#overnight-on-usb-xiao-rig-2026-12-20) |
| Radio current: asleep, per order, per redraw | 0.14 to 0.21 uA on a bench-fed rail; 1.70 mC at -2 dBm, 3.0 mC at 10; 33 uC | [asleep and -2 dBm](#radio-on-a-bench-fed-3v3-rail-with-marks-and-sdr-xiao-rig-2026-12-21), [10 dBm](#radio-current-xiao-rig-2026-12-21) |
| Radio current with the board in deep sleep | 0.14 to 0.21 uA with SCK and MOSI held low; 140 to 175 uA without | [asleep](#radio-asleep-on-a-bench-fed-3v3-rail-xiao-rig-2026-12-21), [pin hold](#radio-pins-in-deep-sleep-xiao-rig-2026-12-21) |
| Battery charge of a wake that sends an order | **3.05 mC** at -2 dBm, the processor asleep on air; 4.22 mC awake | [asleep on air](#processor-asleep-through-a-burst-xiao-rig-2026-12-21) |
| Real heater follows | obeys fixed orders; control loop untested | [message test](#first-real-heater-message-test-2026-12-20) |

## Bench procedure, first power

One table per session, filled with what was observed.

| Gate | Expected | Observed | Date |
|---|---|---|---|
| Boot log, radio not wired | `Radio: boot guard: no radio, version 00` or `ff`, `! NORF` on the panel | | |
| Boot log, radio wired | `Radio: boot guard: asleep, version 24` | | |
| First burst, log | `Heat: sent on: ok` or `sent off: ok`, `took` near 90000 us | | |
| First burst, SDR (`x2d_live.py`) | both copies good, house `1234`, carrier near 868.35 MHz | | |
| Level burst | on the SDR 2 minutes after the first "on" | | |
| Panel refresh after a burst | clean frame, no noise | | |
| Reset during a burst | carrier gone after the restart | | |

## First power, XIAO rig, 2026-12-19

The radio sends and the SDR decodes it, but two boots out of five lost contact
with it, for at least 3 minutes in one of them. Rig `xiao-bigscreen-heat` on a
breadboard, USB power, no battery, RFM69CW module 2, no capacitors at the
module, 3.2 V across its supply pads (multimeter). Builds `e4fcba8` to
`6bc7e71`, listed in
[history-store-validation.md](history-store-validation.md#device-state). Logs:
`local/captures/heat-20261219/`, not in git.

| Measured | Value | n | Source |
|---|---|---|---|
| Bursts decoded, both copies good | **8 of 8** | 8 | `sdr-1234.txt` |
| Control step with a burst | 91.2 to 92.9 ms | 3 | `took` in `awake-run1.log`, `cycle.log` |
| Load to AutoMode flag down, 88.19 ms burst | 88.47 ms | 1 | `trace.log` |
| Flag down to sleep in RegOpMode | 195 to 337 us | 1 | `trace.log` |
| Attempts with the radio not answering | 4 | 4 | `boot.log`, `cycle.log` |
| Carrier at 868.35 MHz while it did not answer | none | 3 s | SDR spectrum, not kept |

- RegOpMode still reads transmit when the AutoMode flag drops. The driver took
  every good burst for a stuck one and sent it again until `6bc7e71`.
- The radio answered at boot, took all its settings, then failed during the
  buffer load. RegVersion read `ff` for at least 3 minutes, then `24` again with
  no change of firmware.
- In the second failure the panel stopped answering too: BUSY was never asserted.
  What failed is shared by both: SCK, MOSI, the supply or the SPI peripheral.
- Nothing moved the breadboard or its wires.
- The reading rose from 21.35 to 22.09 C in 7.5 minutes awake on USB. The board
  heats its sensor. Ambient was not logged, so there is no self-heating figure.

Temporary builds on the same evening looked for the cause, none of them with a
failure:

| Test | Result | Source |
|---|---|---|
| RegVersion every 50 ms, no bursts | 1901 of 1901 good | `contact.log` |
| Register and buffer patterns, panel off three ways and powered | no error | `bus.log` |
| Bursts sent between those patterns | 17 of 17 ok | `bus.log`, SDR |
| Ten boots with WiFi, sensor and panel, bursts refused by the airtime limit | 60 of 60 checks good | `diag01.log` to `diag10.log` |
| 14 minutes of bursts about 5 s apart, bus checked around each (2026-12-20) | 162 of 162 ok, 327 of 327 checks good | `soak2-bursts.log`, SDR |

Both supplies run along the breadboard rails: 3V3 from the XIAO reaches the panel
(10 cm), the sensor (25 cm) and the radio (15 cm); GND reaches the radio (13 cm),
the panel (25 cm) and the sensor (5 cm). The sensor kept reading through the
second failure. No single break in either rail stops the panel and the radio but
not the sensor.

Open: the cause of the two failures, left with D8 and D10 at the XIAO, its SPI
peripheral, or one device disturbing the lines; the same with capacitors fitted; a whole
cycle on air; a burst right after a panel refresh.

## SCK stuck high, XIAO rig, 2026-12-20

The radio went silent again at 00:25:55 because SCK (D8, GPIO19) read high
whatever the chip drove. Same rig and wiring as
[first power](#first-power-xiao-rig-2026-12-19), build `2cfd738-dirty` with
`-DHEAT_TARGET_C=22.3f` and a temporary bus check around each control step, awake
on USB. Nothing was being sent: the last burst was 2 minutes earlier.

| Check | Good, at boot | Failed |
|---|---|---|
| SCK driven low, then high | 0, 1 | **1, 1** |
| SCK with the internal pull-down | 0 | 1 |
| MOSI and MISO driven low, then high | 0, 1 | 0, 1 |
| NSS undriven (100k pull-up fitted) | 1 | 0 |
| RegVersion by SPI | `24` | `00` |
| RegVersion by plain GPIO, MISO pulled up, down | `24`, `24` | `ff`, `00` |

Source: `cycle2-sck-fault.log`, one boot. The first bad check had 90 bad reads of
100, so the fault set in during it. It lasted until logging stopped.

SCK stuck high explains why the panel failed along with the radio on 2026-12-19.
The SPI peripheral is ruled out: plain GPIO fails too. With USB unplugged minutes
later, a multimeter read open circuit (OL) from D8 to 3V3, range not recorded. So
the short had cleared, or the fault needs power.

| Candidate | For | Against |
|---|---|---|
| Intermittent short to 3V3 at radio module 2 | silent twice on other boards on 2026-12-19, without a panel (acova-x2d `docs/LOG.md`); NSS changed too | OL once unplugged |
| Radio or panel driving SCK high while powered | OL once unplugged | SCK is an input on both |
| Pad hold latched in the chip | gives the same SCK readings | nothing in `src/` or `ulp/` sets one; does not explain NSS; hold register not read |

Before the fault, "on", "level" and "off" of one cycle went out at t+0, t+124 and
t+400 s, all decoded by the SDR.

At the next power-up, 2026-12-20 10:31, SCK read low when driven low again, with
radio module 1 in place of module 2. Photos of module 2 show loose strands: one
almost bridges 3V3 and GND, another has 3V3 close to a part on the top side. None
was seen touching SCK.

Open: which of these it is; the hold register and the voltage on D8 during a fault;
why NSS lost its pull-up level; whether D8 survived
being driven low against it.

## Three hours with radio module 1, XIAO rig, 2026-12-20

No fault in 3 hours with module 1 in the same breadboard holes. Build
`363e89d-dirty` with `-DHEAT_TARGET_C=22.3f` and a temporary SCK watch, awake on
USB, 10:31 to 13:32.

| Measured | Value | Source |
|---|---|---|
| Bus checks good | **4305 of 4305** | `m1.log` |
| Orders sent and decoded, right frame and both copies | 13 of 13 | `m1-compare.txt` |
| Board clock against the host's | 0.4 % slow | fit over the 13 bursts, residuals up to 2.0 s |

This points to module 2 or its wires. The fault came within about an hour of
testing with module 2, but at irregular times, so it is not proof.

Open: module 2 again after its wires are redone.

## Deep sleep with radio module 1, XIAO rig, 2026-12-20

Orders go out from deep sleep and no SCK fault appeared in 3.75 hours. Build
`20fbc66-dirty` with `-DHEAT_TARGET_C=21.9f -DDISABLE_USB_WINDOW` and the same SCK
watch, USB power without a battery, 13:33 to 17:18.

| Measured | Value | Source |
|---|---|---|
| Orders decoded, both copies good | **22 of 22** | `sdr-1234-sleep.txt` |
| On-times in consecutive cycles, 15:33 to 16:32 | 8.1, 9.8, 11.6, 13.4 min | same |
| Bus checks after 15:33, faults | 36, 0 | `sleep-readout.log` |
| Power losses | 1, at 15:33:27 | `usb-events-sleep.txt` |

- A fault keeps the board awake for at least 30 s. It was never on USB for more
  than 8 s, so there was none before 15:33 either, where the count was lost.
- The host's USB hub disconnected at 15:33:27 and came back 4 s later. The board
  lost power with it and started cold, then sent "on" again.

Open: sleep current with the radio fitted; a battery or capacitor that carries the
board over such a gap.

## First real heater, message test, 2026-12-20

The room B heater obeyed this firmware through one wall. Temporary build with fixed
orders and no control loop, radio module 1, 868.350 MHz, 10 dBm, two copies. The
heater's own remote had no batteries and its `TH` light blinked (no remote heard).

| Order | Sent, SDR 2/2 | Heater, reported by the user |
|---|---|---|
| off | 17:32:48.8 | 17:32:55 a reaction; 17:33:17 `TH` steady, relay off |
| on | 17:33:48.9 | nothing reported |
| level comfort | 17:34:49.0 | 17:34:49 relay on |
| off | 17:35:49.1 | 17:35:49 relay off |

Source: `message-real.log`, `message-sdr.txt`. A dry run on the made-up address gave
the same four bursts. One run, the heater watched throughout.

This was a one-off exception to the rule in `.claude/rules/heat.md`. The control
loop has not driven a real heater: "Before a real heater" in
[heater-control.md](heater-control.md) is still open.

Open: whether "on" alone closes the relay once the heater knows its level; range
beyond one wall.

## Heating log on the board, 2026-12-20

XIAO on USB, `b06a43c-dirty`, radio module 1, made-up address. Run for 90 s, then
read back with `history.py backup`.

- Both restarts of the upload, all settings, the clock offset and three decisions
  came back: 12 records, none damaged. The replay gave the same three decisions.
- The first restart found no controller state, the second, 6 s later, kept it.
- The temperature archive had 3295 hourly records before and after the change of
  partition table.
- With a 22.9 C target in a 22.4 C room (`4e56642-dirty`), "on" went out at the first
  step and the level 2 minutes later, with no write refused.

Source: `local/captures/heat-20261220-log/`.

Open: deep sleep; a whole cycle and a sector change read back; a power loss; the
time and charge of a write.

## Overnight on USB, XIAO rig, 2026-12-20

The 6-hour limit, the hold at eco and the early retry all fired on the board, and
the replay gave the same 976 decisions.

XIAO on USB, `seeed_xiao_esp32c6_heat_debug`, `-DHEAT_COMFORT_C=22.9f`,
`4e56642-dirty`, radio module 1, made-up address, room B with its own heater off.
2026-12-20 19:08 to 2026-12-21 10:30 local. Read back with `history.py backup`,
decoded with the format-1 tools at `e218c5b`.

| Step | Log time | Room | Rule |
|---|---|---|---|
| 88 % on: full demand starts | 20:23:21 | 22.32 C | 80 % or more |
| hold at eco, `! NOHEAT` | 02:21:03 | 20.13 C | 6 h of the controller's clock |
| retry | 04:04:58 | 19.59 C | 0.5 C below 20.13 C |
| hold at eco again | 10:01:04 | 19.72 C | 6 h, 0.13 C gained since 04:04 |

| Figure | Value |
|---|---|
| Decisions, replayed the same | **976 of 976** |
| Orders sent, each reported ok | 65 |
| Records read back, none damaged | 1332, 326 of them clock |
| Controller clock against the wall clock | −7370 to −13784 ppm per 40 clock records, −10961 overall |
| Panel at 10:23 | `! NOHEAT`, target 16.0 C, heat 0 %, `tx62` |

Room A's heating came on at 09:00 and lifted room B by 1.5 C by 10:30. The gain
from where full demand began stayed under 0.5 C, so the limit held. The
controller's clock is the RTC timer. Awake on USB it ran fast, more so as the
room cooled, so its 6 hours were 5 h 56 min of wall time. A clock record is
written each time the offset moves by 1 s, which on USB was every 3 minutes.

Source: `local/captures/heat-20261221-overnight/` (`overnight-heat.bin`,
`show.txt`, `log.csv`, `replay.txt`).

Open: deep sleep; a power loss; the time and charge of a write; the 24-hour total
limit.

## Stack and chart read, XIAO rig, 2026-12-21

The main task never came within 4.5 KB of the end of its 8 KB stack, time sync and
full redraw included.

XIAO on USB, `seeed_xiao_esp32c6_heat_debug`, no flags, `0ebe61d-dirty`, radio
module 1, made-up address, first 4 minutes after the flash.

| Figure | Value | n |
|---|---|---|
| Main task stack never used, of 8192 B | **4688 B** | 45 wakes; 4736 B after the first |
| Read of the charts from the log | 2149 us, 2135 us | 2 redraws |

The first wake ran the time sync, a step with a burst, the chart read and a full
refresh. The lowest figure came at the second wake and held for the other 43.

Source: `local/captures/heat-20261221-overnight/ad08419-serial.log`.

Open: the stack in deep sleep.

## Radio current, XIAO rig, 2026-12-21

Asleep the radio draws about 1.8 uA. Each order costs 3.0 mC, almost all of it 87
ms at 28 to 40 mA.

PPK2 in ampere mode between the XIAO's 3V3 and the radio's supply, so the radio
module alone. XIAO awake on USB, `seeed_xiao_esp32c6_heat_debug`,
`-DHEAT_COMFORT_C=21.0f -DHEAT_COMFORT_START=660 -DHEAT_COMFORT_END=900`,
`4acc1b0-dirty`, radio module 1, made-up address. D0 on NSS, D1 on the panel's
power gate. 20 min at 100 kSps, 11:16 to 11:36 local.

| Figure | Value | n |
|---|---|---|
| Asleep, whole capture after boot | **1.76 uA** mean, 1.12 uA median | 1067 s |
| Asleep, 1 s means | 1.21 to 2.10 uA, rising over the run | 1106 |
| Order step: charge | 3.00 to 3.05 mC | 4 |
| Order step: above 1 mA | 90.1 to 91.8 ms, mean 33.3 mA, peaks 62.6 to 68.0 mA | 4 |
| Order step: SPI accesses on NSS | 72 | 4 |
| Order step: carrier on, carrier off, 10 us samples | 56 to 60 mA, 8 to 10 mA | 4 |
| Power-up: standby until the boot guard sleeps it | 1.37 mA for 330 ms, 488 uC | 1 |
| Each redraw, with no NSS activity | 31 uC, 0.53 s from 2.47 s after the panel powers up | 7 |
| The first redraw after power-up | 62 uC | 1 |

An order step opens with 3 ms near 1.35 mA, then 87 ms at 28 to 40 mA in 1 ms
means, then sleep.

Against the datasheet figures acova-x2d's battery estimate uses
(`docs/integration-battery.md` there):

| | Datasheet | Measured |
|---|---|---|
| Standby | 1.25 mA | 1.31 to 1.44 mA |
| Carrier off in a burst | 9 mA, a guess | 8 to 10 mA |
| Carrier on, +10 dBm | 33 mA, implied by the upper bound | 56 to 60 mA |
| One order, 2 copies | 1.9 to 2.9 mC | 3.0 mC |
| Asleep | 0.1 uA, 1 uA at most | 1.2 to 2.1 uA |

The order lands at the top of the estimate only because its upper bound counted
the transmit current for the whole burst: the carrier is on for half of it, at
nearly twice that current. Whether the module's matching or more output power
than set explains that is not known. The meter read -0.21 uA before the radio
had power, so the sleep figure is not an offset; it has no periodic peaks. The
radio draws during each redraw although NSS stays high. SCK and MOSI are shared
with the panel, so the likely cause is the frame upload clocking the radio's
pins; unproven. The rise in the sleep current over the run is not explained.

Estimate, not measured: 65 orders in the 15 h overnight run is about 100 a day,
or 0.3 C a day, and the sleep current about 0.15 C a day. The number of orders
follows the room and the schedule.

Source: `local/captures/radio-20261221/` (`radio-branch-usb.bin` and its sidecar,
`analysis.txt`, `boot.log`).

Open: the board on its battery in deep sleep; a power loss mid-order.

## Radio at -2 dBm, and its pins, XIAO rig, 2026-12-21

At -2 dBm an order costs 1.71 mC. Left undriven, the radio's inputs raise its
sleep current from 2 uA to over 100 uA.

Same metering as [radio current](#radio-current-xiao-rig-2026-12-21). XIAO awake
on USB, `seeed_xiao_esp32c6_heat_debug`,
`-DHEAT_COMFORT_C=21.0f -DHEAT_COMFORT_START=660 -DHEAT_COMFORT_END=900 -DHEAT_X2D_POWER_DBM=-2`,
`c1660b9-dirty`. 30 min from 11:51:30.

| Figure | Value | n |
|---|---|---|
| Order: charge | **1.708 to 1.716 mC** | 4 |
| Order: above 1 mA, mean | 89.9 to 90.1 ms, 18.96 to 19.09 mA | 4 |
| Order: carrier on, carrier off, 10 us samples | 29 to 31 mA, 8 to 10 mA | 4 |
| Each redraw | 30.6 uC | 2 |
| RST held 14 s, pins undriven, 0.5 s means | 121 to 163 uA | 1 |
| 7 s of deep sleep after that boot, 0.5 s means | 106 to 155 uA | 1 |
| Fingertip on the chip 30 s, 5 s means | 1.46 to 1.80 uA, no rise | 1 |
| SCK, MOSI, MISO unplugged about 1 min, 2 s means | 160 uA, then 84 to 95 uA | 1 |
| After they went back, 20 s means | 1.44 to 1.64 uA | 1 |

From +10 to -2 dBm the carrier-on current halves and the carrier-off current
stays. The deep sleep after the RST boot is not a restart: the log holds none.
Warming the chip changed nothing, so the drift in the sleep current is not its
temperature.

Source: `local/captures/radio-20261221-m2dbm/` (`radio-branch-m2dbm.bin`,
`after-heat.bin`).

## Radio pins in deep sleep, XIAO rig, 2026-12-21

Holding SCK and MOSI low through deep sleep keeps the radio at about 2 uA; left
to float they cost it 140 to 175 uA.

Same metering. XIAO deep-sleeping on USB, `seeed_xiao_esp32c6_heat_debug`,
`-DDISABLE_USB_WINDOW`, default settings, made-up address. One 25 min capture
from 12:36:28: `3cea0c3-dirty` with the hold disabled by a working-tree edit
until 12:50:40, then `75835f5-dirty` with it.

| Figure | Without the hold | With it | n |
|---|---|---|---|
| 1 s means while asleep | 139 to 175 uA | **1.68 to 2.52 uA** | 546 s, 617 s |
| Median over the window, wakes and orders in | 150 uA | 2.26 uA | 780 s, 619 s |
| Order at +10 dBm | 3.020, 3.033 mC | 3.036, 3.043 mC | 2, 2 |

Without the hold the current also falls to about 2 uA at each wake, while the
pins are driven. Unheld, it would cost about 12 C a day, an estimate from the
median.

Source: `local/captures/radio-20261221-hold/hold.bin`.

Open: the whole board on its battery in deep sleep; MISO, left undriven.

## Radio sleep current against the SCK and MOSI level, XIAO rig, 2026-12-21

Tying SCK and MOSI low or high moves the radio's sleep current by 0.5 uA at
most, no more than it drifts with nothing changed. The 1.5 uA above the
datasheet's 0.1 uA is not in those two pins.

Same metering, XIAO deep-sleeping on `75835f5-dirty` as in
[radio pins in deep sleep](#radio-pins-in-deep-sleep-xiao-rig-2026-12-21). 300 s
from 13:18:39. RST at 13:19:00 to 13:19:08 put the radio to sleep; then the user
moved both duponts by hand. NSS stayed on its pull-up throughout.

| SCK and MOSI | From | 1 s means |
|---|---|---|
| Held low by the XIAO, after the RST | 13:19:08 | 1.42 to 1.72 uA |
| Held low by the XIAO, after an order | 13:19:45 | 1.79 to 2.48 uA |
| On the GND row | 13:20:48 | 2.05 to 2.35 uA |
| On the XIAO's 3V3 rail | 13:21:52 | **1.32 to 1.93 uA**, median 1.67 |
| Back in their XIAO rows | 13:23:20 | 1.72 to 1.88 uA |

While a wire was in the air the current rose to 12 to 80 uA, as unplugged pins
did in the -2 dBm session. A pull-down fed from the XIAO's rail would bypass the
meter, so the high row bounds only pull-ups: 0.5 uA for both pins at most.

Source: `local/captures/radio-20261221-pins/pins.bin`.

Open: module 2 in place of module 1.

## Radio sleep current, ripple and the meter's floor, XIAO rig, 2026-12-21

While the XIAO deep-sleeps, the radio's current is a train of spikes and the
meter clips the troughs. The deep-sleep radio figures of the two entries above
are upper bounds.

Same capture as [the SCK and MOSI level](#radio-sleep-current-against-the-sck-and-mosi-level-xiao-rig-2026-12-21),
10 us samples, 40 s windows of steady sleep. Spikes counted as rises through 5 uA,
merged within 1 ms.

| Figure | XIAO in deep sleep | XIAO awake on USB |
|---|---|---|
| Spikes above 5 uA | 212 to 238 per second, median spacing 3.7 to 4.0 ms | 0 and 29 per second |
| Samples at the lowest value the stream holds, -1.35 uA | **22.6 %** | under 1 % |
| Samples below zero | 47 to 49 % | 28 % |
| Charge inside the 3 ms after each spike | 71 to 95 % | unmeasured |
| Windows | `pins.bin`, 140 to 180 s, 200 to 250 s, 280 to 298 s | `radio-branch-usb.bin` 721 to 761 s, `radio-branch-m2dbm.bin` 1244 to 1284 s |

Each spike rises to 10 to 17 uA and decays over 1 to 2 ms. A spike followed
by a negative return is what a supply ripple charging and discharging the
radio's decoupling through the meter would draw. That reading, and the XIAO's
3V3 regulator in light-load pulse mode as the ripple's source, are inferences.
With the negative half clipped, the mean overstates the current by an unknown
amount. The XIAO-awake figures, 1.2 to 2.1 uA, are barely clipped and stand.

Source: `local/captures/radio-20261221-pins/pins.bin`,
`local/captures/radio-20261221/radio-branch-usb.bin`,
`local/captures/radio-20261221-m2dbm/radio-branch-m2dbm.bin`.

Open: the radio's sleep current from a quiet supply; the 3V3 rail's ripple,
on a scope.

## Radio sleep current from the PPK2's own supply, XIAO rig, 2026-12-21

Fed alone from the PPK2 at 3300 mV, the radio sleeps at 1.48 to 1.59 uA and the
spike train stays. The XIAO's 3V3 rail is not the spikes' path.

PPK2 source mode, VOUT to the radio's 3.3 V, VIN open, GND on the GND rail;
XIAO on USB, deep-sleeping on `75835f5-dirty`, signal wiring as before. 300 s
from 13:41:27; RST at 13:42:20. Orders at 87 s and 237 s, 3.04 mC each.

| Window | Mean | 1 s means | At -1.35 uA | Spikes above 5 uA |
|---|---|---|---|---|
| 60 to 86 s | 1.48 uA | 1.24 to 1.69 uA | 14.5 % | 281 per second |
| 95 to 165 s | **1.54 uA** | 1.33 to 1.80 uA | 17.1 % | 267 per second |
| 188 to 220 s | 1.59 uA | 1.41 to 1.78 uA | 17.9 % | 266 per second |
| 255 to 298 s | 1.59 uA | 1.43 to 1.82 uA | 15.7 % | 213 per second |

The hypothesis that the XIAO's regulator ripples the radio's supply dies here:
the radio no longer sits on that rail and the spikes remain. They have been
seen only while the XIAO deep-sleeps, so some other shared path carries them:
the ground, the USB ground both share through the host, or the held pins. The
means are still clipped and stay upper bounds.

Source: `local/captures/radio-20261221-source/source.bin`.

Open: the spikes' path; the radio's sleep current with the XIAO not
deep-sleeping, from a quiet supply.

## Radio sleep current with the XIAO on a bench supply, 2026-12-21

With no USB on the XIAO the spikes remain, as a regular train that starts after
the first redraw. Once it runs, the teeth are the whole reading: 1.22 uA.

XIAO on its BAT pads from a bench supply at 4.2 V, no USB; PPK2 ampere mode, VIN
on the XIAO's 3V3 rail, VOUT on the radio's 3.3 V. `75835f5-dirty`, 10 dBm.
Recorded in the Power Profiler app (v4.4.1), 60.6 s from 15:09:20, radio
powered at about 2 s. The app's export stores below-zero current as 0.

| Window | Mean | Teeth above 2.5 uA | Samples at 0 |
|---|---|---|---|
| 6 to 16 s, before the order | 0.95 uA | 17 per second, irregular | 29.5 % |
| 25 to 60 s, after the order at 17 s and the redraw at 20 s | **1.226 uA** | 315 per second, every 3.08 to 3.25 ms | 55.7 % |

After the redraw each tooth jumps to 5.2 uA and falls to 0 within 1.6 ms; 3.88
nC each, 315 a second, is 1.22 uA, the whole mean. The order cost 3.03 mC.
Earlier captures agree that the train follows a redraw: `pins.bin` had 13 teeth
a second after the RST and 145 after an order and its redraw; in `source.bin`
the train ran from the redraw at boot, before any order.

Every tooth starts with a rise and the app records no negative current, so the
radio's sleep current is below 1.22 uA by an unknown amount. Why a redraw
starts the train is not known. A faster-pulsing XIAO regulator after a redraw
would do it, which would mean the XIAO draws more in sleep after one; that is
an inference.

Source: `local/captures/xiao-20261221-app/1509-radio-ampere_xiao-bat-bench-4200mV.ppk2`.

Open: the radio's sleep current on a meter that averages both directions; the
whole board's sleep current before and after its first redraw.

## Whole XIAO board on its BAT pads, radio removed step by step, 2026-12-21

The board sleeps at 14.0 uA whether the radio is wired, unpowered or removed. Its
input current is a train of teeth with the radio module out and every logic lead
off, so the train is the board's own.

PPK2 source mode at 4200 mV on the BAT pads, no USB, logic leads off; Power
Profiler app (v4.4.1). `75835f5-dirty`, `-DDISABLE_USB_WINDOW`. Five captures
from 15:16:08; one is 1.9 s long and not used.

| Set-up | Sleep, median of 1 s means | n | Wake, charge |
|---|---|---|---|
| Radio wired | **13.96 uA** (13.86 to 14.12) | 31 | 2.858 mC |
| Radio's 3.3 V lead off | 14.00 uA (13.95 to 14.10) | 10 | 2.863 mC |
| Radio module out | 13.94 uA (13.91 to 14.01) | 7 | 2.881 mC |
| Module out, 100k pull-up out | 13.97 uA (13.94 to 14.02) | 8 | 2.861 mC |
| Module out, pull-up out, radio-free build `b348c20-dirty` (`RIG=xiao-bigscreen`) | 14.08 uA (13.97 to 14.29) | 45 | 2.915 mC |
| The same, sourced at 3300 mV into the 3V3 pin, BAT open | 14.59 uA (14.56 to 14.77) | 59 | 3.446 mC |

Every wake lasts 135 ms above 0.5 mA at 21.1 to 21.2 mA, peaking at 37 to 40 mA,
whatever the radio's state. Whether the radio had power in the first capture
is not recorded. Every fifth second reads 16.7 to 17.9 uA. The teeth come about
105 a second, every 9.5 ms. Each jumps to about 42 uA and decays to about 6 uA.
That fits the XIAO's buck regulator in pulse mode, an inference. In the
pre-radio 4.2 V capture of 2026-07 (`notes.md`) its pulses were narrow 2 to 8
mA spikes, a different shape.

Source: `local/captures/xiao-20261221-app/` (`1516-*` to `1533-*`, indexed in
its `README.txt`).

The radio-free build shows the same teeth, every 9.47 ms, so the heating
firmware neither causes them nor raises the floor. This XIAO has no earlier
BAT-pad capture: its July floor was sourced into the 3V3 rail, past the
regulator. The July 4.2 V capture is of the other XIAO (`xiao-hat` rig) and
survives only as a screenshot.

Into the 3V3 pin, past the regulator, the current is flat: 10 us samples
14.18 to 15.10 uA (1st to 99th percentile), no teeth, a 50 Hz trace. The teeth
are the regulator's. 14.59 uA at 3.3 V is 48.1 uW against 58.6 uW in at 4.2 V,
so the regulator is about 82 % efficient at this load, if the board draws the
same either way.

Open: why the pulse shape differs from July's XIAO.

## Radio asleep on a bench-fed 3V3 rail, XIAO rig, 2026-12-21

With the XIAO's regulator out of the supply path the radio sleeps at 0.14 uA,
and the spikes are gone. Today's 1.2 to 2.5 uA readings were the regulator's
ripple, with its negative half lost.

Bench supply at 3.30 V into the XIAO's 3V3 pin, BAT open, no USB; PPK2 ampere
mode, VIN on the 3V3 rail, VOUT on the radio's 3.3 V; radio wiring and 100k
pull-up as in [radio current](#radio-current-xiao-rig-2026-12-21).
`seeed_xiao_esp32c6_heat_release`, `2b87c61-dirty`, -2 dBm, made-up address.
Power Profiler app (v4.4.1), 94.6 s from 15:57:14; board and radio powered
together at 1.63 s.

| Figure | Value | n |
|---|---|---|
| Asleep, 1 s means from 22 s on, redraws excluded | **median 0.136 uA**, 0.123 to 0.234 | 69 |
| 10 us samples asleep, 1st and 99th percentile | 0 and 0.55 uA; 53.9 % at exactly 0 | 76 s |
| Power-up to the boot guard | 265 ms, 414 uC; 1.44 to 1.53 mA in 10 ms means | 1 |
| Order at -2 dBm: charge, span, above 1 mA | 1.665 mC; 210 ms; 91.0 ms | 1 |
| Order: carrier on, carrier off, peak | 27 to 29 mA, about 9 mA, 29.1 mA | 1 |
| Redraw pickup, above the floor | 34.0 uC over 4.0 s, peak 0.45 mA | 1 |

More than half the samples sit at the export's 0, so 0.136 uA is an upper bound
at this resolution, against 0.1 uA typical and 1 uA at most in the datasheet.
From 9 to 16 s, before the first order, the reading was 0.4 to 0.5 uA, with
0.8 uA steps every 200 to 300 ms. The board was awake then, so a coupling from
its own activity is likely; that is an inference. The order and its levels
match the -2 dBm session's through the regulator, within 3 %. Earlier sleep
figures fed through the regulator, including the 1.2 to 2.1 uA with the XIAO
awake on USB, are superseded. The 140 to 175 uA of undriven pins was a direct
current and stands.

Source: the `1557-*` export in `local/captures/xiao-20261221-app/`, indexed in its
`README.txt`.

Open: an order at 10 dBm on this supply; the steps while the board is awake.

## Radio on a bench-fed 3V3 rail, with marks and SDR, XIAO rig, 2026-12-21

On a clean supply the radio sleeps at 0.207 uA and an order at -2 dBm costs
1.70 mC. The SDR decoded the order it heard, both copies good.

As [the entry above](#radio-asleep-on-a-bench-fed-3v3-rail-xiao-rig-2026-12-21),
with D0 on NSS and D1 on the panel gate, captured by `tools/ppk2.py live`, whose
stream keeps negative samples. 719 s from 16:03:32; RST at 16:04:00; a finger
on the sensor 16:09:00 to 16:09:30. SDR: acova-x2d `x2d_live.py` from 16:05:57.

| Figure | Value | n |
|---|---|---|
| Asleep, 1 s means | **median 0.207 uA**, 0.193 to 0.245 | 633 |
| 10 us samples asleep, 1st and 99th percentile | -0.07 and 0.50 uA; 0.01 % at the floor | 633 s |
| Boot guard: NSS edges, charge | 8, 4.92 uC | 1 |
| Order at -2 dBm: NSS edges, charge | 144, 1.695 and 1.699 mC | 2 |
| Order: above 1 mA, carrier on, carrier off, peak | 89.7 to 89.8 ms, 26.2 to 29.3 mA, 9.5 to 11.4 mA, 30.3 mA | 2 |
| Each redraw: panel on, pickup on the radio | 4.13 to 4.14 s, 33.0 to 33.2 uC, peak 0.46 mA | 6 |
| Orders decoded by the SDR, house `1234`, both copies good | 1 of 1 heard | 1 |
| XIAO awake after the boot, 1 s means | 0.32 to 1.95 uA, median 0.36 | 28 |

The pickup lasts exactly as long as the panel has power, so it comes from the
panel's side of the shared lines. The app's export read the same sleep as
0.136 uA; the two readings differ by 0.07 uA, the resolution of this meter
here. The redraw with an order inside it read 63.1 uC and is left out. The
order at 16:04:32 came before the SDR started. No order followed the one at
16:07:02 within the capture.

Source: `local/captures/radio-20261221-clean/` (`clean.bin`, `clean.txt`; the
SDR log there is local only, as it holds another house's messages).

Open: an order at 10 dBm on this supply.

## A wake with an order, at the battery, XIAO rig, 2026-12-21

From deep sleep, a wake that sends an order at -2 dBm costs the battery 4.22 mC,
of which the 90 ms on air takes 2.96 mC. A redraw costs 85 mC, twenty orders.

PPK2 source mode at 4200 mV on the BAT pads, no USB; radio on the XIAO's 3V3
rail, D0 on NSS, D1 on the panel gate. `seeed_xiao_esp32c6_heat_release`,
`2b87c61-dirty`, -2 dBm, made-up address. `tools/ppk2.py live`, 359 s from
16:28:40, the board booting at power-up; NTP synced at that boot.

| Event | Charge | Duration, mean, peak | n |
|---|---|---|---|
| Wake with an order, from deep sleep | **4.223 mC** | 143 ms, 26.0 mA, 64 mA | 1 |
| Its part before the first NSS edge | 1.247 mC | 51 ms | 1 |
| Its part from first to last NSS edge, 144 edges | 2.955 mC | 90.4 ms, 32.7 mA | 1 |
| Wake without order or redraw | 1.279 mC | 55.5 ms, 17.0 mA, 42 mA | 1 |
| Wake with a redraw | 84.96 and 85.36 mC | 4.02 s, 21.0 to 21.2 mA, 0.86 A | 2 |
| Low-power core read | 3 to 4 uC | 3.6 ms | 2 |
| Asleep, radio powered, 1 s means | 13.9 to 14.6 uA | | 300 |

The order adds 2.94 mC to a wake, where the radio alone draws 1.70 mC from its
3.3 V rail; the rest is the processor awake through the burst and the
regulator's loss. The sleep current matches the radio-free board's 14.0 uA.
The first order, at 6.8 s, went out inside the boot and is not counted.

Source: `local/captures/radio-20261221-batwake/batwake.bin`.

Open: how many orders and redraws heating adds in a real room, from the heating
log of room B.

## Processor asleep through a burst, XIAO rig, 2026-12-21

Light sleep through the burst brings a wake that sends an order from 4.22 to
3.05 mC at the battery. The order still decoded, both copies.

Same metering as
[a wake with an order at the battery](#a-wake-with-an-order-at-the-battery-xiao-rig-2026-12-21).
`seeed_xiao_esp32c6_heat_release`, `bb5ce88-dirty` with the light sleep, -2 dBm,
made-up address. `tools/ppk2.py live`, 360 s from 16:46:01; SDR on `x2d_live.py`
from 16:46:11, after the boot's order.

| Event | Charge | Duration, mean, peak | n |
|---|---|---|---|
| Wake with an order, from deep sleep | **3.049 mC** | 153 ms, 62.8 mA peak | 1 |
| Its part before the first NSS edge | 1.257 mC | 60 ms, 21.0 mA | 1 |
| Loading the buffer, 56 frames | 0.101 mC | 3.86 ms, 26.2 mA | 1 |
| No frame: asleep on air, then the 3 ms margin awake | 1.606 mC | 84.70 ms, 19.0 mA | 1 |
| End polls and forced sleep, 16 frames | 0.066 mC | 1.84 ms, 36.0 mA | 1 |
| Wake without order or redraw | 1.273 mC | 64 ms, 38.5 mA peak | 1 |
| Asleep, 1 s means | 13.8 to 14.0 uA | | 335 |

The board draws 19.0 mA through the burst where it drew 32.7 mA awake. The
radio alone draws 1.70 mC on its 3.3 V rail, so the processor's share on air
is mostly gone. The current rises 3.0 to 3.5 ms before the first end poll,
which is the 3 ms margin plus the exit from sleep; the burst ends after the
poll. SDR: 1 order of 1 heard, `1234`, 2 of 2 copies good, 86 ms.

Source: `local/captures/radio-20261221-batwake-ls/batwake.bin.zst`, its
`sdr.log`.

Open: the light sleep's exit time to finer than 0.5 ms; a burst at 10 dBm
with the processor asleep.

## Room B, run 1, XIAO rig, from 2026-12-21

Running. The heater obeyed the boot's order at -2 dBm through a wall.

`seeed_xiao_esp32c6_heat_release` with `-DUSE_HEATER_CONTROL_ROOM_B`,
`c8aec7e-dirty` (dirty from an editor setting only): comfort 17.5 C 11:00 to
22:00, eco 14 C, a real heater. 400 mAh pack, no USB.

| Time, 2026-12-21 | Event |
|---|---|
| 17:17 | flashed on an erased heating log, outside the room |
| after 17:17 | pack connected and charging from USB |
| 19:16 | placed in room B |

Readings before 19:16 are not of room B, and charging may have warmed the
sensor.

Panel, 2026-12-22 23:30, from a photo: 16.9 C,
`! NOSYNC x1 1d ! DRIFT +159s/1d +1777ppm n6 +-11%`,
`#281 r102 lp1844 1d6h tx99 s1d`. One daily resync has failed since the flash:
the count was 0 in the last snapshot before it, and the last success is the one
at power-on. The XIAO's WiFi reception is poor where it stands; the rev A board
beside it syncs fine (`s13d`, no badge, same photo).

Room conditions: door closed all day on 2026-12-22, the undisturbed reference.
It is usually open during the day, so later days should be noisier. That day's
curve, estimated from the photo: about 0.3 C over the 17.5 C target at the end of
the warm-up, then 17.4 to 17.5 C until 22:00. The heating log has the real figures.

Open: everything the heating log answers, at the harvest in about a week.
