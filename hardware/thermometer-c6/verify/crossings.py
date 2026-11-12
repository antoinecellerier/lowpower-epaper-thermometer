#!/usr/bin/env python3
"""Airwire crossings and airwire length of a placement (the "lane metric").

Usage: python3 verify/crossings.py [BOARD] [--exclude NET,NET,...] [--vs REV_OR_BOARD]
  BOARD       board file (default: the committed thermometer-c6.kicad_pcb)
  --exclude   nets left out of the lane metric, replacing the default: the six
              EPD lines U1 -> J4 (EPD_BUSY, EPD_RST, EPD_DC, EPD_CS, EPD_SCK,
              EPD_MOSI), which run on the In2 lane documented in pcb_layout.py.
              Give an empty value (--exclude=) to exclude nothing.
  --vs        baseline: a board file OR a git rev (the board file is read from
              that rev, e.g. --vs 51aae2c); prints the delta per total and per
              net pair.

Prints two totals, the lane metric and the all-net count, then the lane-metric
crossings grouped by net pair. Exit 0 always (a metric, not a gate).

Definitions, so the numbers are reproducible:
  Pads. Every footprint pad whose net is set, is not GND (it goes to the
    planes) and is not an "unconnected-..." net. A pad is a node at its
    centre. Pads of one footprint that share a pad number (J3's paired USB-C
    pins, the buttons' two legs, U1's GND array) are already joined inside
    the part, so they are tied at zero cost and never drawn as an airwire.
  Airwires. Per net, a minimum spanning tree over its pad centres by straight
    Euclidean distance (Prim, starting from the net's first pad in board
    order; equal distances break by that order). Each tree edge between two
    distinct pads is one airwire. Tracks, vias and zones are ignored: this is
    a pad-only placement metric, so a routed board reports the same numbers
    as the bare placement, not KiCad's ratsnest of what is still unrouted.
  Crossing. Two airwires of DIFFERENT nets whose segments properly intersect:
    both orientation products strictly negative (tolerance 1e-12 mm^2), so
    touching endpoints and collinear overlaps do not count. Airwires of the
    same net never count (spanning-tree artefacts).
  Classes. SS signal x signal, SP signal x power, PP power x power, with power
    = +3V3, VBAT, VSYS, VBUS, EPD_VCC.
  Airwire length. Sum of all airwire lengths, mm.
"""

import collections
import math
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from geom import DEFAULT_BOARD, PROJECT, load, rel  # noqa: E402

BOARD_IN_REPO = "hardware/thermometer-c6/thermometer-c6.kicad_pcb"
EPD_LANE = ("EPD_BUSY", "EPD_RST", "EPD_DC", "EPD_CS", "EPD_SCK", "EPD_MOSI")
POWER = {"+3V3", "VBAT", "VSYS", "VBUS", "EPD_VCC"}


def nodes(board):
    """{net: [((ref, padnum), (x, y)), ...]} in board order."""
    out = collections.OrderedDict()
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        for pad in fp.Pads():
            net = pad.GetNetname()
            if not net or net == "GND" or net.startswith("unconnected"):
                continue
            out.setdefault(net, []).append(((ref, str(pad.GetNumber())),
                                            rel(pad.GetPosition())))
    return out


def mst(pts):
    """Prim's tree; returns airwires (a, b, key_a, key_b), zero-cost ties dropped."""
    n = len(pts)
    if n < 2:
        return []
    intree = [False] * n
    dist = [math.inf] * n
    par = [-1] * n
    dist[0] = 0.0
    out = []
    for _ in range(n):
        u = min((i for i in range(n) if not intree[i]), key=lambda i: dist[i])
        intree[u] = True
        if par[u] >= 0 and pts[u][0] != pts[par[u]][0]:
            out.append((pts[par[u]][1], pts[u][1], pts[par[u]][0], pts[u][0]))
        for v in range(n):
            if intree[v]:
                continue
            dv = 0.0 if pts[u][0] == pts[v][0] else math.dist(pts[u][1], pts[v][1])
            if dv < dist[v]:
                dist[v] = dv
                par[v] = u
    return out


