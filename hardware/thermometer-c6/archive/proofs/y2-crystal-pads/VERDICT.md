# Y2 32 MHz crystal: pad layout and which pads carry the crystal

The stock KiCad footprint matches the maker's land pattern, and Y2's two
crystal pads carry RF_XTA and RF_XTB with both case pads on GND. The crystal
has no polarity, so either crystal pad may take either net. No part was in
hand: the sources are the maker's datasheet, the footprint library and the
board file.

Conditions: 2026-12-17, branch `wip/rev-b-sx1231h-discrete`, Y2 at
(20.500, 7.300) rotation 90 on F.Cu. `pads.py` printed `RESULT: PASS`.

![vendor pad drawing beside the board copper](pads-proof.png)

## Sources

| Source | What it gives |
|---|---|
| YXC YSX211SL datasheet, "Top View Crystal Connection" | pad numbers seen from the top, crystal between #1 and #3, #2 and #4 to the case |
| Same, recommended land pattern | pad size 0.90 × 0.80, gaps 0.50 and 0.30 |
| `Crystal:Crystal_SMD_2016-4Pin_2.0x1.6mm` | pad centres and sizes at rotation 0 |
| `thermometer-c6.kicad_pcb` | pad centres and nets as placed |

The datasheet is LCSC's copy for C383840 (X201632MMB4SI). `pads.py` holds its
numbers as typed constants and reads the other two sources itself.

## Pads

Coordinates are in mm. Datum for the footprint columns: the footprint origin,
which is the centre of the part. Datum for the board column: the board's
north-west corner.

| Pad | Footprint centre | Vendor centre | Board centre | Net |
|---|---|---|---|---|
| 1, crystal | (−0.700, +0.550) | (−0.700, +0.550) | (21.050, 8.000) | RF_XTB |
| 2, case | (+0.700, +0.550) | (+0.700, +0.550) | (21.050, 6.600) | GND |
| 3, crystal | (+0.700, −0.550) | (+0.700, −0.550) | (19.950, 6.600) | RF_XTA |
| 4, case | (−0.700, −0.550) | (−0.700, −0.550) | (19.950, 8.000) | GND |

Every pad is 0.90 × 0.80 in the footprint and in the vendor pattern.

## Electrical fit

| Figure | Crystal | SX1231H Table 31 | Source for the crystal |
|---|---|---|---|
| Frequency | 32 MHz | 26 to 32 MHz | LCSC listing for C383840 |
| Series resistance | 80 Ω max | 140 Ω max | YXC datasheet, 31 to 54 MHz row |
| Load capacitance | 10 pF | foot capacitor 8 to 22 pF per pin | LCSC listing |

C37 and C38 are 15 pF each, which is 7.5 pF in series across the crystal.
The remaining 2.5 pF is left to pin and track capacitance, which is an
estimate and was not measured.

## Track lengths

| Net | Pads | Track | Vias |
|---|---|---|---|
| RF_XTA | U7.4, Y2.3, C37.1 | 8.03 mm | 0 |
| RF_XTB | U7.5, Y2.1, C38.1 | 4.96 mm | 0 |

Both nets stay on F.Cu over the In1 ground plane.

## Not covered

- The JLC placement rotation for this part. A half turn swaps pad 1 with
  pad 3 and pad 2 with pad 4, which changes nothing electrically. A quarter
  turn would not fit the pads.
- The frequency error from the load capacitance. It needs a part on a board.

## Rerun

```
python3 archive/proofs/y2-crystal-pads/pads.py 2>/dev/null
```

The image needs `datasheets/YXC_YSX211SL.pdf`, which is untracked. The
numeric checks run without it.
