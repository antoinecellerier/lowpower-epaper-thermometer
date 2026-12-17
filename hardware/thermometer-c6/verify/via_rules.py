#!/usr/bin/env python3
"""Via placement rules for the rev B layout, checked on a saved board.

 a. Via in pad: no via touches the copper of any pad, except a via lying
    wholly inside an exposed ground pad whose datasheet calls for ground vias
    (VIA_PAD_OK: U1.49 and U7.25).
 b. Metal bodies: no via touches the body outline of a part in METAL_BODIES
    (the USB-C shell, the switches, L1 and the crystals). The outline is the
    bounding box of the footprint's F.Fab graphics, which draw each body as a
    rectangle. A footprint
    without F.Fab graphics falls back to its courtyard, and the report says so.
 c. Mask dam: every via's annulus edge is at least MASK_DAM from every pad
    mask opening (pad shape grown by its solder-mask expansion, F and B
    side), except the opening of a pad the via sits inside. MASK_DAM is the
    JLC plugged-via figure in REV-B.md "Layout constraints for the
    re-layout": plugged via to a mask opening, 0.35mm minimum.
 d. 32k crystal (Espressif hardware design guidelines, same REV-B.md
    table): no via on XTAL_32K_P or XTAL_32K_N anywhere, and under Y1's body
    no via at all and no track of any other net on any layer. GND tracks are
    allowed under Y1: the guideline forbids a signal trace there, and ground
    is the reference it asks for.

Every distance is to the via's copper annulus (its outer diameter).

Usage: python3 verify/via_rules.py [BOARD]
  BOARD defaults to the committed thermometer-c6.kicad_pcb.
Exit 0 = all rules hold, exit 1 = violations, one line each.
check_pcb.py runs the same checks through check(board).
"""

import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
BOARD_PATH = os.path.join(PROJECT, "thermometer-c6.kicad_pcb")
ORIGIN = 100.0  # board-relative mm, as pcb_layout.BOARD["origin"]

# Pads that may hold a via: exposed or centre ground pads whose datasheet
# calls for ground vias (ESP32-C6-MINI-1 pad 49, SX1231H pad 25).
VIA_PAD_OK = {("U1", "49"), ("U7", "25")}
METAL_BODIES = ("J3", "SW1", "SW2", "SW3", "SW4", "SW5", "L1", "Y1", "Y2")
MASK_DAM = 0.35  # mm
XTAL_NETS = {"XTAL_32K_P", "XTAL_32K_N"}
XTAL_REF = "Y1"
MAX_ERR = 1000  # nm, polygon approximation of round pad corners


def _mm(v):
    return v / 1e6


def _xy(v):
    return (round(v.x / 1e6 - ORIGIN, 3), round(v.y / 1e6 - ORIGIN, 3))


def _outlines(polyset):
    out = []
    for i in range(polyset.OutlineCount()):
        o = polyset.Outline(i)
        out.append([(o.CPoint(k).x, o.CPoint(k).y) for k in range(o.PointCount())])
    return out


def _seg_dist(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / n))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def _inside(p, pts):
    x, y = p
    hit = False
    for i in range(len(pts)):
        (x1, y1), (x2, y2) = pts[i], pts[i - 1]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def _edge_dist(p, pts):
    return min(_seg_dist(p, pts[i - 1], pts[i]) for i in range(len(pts)))


def poly_relation(p, outlines):
    """(inside, distance from p to the nearest outline edge), in nm."""
    inside = any(_inside(p, o) for o in outlines)
    return inside, min(_edge_dist(p, o) for o in outlines)


def pad_poly(pad, layer, grow=0):
    ps = pcbnew.SHAPE_POLY_SET()
    pad.TransformShapeToPolygon(ps, layer, grow, MAX_ERR, pcbnew.ERROR_INSIDE)
    return _outlines(ps)


def body_rect(fp):
    """(x1, y1, x2, y2) nm and its source: F.Fab graphics bbox, else courtyard."""
    xs, ys = [], []
    for g in fp.GraphicalItems():
        if g.GetLayer() == pcbnew.F_Fab and isinstance(g, pcbnew.PCB_SHAPE):
            bb = g.GetBoundingBox()
            xs += [bb.GetLeft(), bb.GetRight()]
            ys += [bb.GetTop(), bb.GetBottom()]
    if xs:
        return (min(xs), min(ys), max(xs), max(ys)), "F.Fab"
    bb = fp.GetCourtyard(pcbnew.F_CrtYd).BBox()
    return (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom()), "courtyard"


