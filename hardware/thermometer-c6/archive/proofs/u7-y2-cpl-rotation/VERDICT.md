# U7 and Y2: rotation delta for the JLC placement file

U7 needs a delta of 0, not the 270 the community tables give for a QFN. Y2
needs 0. `generator/fab_cpl.py` carries both. No JLC order preview was walked
and no part was in hand, so both stay at confidence medium until a preview.

Conditions: 2026-12-17, branch `wip/rev-b-sx1231h-discrete`, U7 at rotation
270 and Y2 at rotation 90 on F.Cu. `rotation.py` printed `RESULT: PASS`.

![JLC footprint pad centres over the KiCad pads](rotation-proof.png)

## Method

JLC reads a placement rotation as a turn of its own footprint for the part.
The delta is the turn that lays that footprint on the KiCad footprint at zero
rotation, pad number by pad number. `rotation.py` tries the four quarter
turns. It accepts one when the worst pad-centre mismatch is 0.35 mm or less
and every other turn is at least 1.0 mm worse.

The method holds only where the datasheet fixes the pad numbers. It gives
180 for the two LEDs, whose delta of 0 a preview settled: the two libraries
number an LED's pads in opposite order. The LEDs and the switches are left
out for that reason.

## Sources

| Source | What it gives |
|---|---|
| `easyeda-pads.json` | pad centres of JLC's footprint per LCSC number, fetched 2026-12-17 with easyeda2kicad 1.0.1 and read by `parse.py` |
| `thermometer-c6.kicad_pcb` | KiCad pad centres in the footprint frame |
| `generator/fab_cpl.py` | the deltas in use, eleven of them settled by the 2026-07-18 previews |

## Result

Worst pad-centre mismatch in mm at each turn, from `rotation.py`.

| Ref | LCSC | 0 | 90 | 180 | 270 | Fits | `fab_cpl` | Preview |
|---|---|---|---|---|---|---|---|---|
| J1 | C295747 | 0.06 | 4.35 | 6.14 | 4.35 | 0 | 0 | 2026-07-18 |
| Q6 | C15127 | 2.82 | 2.10 | 0.21 | 2.10 | 180 | 180 | 2026-07-18 |
| Q5 | C8545 | 2.71 | 1.95 | 0.06 | 1.95 | 180 | 180 | 2026-07-18 |
| Q3 | C469327 | 2.13 | 1.54 | 0.09 | 1.54 | 180 | 180 | 2026-07-18 |
| U1 | C5736265 | 0.30 | 10.95 | 15.48 | 10.95 | 0 | 0 | 2026-07-18 |
| U2 | C841192 | 2.11 | 2.97 | 2.11 | 0.01 | 270 | 270 | 2026-07-18 |
| U3 | C7519 | 2.11 | 2.97 | 2.11 | 0.01 | 270 | 270 | 2026-07-18 |
| U4 | C424093 | 2.11 | 2.97 | 2.11 | 0.01 | 270 | 270 | 2026-07-18 |
| U5 | C5362283 | 0.02 | 1.31 | 1.84 | 1.31 | 0 | 0 | 2026-07-18 |
| D2 | C2480 | 0.04 | 2.80 | 3.96 | 2.80 | 0 | 0 | 2026-07-18 |
| D4 | C5204746 | 0.05 | 2.37 | 3.35 | 2.37 | 0 | 0 | 2026-07-18 |
| U7 | C3606792 | **0.05** | 4.21 | 5.92 | 4.21 | 0 | 0 | none |
| Y2 | C383840 | 0.00 | 1.26 | 1.78 | 1.26 | 0 | 0 | none |

The method reproduces all eleven previewed deltas, three of them non-zero.
U7's pad 1 is at (−2.45, −1.625) in the KiCad footprint and at (−2.50, −1.62)
in JLC's, both from the pad-set centre. A delta of 270 would put the chip's
pin 1 a quarter turn from pad 1. The plain SX1231, C2654649, has the same
footprint orientation (pad 1 at (−2.50, −1.62) in `easyeda-pads.json`).

With delta 0 the placement file gives U7 rotation 270 and Y2 rotation 90.

Open:
- A JLC order preview for U7 and Y2. Pin 1 of U7 must show at the north
  row's east end (`../u7-sx1231h-land/`).

## Rerunning

`rotation.py` runs from `hardware/thermometer-c6/` with no network. To
refetch the JLC footprints, run easyeda2kicad once per part into an empty
directory, then `parse.py` on that directory with `python3 -I`:

    easyeda2kicad --lcsc_id <id> --footprint --output <dir>/<id>/lib
    python3 -I parse.py <dir> easyeda-pads.json
