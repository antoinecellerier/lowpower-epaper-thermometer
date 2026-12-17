# U7 SX1231H: land pattern, pin numbering and pin 1

The stock KiCad footprint matches Semtech's land pattern, and every pad of U7
on the board carries the net of the pin the datasheet puts there. Pin 1 is the
east end of U7's north row, at (26.175, 9.020). No part was in hand: the
sources are the datasheet, the footprint library and the board file.

Conditions: 2026-12-17, branch `wip/rev-b-sx1231h-discrete`, U7 at
(24.550, 11.470) rotation 270 on F.Cu. `land.py` printed `RESULT: PASS`.

![datasheet pin diagram beside the board copper](land-proof.png)

## Sources

| Source | What it gives |
|---|---|
| SX1231H datasheet rev 1, Figure 2 and Table 1 | pin order seen from the top, pin names |
| Same, Figures 43 and 44 | package and recommended land dimensions |
| `Package_DFN_QFN:QFN-24-1EP_5x5mm_P0.65mm_EP3.25x3.25mm` | pad centres and sizes at rotation 0 |
| `thermometer-c6.kicad_pcb` | pad centres and nets as placed |

The datasheet is LCSC's copy for C3606792. `land.py` holds its numbers as
typed constants and reads the other two sources itself.

## Land pattern

Coordinates are in mm from the part centre. Datum: the footprint origin, which
is the centre of the exposed pad.

| Dimension | Footprint | Datasheet Fig. 44 | Delta |
|---|---|---|---|
| Row centre span C | 4.900 | 4.90 | 0.000 |
| Pitch P | 0.650 | 0.65 | 0.000 |
| Pad length Y | 0.850 | 0.80 | +0.050 |
| Pad width X | 0.300 | 0.35 | −0.050 |
| Outer span Z | 5.750 | 5.70 | +0.050 |
| Inner span G | 4.050 | 4.10 | −0.050 |
| Exposed pad H = K | 3.250 | 3.30 | −0.050 |

The lead is 0.30 wide and 0.40 long (Figure 43, nominal). The pad is as wide
as the lead, extends 0.375 past its toe and 0.075 past its heel. The pad is
0.05 narrower than Semtech's, which leaves 0.35 between neighbours instead of
0.30. Semtech labels its pattern "for reference purposes only".

## Pin numbering

Figure 2 is a top view. Pin 1 is at the north end of the west side, and the
numbers run counter-clockwise: 1 to 6 down the west side, 7 to 12 along the
south, 13 to 18 up the east, 19 to 24 along the north.

- The footprint at rotation 0 puts all 24 pads on those positions, worst error
  0.000.
- U7 sits at rotation 270, which is a quarter turn clockwise seen from the
  top. The west side becomes the north row with pin 1 at its east end.
- `land.py` turns Figure 2's positions by the footprint's rotation and
  compares them with the board pads: worst error 0.000 over 25 pads.

## Nets against pin names

| Side on the board | Pins | Datasheet names | Nets |
|---|---|---|---|
| North, east to west | 1 to 6 | VBAT1, VR_ANA, VR_DIG, XTA, XTB, RESET | +3V3, RF_VRANA, RF_VRDIG, RF_XTA, RF_XTB, RF_RESET |
| West, north to south | 7 to 12 | DIO0 to DIO5 | RF_DIO on 7, the rest unconnected |
| South, west to east | 13 to 18 | VBAT2, GND, SCK, MISO, MOSI, NSS | +3V3, GND, EPD_SCK, RF_MISO, EPD_MOSI, RF_NSS |
| East, south to north | 19 to 24 | RXTX, GND, RFIO, GND, PA_BOOST, VR_PA | none, GND, RF_IO, GND, none, RF_VRPA |
| Centre | 25 | exposed ground pad | GND |

Each side faces the parts it connects to: the crystal and regulator
capacitors north, U1 south and west, the antenna network east. `land.py`
section 3 lists the pad-to-pad distances.

## Not covered

- The JLC placement rotation for this part. `generator/fab_cpl.py` holds the
  delta, and the JLC order preview is the only check of it.
- The part in hand. The laser mark of Figure 3 sits at pin 1 and should be at
  the north-east corner of the body on an assembled board.

## Rerun

```
python3 archive/proofs/u7-sx1231h-land/land.py 2>/dev/null
```

The image needs `datasheets/SX1231H_rev1.pdf`, which is untracked. The
numeric checks run without it.