def _orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def crosses(a1, a2, b1, b2):
    d1, d2 = _orient(b1, b2, a1), _orient(b1, b2, a2)
    d3, d4 = _orient(a1, a2, b1), _orient(a1, a2, b2)
    return d1 * d2 < -1e-12 and d3 * d4 < -1e-12


def measure(board, exclude):
    wires = []
    for net, pts in nodes(board).items():
        if net in exclude:
            continue
        for a, b, ka, kb in mst(pts):
            wires.append((net, a, b))
    pairs = collections.Counter()
    cls = collections.Counter()
    for i in range(len(wires)):
        ni, a1, a2 = wires[i]
        for j in range(i + 1, len(wires)):
            nj, b1, b2 = wires[j]
            if ni != nj and crosses(a1, a2, b1, b2):
                pairs[tuple(sorted((ni, nj)))] += 1
                p = (ni in POWER) + (nj in POWER)
                cls[("SS", "SP", "PP")[p]] += 1
    length = sum(math.dist(a, b) for _, a, b in wires)
    return dict(crossings=sum(pairs.values()), cls=cls, pairs=pairs,
                length=length, wires=len(wires))


def resolve(ref, keep):
    """A board path as given, or the board file extracted from a git rev."""
    if os.path.exists(ref):
        return ref
    blob = subprocess.run(["git", "show", f"{ref}:{BOARD_IN_REPO}"],
                          cwd=PROJECT, capture_output=True, text=True)
    if blob.returncode:
        sys.exit(f"crossings: {ref} is neither a file nor a git rev with a board")
    fd, path = tempfile.mkstemp(suffix=".kicad_pcb", dir=keep)
    with os.fdopen(fd, "w") as fh:
        fh.write(blob.stdout)
    return path


def line(label, m):
    c = m["cls"]
    return (f"{label}: {m['crossings']} crossings (SS {c['SS']}, SP {c['SP']}, "
            f"PP {c['PP']}); airwire {m['length']:.1f} mm over {m['wires']} wires")


def main(argv):
    exclude = set(EPD_LANE)
    vs = None
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--exclude"):
            val = a.split("=", 1)[1] if "=" in a else argv[(i := i + 1)]
            exclude = {n for n in val.split(",") if n}
        elif a == "--vs":
            vs = argv[(i := i + 1)]
        elif a.startswith("--vs="):
            vs = a.split("=", 1)[1]
        else:
            pos.append(a)
        i += 1
    path = pos[0] if pos else DEFAULT_BOARD
    with tempfile.TemporaryDirectory() as keep:
        cur_b = load(path, fill=False)
        lane = measure(cur_b, exclude)
        full = measure(cur_b, set())
        print(f"excluded from the lane metric: {', '.join(sorted(exclude)) or 'none'}")
        print(line("lane metric", lane))
        print(line("all nets   ", full))
        print("lane-metric crossings by net pair:")
        for (a, b), n in sorted(lane["pairs"].items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"  {n:2d}  {a} x {b}")
        if vs:
            base_b = load(resolve(vs, keep), fill=False)
            bl, bf = measure(base_b, exclude), measure(base_b, set())
            print(f"--- vs {vs} ---")
            print(line("  base lane", bl))
            print(f"  delta lane: {lane['crossings'] - bl['crossings']:+d} crossings, "
                  f"{lane['length'] - bl['length']:+.1f} mm")
            print(f"  delta all : {full['crossings'] - bf['crossings']:+d} crossings, "
                  f"{full['length'] - bf['length']:+.1f} mm")
            keys = set(lane["pairs"]) | set(bl["pairs"])
            for k in sorted(keys, key=lambda k: (lane["pairs"][k] - bl["pairs"][k], k)):
                d = lane["pairs"][k] - bl["pairs"][k]
                if d:
                    print(f"  {d:+d}  {k[0]} x {k[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
