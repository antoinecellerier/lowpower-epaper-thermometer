# The rev A production order, 2026-07-20 (first order)

The exact files uploaded to JLCPCB, kept verbatim. This is the only record of
what was physically built, so nothing here is regenerated — `make fab` at any
later commit produces a different stamp and would not describe these boards.

Two subdirectories were added after this section was first written, both with
their own READMEs: [`jlc-production-files/`](jlc-production-files/README.md)
(JLC's CAM output and SMT previews, plus the independent 75-placement
verification) and [`xray/`](xray/README.md) (the first-article
X-ray frames and the script that annotates them).

- `thermometer-c6-gerbers-3ed40fe-2026-07-20.zip` — 12 members (9 gerbers +
  drill + drill map + job). sha256
  `f025e08ac4a70a5289ad974c08c9be281db49b9dec091edb9515b8177fbb1e7c`
- `thermometer-c6-cpl.csv` (75 placements) · `thermometer-c6-bom.csv`
  (37 lines) · `rotation-checklist.md` (22 orientation-critical parts)

**Provenance.** Commit `3ed40fe` ("Delete the JLCJLCJLCJLC order-mark token
from back silk"), silk stamp **`rev A 3ed40fe 2026-07-20`** — the stamp is
physically on the boards, so that hash identifies them forever. Clean tree at
export. Gates at the time: `make check` green, DRC **REAL=0 DEFERRED=0
WAIVED=0** at full severity (the first strict pass with zero waivers),
`check_pcb` OK, `check_fab` OK (54 assertions), 0 unconnected.

**The order number is deliberately NOT recorded here** — the owner asked to
keep it out of the repo. This is a choice, not an omission; do not "fix" it.

**Options ordered** (the checklist for the next order is
[`ORDERING.md` §2 and §3](../../../ORDERING.md#2-board-fabrication-options)).
5 PCBs / 4 assembled. FR-4, 2 layers, 1.6mm, 1oz outer,
TG135, min via 0.3mm, outline tolerance ±0.2mm. **ENIG** (1 U"). **Via
covering: Epoxy Filled & Capped (POFV)**, horizontal electroless copper
plating. **Mark on PCB: Remove Mark** — the board carries no order-mark token
at all (JLC support confirmed 2026-07-20 that the specify-position service is
discontinued, so the `JLCJLCJLCJLC` string was deleted rather than shipped).
Flying-probe fully tested, IPC Class 2, ink-jet silkscreen. **White solder
mask with black silk** and **lead-free / high-temp solder paste** — both
deliberate. Standard PCBA, **top side only**, parts selection by customer,
Confirm Production File **and** Confirm Parts Placement both Yes. Board
cleaning **No**, conformal coating **No** (U5 is a vented sensor). JLC grew
the panel to 70×71mm for its own edge rails; depanel-before-delivery Yes.
X-Ray inspection auto-added.

**Cost.** The itemised quote, the coupon, the shipping cap and the landed
total are [`ORDERING.md` §8](../../../ORDERING.md#8-quote-history); the two
charges quoted only after review (Depanel, and the PCBA remark charged after
their engineer reads it) are §8 and [§3](../../../ORDERING.md#3-assembly-options).

**Known items carried into the order, all consciously accepted:**
- **J3 (USB-C) renders ~1.3mm off its land in JLC's preview.** Established as
  a JLC 3D-model seating artifact, not a placement error: the whole model
  (housing, tails, shell legs) displaces as one rigid body, matching the
  `(0,−1.050,0)` correction `MODELS_3D` applies to that EasyEDA STEP. Board
  copper verified against the HRO drawing straight from the shipped gerbers
  (front shell slot 2.110, rear 6.290, NPTH 5.760). JLC support confirmed the
  model issue and that their engineer corrects it, with DFM pausing the job
  rather than proceeding. A PCBA remark asks them to place to the land
  pattern and not silently adjust it.
  - Datum, as built (respin 2026-07-20, `archive/proofs/j3-datum/`: datasheet
    content-stream parse, 1200dpi raster and STEP, three methods agreeing to
    ≤0.005mm). HRO's `5.79` is PCB edge → ⌀0.60 NPTH post centreline, not to
    the pad row, and `4.18` is shell-slot centre to shell-slot centre. The
    front shell slot therefore sits 2.11mm from the edge, not 0.695: J3 had
    been 1.415mm too far north, fixed as `PLACE["J3"]` y 1.745 → 3.160.
    Intended mouth overhang 0.490 = HRO's 2.600 − 2.110. Gerber cross-check
    against HRO: 2.110 (2.1078), 6.290 (6.2794).
  - Land, as built (`archive/proofs/j3-land/`, solder foot isolated from the
    STEP by colour, planarity and z=0, measured 0.850mm). The stock KiCad land
    left +0.080mm heel protrusion (below IPC-7351B *Least* 0.25, negative
    under the tolerance stack) while spending +0.520 on toe. The footprint is a
    project fork, `local:USB_C_Receptacle_HRO_TYPE-C-31-M-12`, SMT row shifted
    0.170mm toward the mouth, NPTH posts 0.65 → 0.60mm (HRO's own value; it
    makes the shift legal at the 0.25mm `hole_clearance` rule). Result: heel
    +0.250 / toe +0.350, 100% of the 0.200mm heel-fillet zone covered.
  - The `edge-clearance-usb-c` DRU rule and its `drc_summary` waiver were
    deleted. They waived 2 `copper_edge_clearance` errors from the front shell
    pad hanging 0.105mm off the board edge, a symptom of the placement error.
    Edge web 1.510mm; full-severity DRC REAL=0 WAIVED=0 with no J3 exception.
    `check_pcb.py` §9b asserts the datasheet chain (front slot 2.110 from the
    edge, 4.180 slot span, 3.650 to the NPTH, 4.925 to the pad row) plus "no
    shell pad overhangs the edge"; §9b(b) pins the front slot at 2.110 ±0.05,
    so a datum error of this size fails the gate by ~25×; it passes.
  - Copper re-routed after the move: VBUS, D+ and D− to the y7.035 pad row,
    plus EPD_BUSY, EPD_RST and the VSYS north crossing.
  - JLC chat 2026-07-20 (agent Oscar), verbatim: *"you can proceed to order …
    sometimes our system's 3d model have issue causing the part misalign … our
    engineer will manually correct it for you"*, *"if there is any issue our
    engineer will inform you via email"*; asked whether misalignment has to be
    flagged explicitly or is caught anyway: *"yes it will be pause if issue
    were found … our engineer will review for you first … if there is any
    issue it will pause and send you email … it will not proceed without your
    confirmation"*. DFM review is a hard gate on their side, not an opt-in;
    that closes the residual pick-and-place-origin question as far as a
    frontline answer can. The preview offset is the `(0,−1.050,0)` seating
    correction: the EasyEDA STEP's origin is the front-shell reference, not
    the land centroid, and JLC's viewer applies no such correction.
- **J3 and J4 CPL rotation deltas were never preview-verified** (both `0`,
  `confidence: low`). Covered by Confirm Parts Placement + the DFM gate.
- **D1's delta needed no re-verification** despite its `unverified` marker:
  its `0` was directly preview-verified 2026-07-18 (cathode cue S), and a
  rotation delta corrects a footprint↔library convention offset, so it is
  independent of the 90°→180° placement change that voided the annotation.
- Deferred polish, unchanged: 6 single-via GND SPOF ties, 4 narrow necks,
  34 sub-0.05mm slivers, 15 acute corners.
