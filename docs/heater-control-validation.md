# Heater control validation log

What has been proven on hardware about [heater control](heater-control.md).
Flashes are logged as device-state rows in
[history-store-validation.md](history-store-validation.md), as for every build.

Addresses are the made-up `1234/00` unless an entry says otherwise. Pass anything
pasted from a decoder through acova-sdr's `sanitize.py` first.

## Results

| Question | Result | Entry |
|---|---|---|
| Radio answers and sleeps after boot | untested | |
| GPIO22 quiet at early boot (NSS) | untested | |
| Bursts decode with the unpowered panel on the bus | untested | |
| Bursts decode right after a panel refresh | untested | |
| Panel renders correctly with the radio fitted | untested | |
| Duration of a control step with a burst | unmeasured | |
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
