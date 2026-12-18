#!/usr/bin/env python3
"""Tidiness survey of the routed board: the yardstick for a trace clean-up.

Usage: python3 verify/tidy_survey.py [BOARD] [--wiggles|--detours|--vias|--spacing] [-v] [--top N]

Four read-only sections, all measured from the board file. With no section
flag it prints the one-line summary of each; a flag prints that section's
detail (-v lists every item, --top N caps the tables, default 30).

  wiggles  per-segment and per-joint oddities:
             micro   segment shorter than 0.15 mm
             skew    segment off the 45-degree grid
             jog     short sideways step between two parallel runs (<= 0.45 mm)
             acute   turn sharper than 90 degrees
           and per chain (a run between junctions): corner count and `excess`,
           its length minus the shortest 45-degree path between its two ends.
  detours  per net: routed track length against the shortest 45-degree tree
           joining its pads. The floor ignores every obstacle, so some extra is
           unavoidable; the table ranks where to look, it does not judge.
  vias     per via: copper-to-board-edge distance and the track length to the
           nearest same-net pad on either layer.
  spacing  slack between parallel neighbours: for each pair of other-net
           segments on one layer that run side by side for 1 mm or more,
           within 2 mm, the gap beyond the minimum pitch times the length
           they share, in mm2. It is the area packing the lanes would hand
           back. The minimum pitch uses 0.2 mm clearance, 0.3 mm when either
           net is high-voltage; fan-out exceptions are not modelled.

Exits 0 always: this is a measurement, not a gate. `generator/straighten.py`
removes what a single polyline can fix; the trace-tidy skill covers the rest
and `verify/tidy_log.py` records what was tried.
"""
import collections
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from geom import load, rel  # noqa: E402

MICRO = 0.15
JOG = 0.45
VIA_R = 0.3


def L(a, c):
    return math.hypot(c[0] - a[0], c[1] - a[1])


def ang(a, c):
    return math.degrees(math.atan2(c[1] - a[1], c[0] - a[0]))


def turn(a, b, c):
    return abs((ang(b, c) - ang(a, b) + 180) % 360 - 180)


def octile(a, c):
    dx, dy = abs(a[0] - c[0]), abs(a[1] - c[1])
    return max(dx, dy) + (math.sqrt(2) - 1) * min(dx, dy)


def on_seg(p, a, c, tol=0.02):
    ll = L(a, c)
    if ll < 1e-9:
        return L(p, a) < tol
    t = ((p[0] - a[0]) * (c[0] - a[0]) + (p[1] - a[1]) * (c[1] - a[1])) / ll / ll
    if t < -1e-6 or t > 1 + 1e-6:
        return False
    return L(p, (a[0] + t * (c[0] - a[0]), a[1] + t * (c[1] - a[1]))) < tol


def read(board):
    r4 = lambda p: (round(p[0], 4), round(p[1], 4))  # noqa: E731
    segs, vias, pads = [], [], []
    for t in board.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            vias.append((t.GetNetname(), r4(rel(t.GetPosition()))))
        elif t.Type() == pcbnew.PCB_TRACE_T:
            segs.append((t.GetNetname(), board.GetLayerName(t.GetLayer()),
                         r4(rel(t.GetStart())), r4(rel(t.GetEnd())),
                         t.GetWidth() / 1e6))
    for fp in board.Footprints():
        for p in fp.Pads():
            bb = p.GetBoundingBox()
            x1, y1 = rel(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop()))
            x2, y2 = rel(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom()))
            lay = [n for n, l in (("F.Cu", pcbnew.F_Cu), ("B.Cu", pcbnew.B_Cu))
                   if p.GetLayerSet().Contains(l)]
            pads.append((p.GetNetname(), lay, x1, y1, x2, y2,
                         fp.GetReference() + "." + p.GetNumber(),
                         r4(rel(p.GetPosition()))))
    return segs, vias, pads


