# Rev B routing scripts, 2026-11-12

One-off scripts from the rev B routing session, kept as written and not
maintained. `chamfer.py` converted 29 right-angle track corners to 45° at
`8dc4134`; it reads `generator/pcb_routes.py` in the form it had then.
`thermal_scenarios.py` holds the bridge-option geometry behind the thermal
table in
[`design-log.md`](../design-log.md#thermal-model-of-the-sensor-bridge-2026-11-12); it drives `verify/thermal.py` and takes a scratch
directory holding `reva.kicad_pcb` and `revb.kicad_pcb` as its argument.
