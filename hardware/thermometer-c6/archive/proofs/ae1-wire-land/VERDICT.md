# AE1 wire antenna land: side, edge and clearances

AE1 is a top-side land at the north edge, between the SW5 and SW1 button
groups. A wire soldered flat on it leaves over the edge, and nothing but a
wire tip pushed through the anchor hole can stand proud of the bottom side.
The sources are the board file and the generator's keep-out table.

Conditions: 2026-12-17, branch `wip/rev-b-sx1231h-discrete`, AE1 at
(29.000, 1.850) rotation 0 on F.Cu. `land.py` printed `RESULT: PASS`.

![the land, its hole and its neighbours](land-proof.png)

## The land

Coordinates are in mm from the board's north-west corner.

| Figure | Value | Limit or note |
|---|---|---|
| Copper | x 28.250 to 29.750, y 0.350 to 3.350 | 1.50 × 3.00, net RF_ANT |
| Layers | F.Cu only, mask open, no paste | hand soldered after assembly |
| Copper to the north edge | 0.350 | rule 0.30 |
| Anchor hole | centre (29.000, 2.600), drill 0.90, plated | clears a 0.80 wire by 0.05 per side |
| Assembly | excluded from the BOM and the placement file | |

The anchor hole is optional. A wire laid on the land and soldered there leaves
the bottom side flat. A wire pushed through the hole holds better and must be
cut flush underneath.

## Neighbours

| Neighbour | Net | Gap to the land |
|---|---|---|
| SW1.2 | GND | 0.54 |
| R29.1 | BTN | 0.76 |
| SW5.2 | GND | 1.05 |
| SW1.1 | EN | 1.18 |
| 2.4 GHz antenna keep-out, x 0.00 to 4.85 | | 23.40 |

The land sits 0.25 off the centre of the button gap and stays there. Centring
it would move the anchor hole into the SCL track that wraps it on B.Cu at the
0.95 limit. That track is 0.42 centre to centre from the EPD lanes on its
other side. Solder mask covers the 0.54 gap to SW1.2.

RF_ANT runs 5.23 mm on F.Cu from L6 past C42 to the land.

## Not covered

- The antenna's match. C42 and the filter values are the reference design's
  and were not tuned on this board.
- The ground plane under the land. In1 is solid there, which adds shunt
  capacitance at the antenna node. No figure was measured.
- Electrostatic discharge. The antenna node has no protection part and no DC
  path to ground.

## Rerun

```
python3 archive/proofs/ae1-wire-land/land.py 2>/dev/null
```
