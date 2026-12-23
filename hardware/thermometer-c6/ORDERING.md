# Ordering rev B at JLCPCB

The procedure for ordering the board on master, which is rev B. Rev A's
checklist, quote and landed cost are in
[`archive/rev-a/ordering.md`](archive/rev-a/ordering.md).

**Not ready to order.** The [order blockers](REV-B-STATUS.md#before-ordering)
come first, then the choices below.

## Still to decide

| Choice | What is known |
|---|---|
| Solder mask colour | rev A is white with black silk, chosen deliberately. On 4 layers white cost €4.50 at quantity 10 on 2026-11-12, and is not quoted at quantity 5; the 2026-11-13 quote used green |
| Boards assembled | 4 on the last quotes; the fourth added €11.92 (derived, 2026-11-13, before the radio) |
| Depanel before delivery | rev A took it at €2.58; the rev B quote left it at No |
| PCBA remark | charged after review, amount unknown; carries the no-wash instruction for U5 |
| Ground vias under U1 and U7 | 6 and 7 plugged vias sit in the open centre pads. JLC says ink cannot plug a via closer than 0.35mm to a pad; what they do with these on 4 layers is unknown. Ask before paying ([log](archive/rev-b/design-log.md#bare-pcb-quotes-2026-11-12)) |
| Stackup | the layout assumes JLC04161H-7628. The 2026-11-13 form left "Specify Stackup" at No, so it was not requested |
| Radio part | SX1231H C3606792 or SX1231 C2654649, whichever is in stock; [either fits](REV-B-STATUS.md#ordering-and-first-article) |

No quote exists for the current board. The
[2026-11-13 quotes](archive/rev-b/quotes.md) (€154.21 on 4 layers, 5 PCBs, 4
assembled) predate the radio and the larger outline.

## 1. Export and upload

- [ ] Refresh `rev-b-schematic.pdf` from `make pdf`.
- [ ] Commit, then run `make fab` on a clean tree. A dirty tree is refused, so
      the `rev B <hash> <date>` silk stamp names the exact source.
      `FAB_FORCE=1` overrides that and makes the stamp wrong: never order from
      such a bundle.
- [ ] Do not reuse an older bundle in `out/fab/`. The one stamped `39015a4`,
      2026-12-22, has R5 at 100k in its BOM; the board has 10k since `3539021`.
- [ ] Upload `out/fab/thermometer-c6-gerbers-<hash>-<date>.zip` to the quote
      page. It holds 14 files: 11 gerbers, drill, drill map and job.

## 2. Board options

| Option | Setting | Why |
|---|---|---|
| Layers, thickness | 4 layers, 1.6mm | |
| Dimensions | 53.5×32mm | JLC grows the panel to at least 70mm a side for assembly |
| Copper | 1oz outer, 0.5oz inner | stackup [open](#still-to-decide) |
| Quantity | 5 or more | |
| Base material | FR-4, TG 135 or higher | |
| Surface finish | ENIG, 1U" | flat pads under the 0.5mm-pitch sensor and panel socket |
| Via covering | **Plugged** | not "Epoxy Filled & Capped": rev B has no via in a signal pad. `verify/via_rules.py` keeps vias 0.35mm from mask openings, except the ground vias in the U1 and U7 centre pads |
| Via plating method | Not Specified | accepted on 4 layers, no charge (2026-11-13) |
| Min via hole | 0.3mm | |
| Confirm Production File | Yes | €0.95 on 2026-11-13 |
| Mark on PCB | Remove Mark | JLC no longer prints the order number at a chosen position |
| Mask colour | open | see [above](#still-to-decide) |

## 3. Assembly options

- [ ] **Standard PCBA, top side only.** Economy is impossible: U1 and U5 are
      Standard-only parts.
- [ ] Upload `out/fab/thermometer-c6-bom.csv` and
      `out/fab/thermometer-c6-cpl.csv`. Expect 102 placements on 49 BOM lines.
      JLC merges lines that share a part, which leaves 44 to bill.
- [ ] Confirm Parts Placement: **Yes**. Their engineer sends images to approve.
- [ ] Solder paste: lead-free, high temperature, as on rev A.
- [ ] Board cleaning **No**, conformal coating **No**: U5 is a vented sensor.
- [ ] PCBA remark, if taken. Draft for rev B:

  > U5 (BMP581) is a vented barometric pressure sensor: do not wash the board,
  > no coating or ink over U5. Standard reflow per Bosch guidelines is fine.
  > Bake Y1 and moisture-sensitive parts at your discretion.
  >
  > J4 (C2856831, FPC-05FB-24PH20): the cable-entry side faces the EAST board
  > edge. Pin 1 is at the NORTH end of the pad row, marked by the filled silk
  > dot just west of it.
  >
  > J3 (C165948, USB-C): please place J3 to the LAND PATTERN, not to the model
  > body. On our previous order the preview drew the J3 model about 1.3mm off
  > its pads. J3 is an edge-launch part: a 0.49mm housing overhang past the
  > SOUTH board edge is intended, with every pad and shell slot on the board
  > and the front shell slot 2.110mm from that edge. If your DFM check reads
  > this differently, please tell me before assembly rather than adjusting it.

## 4. Parts to check in the BOM dialog

Only JLC's BOM dialog shows assembly stock. LCSC and third-party part browsers
show retail stock.

| Part | LCSC | Note |
|---|---|---|
| U7 SX1231H radio | C3606792 | **8 in stock** on 2026-12-16; SX1231 C2654649 had 10 |
| U1 ESP32-C6-MINI-1-N4 | C5736265 | runs thin |
| U5 BMP581 | C5362283 | 6,563 on 2026-07-23. Rev B has no BMP585 site to fall back on |
| Q3 Si1308EDL | C469327 | 6,445 on 2026-07-23; fallback Si1304BDL clone C7419947 |
| J4 panel socket | C2856831 | **never** C2856805: it looks identical in search results, has bottom contacts only and does not work with the panel cable |
| 10k 0402, ten positions | C25744 | fallbacks C60490 (1%), C25531 (5%, checked against rev A's uses only) |
| 22k 0402, R28 | C25768 | part number unverified |

U5 and Y1 carried a "processing of this component is difficult" notice on
2026-11-13, so JLC may bill an extra option after review.

## 5. Check every rotation in the preview

JLC's placement preview is the only ground truth. The table in
`generator/fab_cpl.py` is a first guess.

- [ ] Walk `out/fab/rotation-checklist.md` row by row, 27 parts.
- [ ] Start with the parts never seen in a JLC preview: U7, Y2 and SW3 to SW5.
      `fab_cpl.py` still marks J3, J4 and D1 low confidence, but JLC's placement
      view of 2026-07-22 showed them right on rev A at the same deltas. Check J3
      closely all the same: it is turned 180° on rev B.
- [ ] Then the costly ones: U5, where a wrong rotation is invisible after
      reflow; U1, antenna west; and every FET.
- [ ] On a mismatch, fix the part's delta in `fab_cpl.py`, mark it `verified:`,
      commit, rerun `make fab` and upload the new files. If every part is off
      by the same amount, suspect the origin, not the deltas.
- [ ] Answer any polarity email from JLC against the same checklist.

## 6. Cost beyond the quote

- Feeders bill per unique part, Basic parts included: about €1.40 each
  (derived from the 2026-11-13 quote). At 44 parts that is about €62
  (estimate).
- X-ray is mandatory for U1 and U5 and bills per inspected piece. Expect
  U7, a QFN, to add to it; not yet quoted.
- The "Global Standard Direct Line" shipping estimate only applies to orders
  under $150.
- Above €150, the courier collects 20% VAT on goods and shipping plus a fee of
  €15 to €20. Add 22 to 25% to the checkout total. Rev A came to €273.93
  landed, about €68.50 per assembled board
  ([breakdown](archive/rev-a/ordering.md#import-charges--budget-them-they-are-not-on-jlcs-invoice)).
- Splitting an order to stay under €150 loses: the setup fee, €22.32 on rev A,
  is per order.

## 7. After submitting

- [ ] Copy the exact zip, CPL, BOM and ticked `rotation-checklist.md` into
      `archive/rev-b/order-<YYYY-MM-DD>/`.
- [ ] Add a `README.md` there with the commit, the stamp, the options chosen
      and the itemised quote. The JLC order number stays out of the repo, and
      so do screenshots that show it or account details.
- [ ] Add its row to [`archive/README.md`](archive/README.md) and commit.
- [ ] Write the rev B first-article plan in `BRINGUP.md`, radio included.
