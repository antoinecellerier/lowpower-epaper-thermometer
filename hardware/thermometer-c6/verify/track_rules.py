#!/usr/bin/env python3
"""Track hygiene DRC does not check: copper that is legal but awkward to
continue in the GUI.

Usage: python3 verify/track_rules.py [BOARD]

  a. A track end that lands inside a same-net pad stops on the pad centre,
     so KiCad's router picks the track up from the pad. Exempt: an end joined
     to another track end or a via, and a pad whose centre lies inside a
     keep-out rule area (the track stops short of the keep-out instead).
  b. No segment shorter than 0.01 mm.
  c. No width change where exactly two segments of one net meet outside a pad.
  d. A via that a same-net track's copper touches on a layer has a track end
     on its centre on that layer. A track that only passes over the via, or
     stops short with its copper overlapping it, connects for DRC but is not
     attached in the GUI: dragging it leaves the via behind.

Exits 1 when any rule is broken, 0 otherwise.
"""
import collections
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from geom import load, rel  # noqa: E402

CENTRE_TOL = 0.002
SLIVER = 0.01


def seg_dist(p, a, b):
    """Distance from p to the segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = dx * dx + dy * dy
    t = 0.0 if ln == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx
                                               + (p[1] - a[1]) * dy) / ln))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def check(board):
    """Return a list of violation strings for BOARD."""
    pads = []
    for fp in board.GetFootprints():
        for p in fp.Pads():
            bb = p.GetBoundingBox()
            x0, y0 = rel(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop()))
            x1, y1 = rel(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom()))
            pads.append((f"{fp.GetReference()}.{p.GetNumber()}", p.GetNetname(),
                         rel(p.GetPosition()), (x0, y0, x1, y1), p))
    keepouts = [z for z in board.Zones() if z.GetIsRuleArea()]

    def in_keepout(pad):
        return any(z.Outline().Contains(pad.GetPosition()) for z in keepouts)

    def pads_at(net, layer_id, pt):
        return [q for q in pads if q[1] == net and q[4].IsOnLayer(layer_id)
                and q[3][0] <= pt[0] <= q[3][2] and q[3][1] <= pt[1] <= q[3][3]]

    joins = collections.Counter()
    widths = collections.defaultdict(list)
    segs = []
    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            joins[tuple(round(v, 3) for v in rel(t.GetPosition()))] += 10
            continue
        a, e = rel(t.GetStart()), rel(t.GetEnd())
        segs.append((t, a, e))
        for pt in (a, e):
            k = tuple(round(v, 3) for v in pt)
            joins[k] += 1
            widths[(t.GetNetname(), t.GetLayer(), k)].append(
                round(t.GetWidth() / 1e6, 3))

    out = []
    for v in board.GetTracks():
        if v.Type() != pcbnew.PCB_VIA_T:
            continue
        c, r = rel(v.GetPosition()), v.GetWidth(pcbnew.F_Cu) / 2e6
        for lay in (pcbnew.F_Cu, pcbnew.B_Cu):
            near = [(a, e) for t, a, e in segs
                    if t.GetNetname() == v.GetNetname() and t.GetLayer() == lay
                    and seg_dist(c, a, e) < r + t.GetWidth() / 2e6]
            if near and not any(math.dist(c, p) <= CENTRE_TOL
                                for a, e in near for p in (a, e)):
                out.append(f"d: {v.GetNetname()} via at ({c[0]:.3f}, "
                           f"{c[1]:.3f}) has {pcbnew.LayerName(lay)} copper "
                           f"over it but no track end on its centre")
    for t, a, e in segs:
        net, lay = t.GetNetname(), t.GetLayer()
        if math.dist(a, e) < SLIVER:
            out.append(f"b: {net} segment at ({a[0]:.3f}, {a[1]:.3f}) is "
                       f"{math.dist(a, e) * 1000:.1f} um long")
        for pt in (a, e):
            if joins[tuple(round(v, 3) for v in pt)] > 1:
                continue
            hit = pads_at(net, lay, pt)
            if not hit:
                continue
            name, _, centre, _, pad = min(hit, key=lambda q: math.dist(pt, q[2]))
            d = math.dist(pt, centre)
            if d > CENTRE_TOL and not in_keepout(pad):
                out.append(f"a: {net} track ends at ({pt[0]:.3f}, {pt[1]:.3f}), "
                           f"{d:.3f} mm off the centre of {name}")
    for (net, lay, k), w in widths.items():
        if len(w) == 2 and w[0] != w[1] and not pads_at(net, lay, k):
            out.append(f"c: {net} changes width {w[0]} -> {w[1]} at "
                       f"({k[0]}, {k[1]})")
    return out


def main():
    args = sys.argv[1:]
    board = load(args[0], fill=False) if args else load()
    out = check(board)
    for line in out:
        print(line)
    print(f"track_rules: {'OK' if not out else f'{len(out)} FAILURES'}")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
