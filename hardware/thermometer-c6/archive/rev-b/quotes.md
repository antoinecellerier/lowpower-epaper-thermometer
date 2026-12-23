# Rev B quotes, 2026-11-13

JLCPCB quotes for the 45×32mm rev B at `18dcdd3`, before the radio and buttons
were added. The board is now 53.5×32mm with more parts, so neither total is a
price for it. A `§` number refers to the
[rev A checklist](../rev-a/ordering.md). Bare-board prices by layer count,
finish and quantity are in the
[design log](design-log.md#bare-pcb-quotes-2026-11-12).

## Rev B 2-layer variant, 2026-11-13

The 2-layer variant quotes at €150.60 for 5 PCBs and 4 assembled, before
coupon, shipping and any charge added after review.

Conditions: jlcpcb.com, `out/2layer/thermometer-c6-2layer-gerbers.zip` with the
BOM and CPL from the `rev B 18dcdd3` fab bundle, white mask, 1.6mm, ENIG,
tented vias, Standard PCBA top side, PCB 3 days, assembly 3–4 days. Screenshots:
[`archive/rev-b/quote-2026-11-13/`](quote-2026-11-13/).

| line | € | note |
|---|---|---|
| **PCB** | **20.09** | |
| — Surface Finish (ENIG) | 15.53 | |
| — Special Offer | 3.61 | |
| — Confirm Production file | 0.95 | |
| — Via Covering | 0.00 | tented |
| **Standard PCBA** | **130.51** | |
| — Feeders Loading | 44.79 | 32 items, €1.40 each (derived) |
| — Components (32 items) | 39.61 | |
| — Setup Fee | 23.25 | |
| — X-Ray Inspection | 11.92 | |
| — Stencil | 7.47 | |
| — SMT Assembly | 2.61 | |
| — Packaging | 0.45 | |
| — Confirm Parts Placement | 0.41 | |
| **Total** | **150.60** | weight 556.50g |

The BOM tab reads "34 parts detected, 40 parts confirmed" and bills 32 items:
C25741 and C318884 each merge two BOM lines, as on rev A. All 34 lines matched
their LCSC part. The 2–3 day assembly option is +€44.82.

Open:
- the depanel line and the PCBA remark charge, both quoted after review;
- what the "40 parts confirmed" count is;
- the rotation walk of the placement preview.

## Rev B 4-layer board, 2026-11-13

The 4-layer board quotes at €154.21 for 5 PCBs and 4 assembled, €3.61 more
than the 2-layer variant, with green mask against the variant's white.

Conditions: jlcpcb.com, `out/fab/thermometer-c6-gerbers-18dcdd3-2026-11-13.zip`
with its BOM and CPL, green mask, 1.6mm, ENIG 1U", inner copper 0.5oz, vias
plugged, via plating "Not Specified", min via 0.3mm, Standard PCBA top side,
depanel No, assembly remark No, before coupon and shipping. Screenshots:
[`archive/rev-b/quote-2026-11-13/`](quote-2026-11-13/).

| line | € | note |
|---|---|---|
| **PCB** | **23.70** | detected 32×45mm, grown to 71×70mm |
| — Surface Finish (ENIG) | 15.53 | |
| — Special Offer | 7.22 | 3.61 on the 2-layer variant |
| — Confirm Production file | 0.95 | |
| — Via Covering | 0.00 | plugged |
| **Standard PCBA, 4 assembled** | **130.51** | every line as the 2-layer entry |
| **Total, 4 assembled** | **154.21** | weight 556.50g |
| Standard PCBA, 3 assembled | 118.59 | cart, both variants |
| Total, 3 assembled | 142.29 | derived; 138.68 on the 2-layer variant |

The form accepts "Not Specified" via plating on 4 layers and bills no plating
line. White mask on 4 layers was €4.50 on 2026-11-12 and was not re-quoted. The
fourth assembled board costs €11.92 (derived). U5 (C5362283) and Y1 (C32346)
carry the notice "The processing of this component is difficult": the order is
reviewed after placement and a PCBA advanced option may be billed. The form
showed a DHL Express estimate of €21.24.

Coupons on the account page, 2026-11-13, conditions under "Details" unread:

| Coupon | € | Stated condition | Fits this order |
|---|---|---|---|
| PCBA Special Offer | 8.13 | over €0.90, until 2026-11-29 | yes |
| PCBA Special Offer | 5.42 | over €0.90, until 2026-11-29 | yes |
| JLCONE 4-Layer PCB $5 | 4.52 | over €4.52, JLCONE desktop app | through the app |
| JLCONE PCB $5 | 4.52 | over €1.81, JLCONE desktop app | through the app |
| JLCONE High-Layer PCB $30 | 27.09 | over €4.52 | no, 6 layers or more |
| 6-Layer PCB Special | 18.06 | over €4.52 | no, 6 layers |
| JLCONE PCBA $20 | 18.06 | over €90.30 | used, on the rev A order |
| PCBA $10 - EasyEDA Design | 9.03 | over €0.90 | no, EasyEDA designs |
| JLCONE Batch PCB / PCBA | 13.55 / 27.09 | over €903 | no |

The €27.09 and €18.06 the quote form advertised are the high-layer and 6-layer
coupons. The JLCONE desktop price for the PCB was €21.90 against €23.70 on the
web.

The cart and coupon pages, sources of the 3-assembled prices and this table, are
not among the archived screenshots: they show order numbers and account details.

Open:
- the charge for U5 and Y1 after review, and the PCBA remark charge;
- depanel was left at No; rev A took it at €2.58;
- white mask on 4 layers at qty 5;
- whether a PCB coupon and a PCBA coupon apply to one order together;
- the rotation walk of the placement preview.
