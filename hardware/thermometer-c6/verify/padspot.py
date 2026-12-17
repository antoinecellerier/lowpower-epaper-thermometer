#!/usr/bin/env python3
"""Where a bare bench pad could go on a net, on the back of the board.

Usage: python3 verify/padspot.py NET [NET ...] [--dia MM] [--reach MM] [BOARD]

For each net it scans the back side on a 0.05 mm grid and lists up to eight
spots, at least 1 mm apart, where a round pad of --dia (default 1.5, the
check_pcb minimum) clears every other net's B.Cu track, every via, every
B.Cu pad and the board edge. Spots on the net's own B.Cu track come first
(no stub), then spots within --reach mm of it (default 2.5), nearest first.

Per spot: the stub length to the net's B.Cu copper, the spare clearance to
the nearest obstacle, and the distance to the net's nearest via. A net with
no B.Cu copper lists nothing: it needs a via first.

A screen, not a verdict: it uses the netclass clearances (0.3 mm when either
net is high-voltage, else 0.2) and check_pcb's pad pitch, and knows nothing
of silk, courtyards on the back or the label a pad needs beside it. Trial the
pad and run the gate.
"""
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from geom import load, rel, pl  # noqa: E402
import check_pcb  # noqa: E402

import pcb as pcbgen  # noqa: E402  (geom put generator/ on the path)

# high-voltage nets under the names the board file uses
HV_NETS = {pcbgen.build_net_maps()[2].get(n, n) for n in pcbgen.HV_NETS}

VIA_R = 0.3
EDGE = 0.3


def dseg(p, a, c):
    dx, dy = c[0] - a[0], c[1] - a[1]
    ll = dx * dx + dy * dy
    t = 0 if ll == 0 else max(0, min(1, ((p[0] - a[0]) * dx
                                         + (p[1] - a[1]) * dy) / ll))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def main():
    args = sys.argv[1:]
    dia = float(args[args.index("--dia") + 1]) if "--dia" in args else check_pcb.TP_MIN_DIA
    reach = float(args[args.index("--reach") + 1]) if "--reach" in args else 2.5
    pos = [a for i, a in enumerate(args) if not a.startswith("--")
           and (i == 0 or args[i - 1] not in ("--dia", "--reach"))]
    boards = [a for a in pos if a.endswith(".kicad_pcb")]
    nets = [a for a in pos if not a.endswith(".kicad_pcb")]
    if not nets:
        sys.exit(__doc__)
    b = load(boards[0], fill=False) if boards else load(fill=False)
    r = dia / 2
    bw, bh = pl.BOARD["size"]
    segs = [(t.GetNetname(), rel(t.GetStart()), rel(t.GetEnd()),
             t.GetWidth() / 1e6) for t in b.GetTracks()
            if t.Type() == pcbnew.PCB_TRACE_T and t.GetLayer() == pcbnew.B_Cu]
    vias = [(t.GetNetname(), rel(t.GetPosition())) for t in b.GetTracks()
            if t.Type() == pcbnew.PCB_VIA_T]
    pads = []
    for fp in b.Footprints():
        for p in fp.Pads():
            if p.GetLayerSet().Contains(pcbnew.B_Cu):
                bb = p.GetBoundingBox()
                pads.append((rel(p.GetPosition()),
                             max(bb.GetWidth(), bb.GetHeight()) / 2e6,
                             fp.GetReference() in check_pcb.TEST_POINTS))

    def spare(p, net):
        """Smallest margin to any obstacle, or None when one is violated."""
        if min(p[0], p[1], bw - p[0], bh - p[1]) < r + EDGE:
            return None
        worst = 9.0
        for n, a, c, w in segs:
            if n == net:
                continue
            clr = 0.3 if (n in HV_NETS or net in HV_NETS) else 0.2
            m = dseg(p, a, c) - (r + w / 2 + clr)
            if m < 0:
                return None
            worst = min(worst, m)
        for _n, v in vias:   # the net's own vias too: no via in a pad
            m = math.hypot(p[0] - v[0], p[1] - v[1]) - (r + VIA_R + 0.4)
            if m < 0:
                return None
            worst = min(worst, m)
        for c, pr, is_tp in pads:
            need = check_pcb.TP_MIN_PITCH if is_tp else r + pr + 0.3
            m = math.hypot(p[0] - c[0], p[1] - c[1]) - need
            if m < 0:
                return None
            worst = min(worst, m)
        return worst

    for net in nets:
        own = [(a, c) for n, a, c, _w in segs if n == net]
        ownv = [v for n, v in vias if n == net]
        print(f"{net}: {len(own)} B.Cu segments, {len(ownv)} vias")
        if not own:
            print("  no B.Cu copper: the net needs a via before a back-side pad")
            continue
        found = []
        nx, ny = int(bw / 0.05), int(bh / 0.05)
        for ix in range(nx + 1):
            for iy in range(ny + 1):
                p = (round(ix * 0.05, 2), round(iy * 0.05, 2))
                stub = min(dseg(p, a, c) for a, c in own)
                if stub > reach:
                    continue
                m = spare(p, net)
                if m is not None:
                    dv = min([math.hypot(p[0] - v[0], p[1] - v[1])
                              for v in ownv] or [99.0])
                    found.append((stub, m, p, dv))
        on = sum(1 for f in found if f[0] <= 0.05)
        print(f"  legal grid points: {on} on the track, {len(found)} within "
              f"{reach} mm")
        shown = []
        for stub, m, p, dv in sorted(
                found, key=lambda f: (f[0] > 0.05, -f[1] if f[0] <= 0.05
                                      else f[0] * 2 - f[1])):
            if all(math.hypot(p[0] - q[0], p[1] - q[1]) > 1.0 for q in shown):
                shown.append(p)
                print(f"  {p}  stub {stub:.2f} mm, spare {m:.2f} mm, "
                      f"own via {dv:.2f} mm away")
            if len(shown) >= 8:
                break


if __name__ == "__main__":
    main()