def wiggles(segs, vias, pads):
    out = collections.defaultdict(list)
    adj = collections.defaultdict(list)
    for i, (n, l, a, c, _w) in enumerate(segs):
        adj[(n, l, a)].append(i)
        adj[(n, l, c)].append(i)

    def other(i, p):
        return segs[i][3] if segs[i][2] == p else segs[i][2]

    def in_pad(n, l, p):
        return any(pn == n and l in pl and x1 - 0.01 <= p[0] <= x2 + 0.01
                   and y1 - 0.01 <= p[1] <= y2 + 0.01
                   for pn, pl, x1, y1, x2, y2, _r, _c in pads)

    def junction(n, l, p):
        return len(adj[(n, l, p)]) != 2 or in_pad(n, l, p) \
            or any(vn == n and L(p, vp) < 0.02 for vn, vp in vias)

    for n, l, a, c, _w in segs:
        ln = L(a, c)
        if ln < MICRO:
            out["micro"].append(f"{n} {l} {a}-{c} len {ln:.3f}")
        else:
            r = ang(a, c) % 45
            if min(r, 45 - r) > 0.6:
                out["skew"].append(f"{n} {l} {a}-{c} angle {ang(a, c):.1f}")
    for (n, l, p), ids in adj.items():
        if len(ids) != 2:
            continue
        u, v = other(ids[0], p), other(ids[1], p)
        if L(u, p) > 0.05 and L(p, v) > 0.05 and turn(u, p, v) > 91:
            out["acute"].append(f"{n} {l} at {p} turn {turn(u, p, v):.0f}")
    for i, (n, l, a, c, _w) in enumerate(segs):
        if not 0.05 < L(a, c) < 1.2:
            continue
        ia = [j for j in adj[(n, l, a)] if j != i]
        ic = [j for j in adj[(n, l, c)] if j != i]
        if len(ia) != 1 or len(ic) != 1:
            continue
        pa, pc = other(ia[0], a), other(ic[0], c)
        if L(pa, a) < 0.8 or L(c, pc) < 0.8:
            continue
        d1 = ang(pa, a)
        if abs((ang(c, pc) - d1 + 180) % 360 - 180) > 1:
            continue
        ux, uy = math.cos(math.radians(d1)), math.sin(math.radians(d1))
        off = abs((c[0] - a[0]) * (-uy) + (c[1] - a[1]) * ux)
        if 0.01 < off <= JOG:
            out["jog"].append(f"{n} {l} {a}-{c} offset {off:.2f}")
    seen, chains = set(), []
    for i, (n, l, a, c, _w) in enumerate(segs):
        if i in seen:
            continue
        for start in (a, c):
            if not junction(n, l, start):
                continue
            pts, cur, p = [start], i, start
            while cur not in seen:
                seen.add(cur)
                q = other(cur, p)
                pts.append(q)
                if junction(n, l, q):
                    break
                cur, p = [j for j in adj[(n, l, q)] if j != cur][0], q
            if len(pts) > 1:
                ln = sum(L(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
                bends = sum(1 for k in range(1, len(pts) - 1)
                            if turn(pts[k - 1], pts[k], pts[k + 1]) > 1)
                chains.append((ln - octile(pts[0], pts[-1]), bends, n, l,
                               pts[0], pts[-1], ln))
            break
    return out, chains


def detours(segs, vias, pads):
    by = collections.defaultdict(list)
    for n, _lay, _x1, _y1, _x2, _y2, _ref, ctr in pads:
        if n and not n.startswith("unconnected"):
            by[n].append(ctr)
    length = collections.Counter()
    for n, _l, a, c, _w in segs:
        length[n] += L(a, c)
    nv = collections.Counter(n for n, _p in vias)
    rows = []
    for n, pts in by.items():
        if n == "GND" or len(pts) < 2 or not length[n]:
            continue
        tree, rest, mst = [pts[0]], list(pts[1:]), 0.0
        while rest:
            dist, q = min((min(octile(p, q) for p in tree), q) for q in rest)
            mst += dist
            tree.append(q)
            rest.remove(q)
        rows.append((length[n] - mst, n, len(pts), length[n], mst, nv[n]))
    return sorted(rows, reverse=True)


def spacing(segs, hv):
    """[(slack mm2, layer, net, net, pitch, min pitch, shared mm, where)]"""
    rows = []
    for layer in ("F.Cu", "B.Cu"):
        S = [s for s in segs if s[1] == layer and L(s[2], s[3]) > 1.0]
        for s in S:
            ln = L(s[2], s[3])
            ux, uy = (s[3][0] - s[2][0]) / ln, (s[3][1] - s[2][1]) / ln
            best = None     # nearest neighbour on the left-hand side only,
            for q in S:     # so each pair is counted once
                if q[0] == s[0]:
                    continue
                qn = L(q[2], q[3])
                vx, vy = (q[3][0] - q[2][0]) / qn, (q[3][1] - q[2][1]) / qn
                if abs(ux * vy - uy * vx) > 0.02:
                    continue
                t0 = (q[2][0] - s[2][0]) * ux + (q[2][1] - s[2][1]) * uy
                t1 = (q[3][0] - s[2][0]) * ux + (q[3][1] - s[2][1]) * uy
                share = min(ln, max(t0, t1)) - max(0.0, min(t0, t1))
                off = (q[2][0] - s[2][0]) * (-uy) + (q[2][1] - s[2][1]) * ux
                if share < 1.0 or not 0 < off <= 2.0:
                    continue
                if best is None or off < best[0]:
                    best = (off, share, q)
            if best is None:
                continue
            off, share, q = best
            need = s[4] / 2 + q[4] / 2 + (0.3 if s[0] in hv or q[0] in hv
                                         else 0.2)
            if off - need > 0.05:
                rows.append(((off - need) * share, layer, s[0], q[0], off,
                             need, share,
                             (round((s[2][0] + s[3][0]) / 2, 1),
                              round((s[2][1] + s[3][1]) / 2, 1))))
    return sorted(rows, reverse=True)


def via_table(segs, vias, pads, size):
    rows = []
    for n, p in vias:
        edge = min(p[0], p[1], size[0] - p[0], size[1] - p[1]) - VIA_R
        # shortest authored run from the via to a same-net pad: walk track
        # ends outward from the via on each layer
        best = None
        for layer in ("F.Cu", "B.Cu"):
            front, done = [(0.0, p)], set()
            while front:
                front.sort()
                dist, q = front.pop(0)
                if q in done:
                    continue
                done.add(q)
                if any(pn == n and layer in pl and x1 <= q[0] <= x2
                       and y1 <= q[1] <= y2
                       for pn, pl, x1, y1, x2, y2, _r, _c in pads):
                    best = dist if best is None else min(best, dist)
                    break
                for sn, sl, a, c, _w in segs:
                    if sn != n or sl != layer:
                        continue
                    if on_seg(q, a, c):
                        for e in (a, c):
                            if e not in done:
                                front.append((dist + L(q, e), e))
        rows.append((edge, n, p, best))
    return sorted(rows)


def main():
    args = sys.argv[1:]
    verbose = "-v" in args
    top = int(args[args.index("--top") + 1]) if "--top" in args else 30
    pos = [a for i, a in enumerate(args) if not a.startswith("-")
           and (i == 0 or args[i - 1] != "--top")]
    board = load(pos[0], fill=False) if pos else load(fill=False)
    segs, vias, pads = read(board)
    bb = board.GetBoardEdgesBoundingBox()
    size = (bb.GetWidth() / 1e6, bb.GetHeight() / 1e6)
    section = next((a[2:] for a in args
                    if a in ("--wiggles", "--detours", "--vias",
                             "--spacing")), None)

    out, chains = wiggles(segs, vias, pads)
    rows = detours(segs, vias, pads)
    vt = via_table(segs, vias, pads, size)
    total = sum(c[6] for c in chains)
    if section is None or section == "wiggles":
        print(f"wiggles: micro {len(out['micro'])}  skew {len(out['skew'])}  "
              f"jog {len(out['jog'])}  acute {len(out['acute'])}  "
              f"corners {sum(c[1] for c in chains)}  length {total:.1f} mm  "
              f"chain excess {sum(max(0, c[0]) for c in chains):.1f} mm")
    if section == "wiggles":
        for k in ("micro", "skew", "jog", "acute"):
            for s in out[k] if verbose else out[k][:top]:
                print(f"  {k:6} {s}")
        print("  chains by excess (length - shortest 45-degree path):")
        for ex, bends, n, l, a, c, ln in sorted(chains, reverse=True)[:top]:
            print(f"    excess {ex:5.2f}  corners {bends:2d}  {n} {l} {a} -> {c}"
                  f"  len {ln:.1f}")
    if section is None or section == "detours":
        print(f"detours: signal nets routed {sum(r[3] for r in rows):.1f} mm, "
              f"floor {sum(r[4] for r in rows):.1f} mm, "
              f"{sum(1 for r in rows if r[0] >= 3)} nets 3 mm or more over")
    if section == "detours":
        print(f"  {'net':22} pads  routed  floor  extra  vias")
        for ex, n, k, ln, mst, v in rows if verbose else rows[:top]:
            print(f"  {n:22} {k:3d} {ln:7.1f} {mst:6.1f} {ex:6.1f} {v:4d}")
    if section is None or section == "vias":
        near = sum(1 for r in vt if r[0] < 1.0)
        print(f"vias: {len(vt)}, {near} with copper under 1.0 mm from the edge, "
              f"{sum(1 for r in vt if r[3] is not None and r[3] > 1.5)} "
              f"more than 1.5 mm of track from a same-net pad")
    if section is None or section == "spacing":
        import pcb as pcbgen
        hv = {pcbgen.build_net_maps()[2].get(n, n) for n in pcbgen.HV_NETS}
        sp = spacing(segs, hv)
        print("spacing: slack between parallel neighbours "
              + ", ".join(f"{lay} {sum(r[0] for r in sp if r[1] == lay):.0f} mm2"
                          for lay in ("F.Cu", "B.Cu"))
              + f", {sum(1 for r in sp if r[0] >= 2)} pairs of 2 mm2 or more")
    if section == "spacing":
        for a, lay, n1, n2, off, need, share, at in sp if verbose else sp[:top]:
            print(f"  {a:5.1f} mm2  {lay} {n1} | {n2}  pitch {off:.2f} "
                  f"(min {need:.2f}) over {share:.1f} mm near {at}")
    if section == "vias":
        print("  nearest the edge:")
        for edge, n, p, stub in vt if verbose else vt[:top]:
            print(f"    edge {edge:5.2f}  {n:14} {p}  stub "
                  f"{'-' if stub is None else format(stub, '.2f')}")
        print("  longest stub to a same-net pad:")
        for edge, n, p, stub in sorted((r for r in vt if r[3] is not None),
                                       key=lambda r: -r[3])[:top]:
            print(f"    stub {stub:5.2f}  {n:14} {p}  edge {edge:.2f}")


if __name__ == "__main__":
    main()
