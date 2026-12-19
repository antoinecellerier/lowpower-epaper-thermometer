# Heater control validation log

What has been proven on hardware about [heater control](heater-control.md).
Flashes are logged as device-state rows in
[history-store-validation.md](history-store-validation.md), as for every build.

Addresses are the made-up `1234/00` unless an entry says otherwise. Pass anything
pasted from a decoder through acova-sdr's `sanitize.py` first.

## Results

| Question | Result | Entry |
|---|---|---|
| Radio answers and sleeps after boot | yes, version 24; two boots lost it, cause unknown | [first power](#first-power-xiao-rig-2026-12-19) |
| GPIO22 quiet at early boot (NSS) | untested | |
| Bursts decode with the unpowered panel on the bus | 8 of 8 sent, both copies | [first power](#first-power-xiao-rig-2026-12-19) |
| Bursts decode right after a panel refresh | untested | |
| Panel renders correctly with the radio fitted | yes, heat block included | [first power](#first-power-xiao-rig-2026-12-19) |
| Duration of a control step with a burst | 91.2 to 92.9 ms | [first power](#first-power-xiao-rig-2026-12-19) |
| Cycle timing on air over a few hours | untested | |
| Sensor self-heating on USB on this rig | unmeasured | |
| Real heater follows | untested | |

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