def rect_dist(p, r):
    """Distance from p to rectangle r (0 inside), nm."""
    dx = max(r[0] - p[0], 0, p[0] - r[2])
    dy = max(r[1] - p[1], 0, p[1] - r[3])
    return math.hypot(dx, dy)


def seg_rect_dist(a, b, r):
    """Distance between segment a-b and rectangle r (0 when they touch)."""
    if rect_dist(a, r) == 0 or rect_dist(b, r) == 0:
        return 0.0
    corners = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
    edges = [(corners[i - 1], corners[i]) for i in range(4)]

    def cross(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    for c, d in edges:
        if (cross(a, b, c) > 0) != (cross(a, b, d) > 0) and \
                (cross(c, d, a) > 0) != (cross(c, d, b) > 0):
            return 0.0
    return min([_seg_dist(c, a, b) for c in corners]
               + [_seg_dist(a, c, d) for c, d in edges]
               + [_seg_dist(b, c, d) for c, d in edges])


def check(board):
    """All four rules on a loaded board; returns a list of violation lines."""
    out = []
    vias = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    pads = []  # (ref, number, pad, copper outlines, [mask outlines per side])
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            if not pad.IsOnCopperLayer():
                continue  # paste-only apertures (a QFN's split paste) are not pads
            cu = pcbnew.F_Cu if pad.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
            masks = [pad_poly(pad, cu, pad.GetSolderMaskExpansion(m))
                     for m in (pcbnew.F_Mask, pcbnew.B_Mask) if pad.IsOnLayer(m)]
            pads.append((fp.GetReference(), str(pad.GetNumber()), pad,
                         pad_poly(pad, cu), masks))
    bodies = {}
    for ref in METAL_BODIES:
        fp = board.FindFootprintByReference(ref)
        if fp is None:
            out.append(f"b: {ref} missing from the board")
            continue
        rect, src = body_rect(fp)
        if src != "F.Fab":
            out.append(f"b: {ref} has no F.Fab body; checked against its courtyard")
        bodies[ref] = rect

    for v in vias:
        c = (v.GetPosition().x, v.GetPosition().y)
        r = v.GetWidth(pcbnew.F_Cu) / 2
        net = v.GetNetname()
        tag = f"via {net} at {_xy(v.GetPosition())}"
        inside_of = set()
        for ref, num, _pad, cu, _masks in pads:
            inside, d = poly_relation(c, cu)
            if inside:
                inside_of.add((ref, num))
            if not inside and d >= r:
                continue
            # a: touches this pad's copper
            if (ref, num) in VIA_PAD_OK and inside and d >= r:
                continue
            why = ("wholly inside" if inside and d >= r else
                   "centre inside, annulus crosses the edge of" if inside else
                   f"annulus overlaps by {_mm(r - d):.3f}mm")
            out.append(f"a: {tag} {why} pad {ref}.{num}")
        for ref, num, _pad, _cu, masks in pads:
            if (ref, num) in inside_of:
                continue
            for m in masks:
                inside, d = poly_relation(c, m)
                gap = -1.0 if inside else _mm(d - r)
                if gap < MASK_DAM:
                    out.append(f"c: {tag} annulus is {gap:.3f}mm from pad "
                               f"{ref}.{num}'s mask opening, need {MASK_DAM}")
                    break
        for ref, rect in bodies.items():
            if rect_dist(c, rect) < r:
                out.append(f"b: {tag} is under {ref}'s metal body")
        if net in XTAL_NETS:
            out.append(f"d: {tag} is on a 32k crystal net")
        if XTAL_REF in bodies and rect_dist(c, bodies[XTAL_REF]) < r:
            out.append(f"d: {tag} is under {XTAL_REF}")

    if XTAL_REF in bodies:
        rect = bodies[XTAL_REF]
        for t in board.GetTracks():
            if t.Type() == pcbnew.PCB_VIA_T or t.GetNetname() in XTAL_NETS | {"GND"}:
                continue
            a = (t.GetStart().x, t.GetStart().y)
            b = (t.GetEnd().x, t.GetEnd().y)
            if seg_rect_dist(a, b, rect) < t.GetWidth() / 2:
                out.append(f"d: {t.GetNetname()} track on {t.GetLayerName()} "
                           f"{_xy(t.GetStart())}-{_xy(t.GetEnd())} runs under "
                           f"{XTAL_REF}")
    return out


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else BOARD_PATH
    board = pcbnew.LoadBoard(path)
    bad = check(board)
    n = sum(1 for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T)
    if bad:
        print(f"via_rules: {len(bad)} VIOLATIONS ({n} vias)")
        for line in bad:
            print(" ", line)
        sys.exit(1)
    print(f"via_rules: OK ({n} vias)")


if __name__ == "__main__":
    main()
