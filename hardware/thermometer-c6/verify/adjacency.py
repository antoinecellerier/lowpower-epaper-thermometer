#!/usr/bin/env python3
"""Part-by-part adjacency audit of a placement: is every part next to what it
connects to?

Usage: python3 verify/adjacency.py [BOARD] [--all] [--gnd-pairs]
  BOARD        board file (default: the committed thermometer-c6.kicad_pcb)
  --all        also print every audited pin with its nearest partner
  --gnd-pairs  also count GND pads that have another part's GND pad within
               1.0 mm edge to edge (candidates for one shared via)

Prints "audited N parts, flagged M; penalty P" and one line per flagged part.
Exit 1 if any part is flagged, else 0 (a review aid, not part of the gate:
the flagged parts are expected to carry a recorded justification).

Definitions, so the numbers are reproducible:
  Audited parts. Every footprint except the fixed anchors H1, H2, U1, J1, J3,
    J4, SW1, SW2 and U5.
  Pin distance. For each pad whose net is set, is not GND (GND is available
    everywhere on the planes) and is not "unconnected-...", the nearest pad of
    the same net on ANOTHER footprint, measured pad bounding box to pad
    bounding box (edge to edge, 0 when they overlap). Tracks are ignored.
  Counted pins. A rail pin (+3V3, VBAT, VSYS, VBUS, EPD_VCC) never justifies a
    position, so it is never counted (decoupling distance is a separate rule).
    A long-haul net (the six EPD lines, SDA, SCL, USB_D+, USB_D-, EN, BOOT) is
    not counted for an IC, FET or connector at its end, but it is for a
    passive (R*, C*, D1, D3), which must sit at one end of it.
  Thresholds. A counted pin is flagged beyond 3.5 mm for a footprint whose
    name starts with C_0805, R_0805, SOT-23, SOT-323, D_SOD, D_SMA, TSOT,
    L_Sunlord, Crystal or LED_0603; beyond 2.5 mm for everything else.
  Facing. A counted pin with its partner more than 1.0 mm away is flagged
    "faces away / sits behind" when either (a) the pin points away from the
    partner pad: the dot product of (pin - part origin) and (partner - part
    origin) is negative, partner origin within 8 mm; or (b) the partner pad lies
    behind the partner's own body: farther from this part's origin than the
    partner part's origin is, by more than 0.5 mm, partner not an anchor and
    within 8 mm. Part origin = footprint position.
  Function pairs. Each pair below is flagged when its two courtyard bounding
    boxes are farther apart (edge to edge) than the longer side of the larger
    one: R22/R23, R20/R21, C29/R21, R6/C9, R18/Q4, R19/Q5, Q5/Q4, R12/Q2,
    R24/Q2, C28/Q2, R13/Q3, R14/Q3, R3/U4, R4/D1, R8/D3, R5/Q1, R10/R11, C6/U4.
  Penalty. Sum over counted pins of max(0, distance - threshold), plus 1.5 per
    facing flag, plus each pair's excess gap. Lower is better; only for
    comparing placements of the same board.
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from geom import DEFAULT_BOARD, load, rel  # noqa: E402

import pcbnew  # noqa: E402

ANCHORS = {"H1", "H2", "U1", "J4", "J3", "J1", "SW1", "SW2", "U5"}
BIG = ("C_0805", "R_0805", "SOT-23", "SOT-323", "D_SOD", "D_SMA", "TSOT",
       "L_Sunlord", "Crystal", "LED_0603")
RAILS = {"+3V3", "VBAT", "VSYS", "VBUS", "EPD_VCC"}
LONG = {"EPD_BUSY", "EPD_RST", "EPD_DC", "EPD_CS", "EPD_SCK", "EPD_MOSI",
        "SDA", "SCL", "USB_D+", "USB_D-", "EN", "BOOT"}
PAIRS = [("R22", "R23"), ("R20", "R21"), ("C29", "R21"), ("R6", "C9"),
         ("R18", "Q4"), ("R19", "Q5"), ("Q5", "Q4"), ("R12", "Q2"),
         ("R24", "Q2"), ("C28", "Q2"), ("R13", "Q3"), ("R14", "Q3"),
         ("R3", "U4"), ("R4", "D1"), ("R8", "D3"), ("R5", "Q1"),
         ("R10", "R11"), ("C6", "U4")]


def bbox(item):
    b = item.GetBoundingBox() if not isinstance(item, pcbnew.SHAPE_POLY_SET) else item.BBox()
    x1, y1 = rel(pcbnew.VECTOR2I(b.GetLeft(), b.GetTop()))
    x2, y2 = rel(pcbnew.VECTOR2I(b.GetRight(), b.GetBottom()))
    return (x1, y1, x2, y2)


def rdist(a, b):
    dx = max(0.0, a[0] - b[2], b[0] - a[2])
    dy = max(0.0, a[1] - b[3], b[1] - a[3])
    return math.hypot(dx, dy)


def passive(ref):
    return ref[0] in "RC" or ref in ("D1", "D3")


def counted(ref, net):
    if net in RAILS:
        return False
    if net in LONG and not passive(ref):
        return False
    return True


def threshold(fpname):
    return 3.5 if fpname.startswith(BIG) else 2.5


def collect(board):
    parts = {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        pads = []
        for p in fp.Pads():
            pads.append((str(p.GetNumber()), p.GetNetname(), rel(p.GetPosition()), bbox(p)))
        cy = fp.GetCourtyard(pcbnew.F_CrtYd)
        parts[ref] = dict(origin=rel(fp.GetPosition()), pads=pads,
                          fpname=fp.GetFPID().GetLibItemName().wx_str(),
                          crt=bbox(cy) if cy.OutlineCount() else None)
    return parts


def audit(parts):
    idx = {}
    for ref, d in parts.items():
        for num, net, c, bb in d["pads"]:
            if net and net != "GND" and not net.startswith("unconnected"):
                idx.setdefault(net, []).append((ref, num, c, bb))
    rows, penalty = {}, 0.0
    for ref, d in sorted(parts.items()):
        if ref in ANCHORS:
            continue
        thr = threshold(d["fpname"])
        x0, y0 = d["origin"]
        res, flags = [], []
        for num, net, c, bb in d["pads"]:
            if not net or net == "GND" or net.startswith("unconnected"):
                continue
            cands = [(rdist(bb, ob), oref, onum, oc) for oref, onum, oc, ob in idx.get(net, [])
                     if oref != ref]
            if not cands:
                continue
            dist, oref, onum, oc = min(cands)
            px, py = parts[oref]["origin"]
            away = ((c[0] - x0) * (oc[0] - x0) + (c[1] - y0) * (oc[1] - y0)) < 0 \
                and math.hypot(oc[0] - x0, oc[1] - y0) < 8
            behind = (math.dist((x0, y0), oc) > math.dist((x0, y0), (px, py)) + 0.5
                      and oref not in ANCHORS and math.dist((x0, y0), (px, py)) < 8)
            facing = (away or behind) and dist > 1.0
            res.append((num, net, dist, f"{oref}.{onum}", counted(ref, net)))
            if not counted(ref, net):
                continue
            penalty += max(0.0, dist - thr) + (1.5 if facing else 0.0)
            if dist > thr:
                flags.append(f"pin {num} {net} {dist:.2f}mm from {oref}.{onum}")
            if facing:
                flags.append(f"pin {num} {net} faces away from / sits behind {oref}.{onum}")
        rows[ref] = [res, flags]
    for a, b in PAIRS:
        if a not in parts or b not in parts or not parts[a]["crt"] or not parts[b]["crt"]:
            continue
        ca, cb = parts[a]["crt"], parts[b]["crt"]
        gap = rdist(ca, cb)
        longest = max(ca[2] - ca[0], ca[3] - ca[1], cb[2] - cb[0], cb[3] - cb[1])
        if gap > longest:
            penalty += gap - longest
            for r in (a, b):
                if r in rows:
                    rows[r][1].append(f"pair {a}/{b} {gap:.2f}mm apart (> {longest:.2f})")
    return rows, penalty


def gnd_pairs(parts):
    g = [(ref, bb) for ref, d in parts.items() for num, net, c, bb in d["pads"] if net == "GND"]
    n = sum(1 for ref, bb in g if any(r2 != ref and rdist(bb, b2) <= 1.0 for r2, b2 in g))
    return n, len(g)


def main(argv):
    pos = [a for a in argv if not a.startswith("--")]
    parts = collect(load(pos[0] if pos else DEFAULT_BOARD, fill=False))
    rows, penalty = audit(parts)
    flagged = {r: f for r, (res, f) in rows.items() if f}
    print(f"audited {len(rows)} parts, flagged {len(flagged)}; penalty {penalty:.1f}")
    for r in sorted(flagged):
        print(f"  {r:4} " + "; ".join(dict.fromkeys(flagged[r])))
    if "--all" in argv:
        for r in sorted(rows):
            print(f"  {r:4} " + ", ".join(f"{n}:{net} {d:.2f}->{w}{'' if c else ' (not counted)'}"
                                         for n, net, d, w, c in rows[r][0]))
    if "--gnd-pairs" in argv:
        n, tot = gnd_pairs(parts)
        print(f"GND pads with another part's GND pad within 1.0 mm: {n} of {tot}")
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
