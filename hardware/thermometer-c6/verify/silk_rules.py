#!/usr/bin/env python3
"""Silkscreen text against via holes: a hole through a glyph makes the label
hard to read, and the fab prints no ink there.

Usage: python3 verify/silk_rules.py [BOARD]

No via's drilled hole cuts more than MAX_CUT into a stroke of the board's own
silkscreen text, either side. A new via site keeps MIN_GAP (straighten.py). ACCEPTED lists texts no free spot was found for.
Exits 1 when any text is hit, 0 otherwise.
"""
import os
import sys

import pcbnew
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from geom import load, rel  # noqa: E402

HOLE_R = 0.15
MIN_GAP = 0.05     # mm, for choosing a site
MAX_CUT = 0.02     # mm, finer than silkscreen prints
ACCEPTED = {"3.7V"}


def texts(board):
    """[(text, shape)] of the board-level silkscreen text, in board mm."""
    out = []
    for t in board.GetDrawings():
        if not isinstance(t, pcbnew.PCB_TEXT) \
                or t.GetLayer() not in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            continue
        ps = pcbnew.SHAPE_POLY_SET()
        t.TransformTextToPolySet(ps, 0, pcbnew.FromMM(0.005),
                                 pcbnew.ERROR_INSIDE)
        polys = []
        for i in range(ps.OutlineCount()):
            rings = [ps.Outline(i)] + [ps.Hole(i, h)
                                       for h in range(ps.HoleCount(i))]
            rings = [[rel(o.CPoint(k)) for k in range(o.PointCount())]
                     for o in rings]
            polys.append(Polygon(rings[0], rings[1:]).buffer(0))
        if polys:
            out.append((t.GetText(), unary_union(polys)))
    return out


def gap(shapes, p):
    """Clearance from a via hole at p to the nearest text stroke."""
    best = 9.0
    for _text, g in shapes:
        x1, y1, x2, y2 = g.bounds
        if x1 - 1 < p[0] < x2 + 1 and y1 - 1 < p[1] < y2 + 1:
            best = min(best, g.distance(Point(p)) - HOLE_R)
    return best


def check(board):
    """Return a list of violation strings for BOARD."""
    out = []
    vias = [(t.GetNetname(), rel(t.GetPosition())) for t in board.GetTracks()
            if t.Type() == pcbnew.PCB_VIA_T]
    for text, g in texts(board):
        if text in ACCEPTED:
            continue
        for net, p in vias:
            d = gap([(text, g)], p)
            if d < -MAX_CUT:
                out.append(f"via {net} at ({p[0]:.3f}, {p[1]:.3f}): hole cuts "
                           f"{-d:.3f} mm into the text {text!r}")
    return out


def main():
    args = sys.argv[1:]
    board = load(args[0], fill=False) if args else load()
    out = check(board)
    for line in out:
        print(line)
    print(f"silk_rules: {'OK' if not out else f'{len(out)} FAILURES'}")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
