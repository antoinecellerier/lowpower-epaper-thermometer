# Rev A closed items and copper census

Moved from the board README on 2026-12-23.

## Closed items

Sign-off items and follow-up phases, all dispositioned. The bench queue is
[`BRINGUP.md`](../../BRINGUP.md); phase numbers below refer to the
[first-article record](first-article.md).

| Item | Disposition | Date |
|---|---|---|
| BMP581 sourcing | Restocked at LCSC (3,675 pcs); the ordered boards populate U5 BMP581. Rev A keeps the BMP585 (C18184976) U6 populate-one alternate site; rev B deletes it | 2026-07-17 |
| Si1308EDL stock thin | Resolved by the order: C469327 is on the boards; the fallback Si1304BDL clone C7419947 was never needed | — |
| Reverse-polarity protection | Q6 AO3401A P-FET at the JST ("Why it is built this way", board README) blocks a reversed cell; keyed JST + silk stay the first line of defense; body diode 0.4259V diode-mode pass on board 1 (Phase 0) | — |
| EPD SPI/control series resistors omitted | Closed by construction: boards fabbed without them, firmware floats the pins when the panel is gated off (src/Display.cpp), first render passed on board 1 (Phase 2); see [`schematic-verification.md`](schematic-verification.md) | — |
| JST-PH polarity | DMM on the loose plug: red wire / + contact mates with J1's `+`-marked pad (Phase 0). JST vs Adafruit convention still differs; re-check any new pigtail | 2026-07-29 |
| FPC footprint | Hand-drawn `local:XUNPU_FPC-05FB-24PH20` ([`REV-B.md`](../../REV-B.md#panel-socket-j4)), respun 2026-07-19 after a numeric STEP proof (`archive/proofs/j4-proof/`), body depth corrected to 5.40 | 2026-07-20 |
| FPC placement and pin 1 | 75/75 placements verified pre-order ([`archive/rev-a/order-2026-07-20/`](order-2026-07-20/)); J4 pin-1 north / mouth-east confirmed by continuity on board 1 (Phase 0) | 2026-07-29 |
| 32k crystal populated by default | On the ordered boards and oscillating on board 1 (no RTC fallback warning in the boot log); cold start is a [`BRINGUP.md`](../../BRINGUP.md) Phase 3 item | — |
| Old Copilot draft | `hardware/kicad/` was never merged and exists only on the unmerged branch `hardware/custom-esp32c6-pcb`. Nothing in the tree to delete; whether to delete that branch is still open | — |
| PCB layout (2-layer) | Booster switch loop tight, RESE sense short, no-copper zone under BMP581, antenna keep-out per Espressif HDG; JLCPCB gerbers/drill + CPL/BOM via `make fab`, order per [`ordering.md`](ordering.md) | — |
| Firmware | `THERMOMETER_C6_BOARD` variant (`thermometer_c6_*` envs in platformio.ini): pins per the rev A pin map, 32k crystal via `sdkconfig.defaults.thermometer_c6` | — |
| Fab order | [`archive/rev-a/order-2026-07-20/`](order-2026-07-20/); landed cost breakdown in [`ordering.md`](ordering.md) §8 | 2026-07-20 |
| Bring-up Phases 0–2 | Done on board 1 ([archive record](first-article.md)); measured numbers in the [`docs/notes.md`](../../../../docs/notes.md) power logbook | 2026-07-29 |

## Routed-copper census (rev A final vs the pre-connector-fix board)

`python3 verify/copper_stats.py --vs 9100758` — baseline `9100758` is the last
commit before the J4 mouth-east respin, the J3 datum/land fork and the R2.2
corners. Tracks and vias only; pours are regenerated fill, not authored copper.

```
segments   977 ->  906     -71  (-7.3%)
vias       189 ->  154     -35 (-18.5%)
F.Cu mm  756.1 -> 643.5  -112.5 (-14.9%)
B.Cu mm  840.6 -> 736.2  -104.4 (-12.4%)
total   1596.6 ->1379.7  -216.9 (-13.6%)
nets shorter 40   longer 2   ~unchanged 18   (of 60)

vias by region   FPC/east x>36  36 -> 27      USB/north y<9  51 -> 28
                 west x<20      84 -> 72
```

The USB/north region shed 45% of its vias; CHG_STAT, EPD_SCK, VBUS and VBAT
each lost 12–19mm. About 48% of copper length is off the 45/90 grid:
free-angle routing is the chosen style, not drift.
