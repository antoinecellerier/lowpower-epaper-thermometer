#!/usr/bin/env python3
"""Resistance map of the GND copper: how well each GND pad is tied to the
battery terminal, and what each via, F.Cu link and pour neck is worth.

Usage: python3 verify/gnd_map.py [BOARD] [--png OUT.png] [--all] [--json]
  default board: thermometer-c6.kicad_pcb; the 2-layer variant is
  out/2layer/thermometer-c6.kicad_pcb. The .kicad_pro must sit beside it.

Prints
  pads     resistance from each GND pad to J1's GND pad, worst first
  weak     the vias and links that add most to those resistances, in mohm
           summed over the pads: the ones worth shortening, widening or
           doubling. "felt by" counts the pads given 0.5 mohm or more
  vias     GND vias by what the worst-hit pad loses when the via is removed
  links    the same for each F.Cu GND track run of LINK_MIN or more
  necks    places where the pour narrows, by what cutting there costs
--all prints every row. --json prints only
[x1, y1, x2, y2, mohm] for each piece of F.Cu GND track, for straighten.py. --png draws the B.Cu pour with the current density
for the same current drawn at every GND pad, and the pads by resistance.

Model: B.Cu and the inner planes are KiCad's own refill on a 0.1 mm grid;
F.Cu has no pour, so its tracks are resistors between their junctions; a pad
is one node. Copper weights are the ordered ones, the via barrel plating is
an assumption (PLATING). These are DC figures. At signal frequencies the
return current follows the track above it, so read them as a ranking of weak
ties, not as an impedance.
"""
import json
import math
import os
import sys

# more threads make the solver slower, and much slower when two runs share
# the machine
os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")

import numpy as np  # noqa: E402
import pcbnew
import scipy.sparse as sp
from PIL import Image, ImageDraw
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(PROJECT, "generator"))
import pcb_layout as pl  # noqa: E402
import pour  # noqa: E402
from geom import DEFAULT_BOARD, rel, seg_width  # noqa: E402

REF = ("J1", "2")
RHO = 1.72e-8                    # ohm m, copper at 20 C
OUTER, INNER = 35e-6, 17.5e-6    # m, 1 oz and 0.5 oz
PLATING = 20e-6                  # m, assumed barrel wall
BOARD_T = 1.6e-3                 # m
H = 0.1                          # mm, grid pitch
SUB = 5                          # samples per pitch when drawing copper
TIE = 1e5                        # S, joins a pad or barrel to its copper
SOLE = 0.999                     # share of a tie's conductance: nothing else
NECKS = (0.25, 0.3, 0.4, 0.5, 0.7, 1.0)   # mm
LINK_MIN = 0.5                   # mm of track outside pads
NECK_MIN = 3.0                   # mm2 of pour on each side of a neck


class Net:
    """The resistor network, solved once with the reference pad at 0 V."""

    def __init__(self, board):
        self.b = board
        self.n = 0
        self.edges = []           # (a, b, siemens)
        self.W, self.Hh = pl.BOARD["size"]
        self.nx, self.ny = (int(round(v / H)) + 1 for v in (self.W, self.Hh))
        self.pads, self.vias, self.planes = {}, [], {}
        self._pads()
        self._tracks()
        self._planes()
        self._barrels()
        self._solve()

    def new(self):
        self.n += 1
        return self.n - 1

    def tie(self, a, b, g=TIE):
        self.edges.append((a, b, g))
        return len(self.edges) - 1

    def _pads(self):
        self.shape = {}
        for fp in self.b.GetFootprints():
            for p in fp.Pads():
                if p.GetNetname() != "GND":
                    continue
                ps = pcbnew.SHAPE_POLY_SET()
                layer = pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
                p.TransformShapeToPolygon(ps, layer, 0, 5000,
                                          pcbnew.ERROR_INSIDE)
                k = self.new()
                self.pads[k] = (fp.GetReference(), p.GetNumber(),
                                rel(p.GetPosition()))
                self.shape[k] = (unary_union(pour._polys(ps)),
                                 p.IsOnLayer(pcbnew.F_Cu),
                                 p.IsOnLayer(pcbnew.B_Cu), p.HasHole())
        ks = list(self.pads)
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                sa, sb = self.shape[a], self.shape[b]
                if sa[1] and sb[1] and sa[0].intersects(sb[0]):
                    self.tie(a, b)

    def _tracks(self):
        """F.Cu GND tracks as resistors between the points where they meet a
        track, a via or a pad."""
        segs, self.back = [], []
        for t in self.b.GetTracks():
            if t.GetNetname() != "GND":
                continue
            if t.Type() == pcbnew.PCB_VIA_T:
                self.vias.append({"at": rel(t.GetPosition()),
                                  "dia": seg_width(t),
                                  "drill": t.GetDrillValue() / 1e6})
            elif t.GetLayer() == pcbnew.F_Cu:
                segs.append((rel(t.GetStart()), rel(t.GetEnd()), seg_width(t)))
            else:
                self.back.append(LineString([rel(t.GetStart()),
                                             rel(t.GetEnd())])
                                 .buffer(seg_width(t) / 2))
        self.point = {}

        def node(p):
            for q, k in self.point.items():
                if math.dist(p, q) < 0.02:
                    return k
            self.point[p] = self.new()
            return self.point[p]
        ends = [p for s in segs for p in s[:2]] + [v["at"] for v in self.vias]
        rs = RHO / OUTER
        self.fedge, touch = {}, []
        for a, b, w in segs:
            line, length = LineString([a, b]), math.dist(a, b)
            if length < 1e-6:
                continue
            on = {0.0: a, length: b}
            cuts = [p for p in ends if line.distance(Point(p)) < w / 2]
            for pad, s in self.shape.items():
                gap = s[0].distance(line)
                if s[1] and gap < w / 2:
                    at = line.intersection(s[0]).centroid if not gap else \
                        line.interpolate(line.project(s[0].centroid))
                    cuts.append(at.coords[0])
                    touch.append((at.coords[0], pad))
            for p in cuts:
                at = line.project(Point(p))
                if all(abs(at - o) > 0.02 for o in on):
                    on[at] = line.interpolate(at).coords[0]
            row = sorted(on)
            for u, v in zip(row, row[1:]):
                p, q = on[u], on[v]
                e = self.tie(node(p), node(q), w / (rs * (v - u)))
                self.fedge[e] = (p, q, w)
        for v in self.vias:
            v["F"] = node(v["at"])
        for p, pad in touch:
            self.tie(node(p), pad)
        for p, k in self.point.items():
            for pad, s in self.shape.items():
                if s[1] and s[0].distance(Point(p)) < 0.01:
                    self.tie(k, pad)

    def _planes(self):
        layers = [(pcbnew.B_Cu, OUTER)]
        if self.b.GetCopperLayerCount() > 2:
            layers = [(pcbnew.In1_Cu, INNER), (pcbnew.In2_Cu, INNER)] + layers
        rings = [Point(v["at"]).buffer(v["dia"] / 2) for v in self.vias]
        for layer, t in layers:
            copper = []
            for z in self.b.Zones():
                if not z.GetIsRuleArea() and z.GetNetname() == "GND" \
                        and z.IsOnLayer(layer):
                    copper += pour._polys(z.GetFilledPolysList(layer))
            fill = unary_union(copper)
            extra = [s[0] for s in self.shape.values()
                     if s[2] and (layer == pcbnew.B_Cu or s[3])]
            if layer == pcbnew.B_Cu:
                self.fill = fill
                extra += self.back + rings
            self._grid(layer, unary_union([fill] + extra), t)

    def _grid(self, layer, copper, t):
        k, nx, ny = SUB, self.nx, self.ny
        size = ((nx + 1) * k, (ny + 1) * k)       # the grid plus half a pitch
        im = Image.new("L", size)
        dr = ImageDraw.Draw(im)
        parts = getattr(copper, "geoms", [copper])

        def px(ring):
            return [((x / H + 1) * k - 0.5, (y / H + 1) * k - 0.5)
                    for x, y in ring.coords]
        for g in parts:
            hole = Image.new("L", size)
            hd = ImageDraw.Draw(hole)
            hd.polygon(px(g.exterior), fill=1)
            for r in g.interiors:
                hd.polygon(px(r), fill=0)
            im.paste(1, mask=hole.point(lambda v: v * 255))
        del dr
        a = np.asarray(im, dtype=np.float32)
        s = np.pad(a.cumsum(0).cumsum(1), ((1, 0), (1, 0)))

        def cover(x0, y0):
            """Copper share of the pitch-square cells starting at x0, y0
            (in samples)."""
            x1, y1 = x0 + k, y0 + k
            return (s[np.ix_(y1, x1)] - s[np.ix_(y0, x1)]
                    - s[np.ix_(y1, x0)] + s[np.ix_(y0, x0)]) / (k * k)
        half = k // 2
        xs, ys = np.arange(nx) * k + k, np.arange(ny) * k + k
        right = cover(xs[:-1], ys - half)
        down = cover(xs - half, ys[:-1])
        g = 1 / (RHO / t)
        base = self.n
        self.n += nx * ny
        idx = np.arange(nx * ny).reshape(ny, nx) + base
        parts = []
        for cov, p, q in ((right, idx[:, :-1], idx[:, 1:]),
                          (down, idx[:-1], idx[1:])):
            m = cov > 0.05
            parts.append((p[m], q[m], cov[m] * g))
        self.planes[layer] = (idx, [np.concatenate(c) for c in zip(*parts)])

    def _cells(self, layer, shape):
        """Grid nodes of a layer inside shape."""
        idx = self.planes[layer][0]
        x1, y1, x2, y2 = shape.bounds
        return [idx[j, i]
                for i in range(max(0, int(x1 / H)), min(self.nx, int(x2 / H) + 2))
                for j in range(max(0, int(y1 / H)), min(self.ny, int(y2 / H) + 2))
                if shape.contains(Point(i * H, j * H))]

    def _barrels(self):
        order = list(self.planes)
        for v in self.vias:
            spot = Point(v["at"]).buffer(v["drill"] / 2 + 0.03)
            chain = [v["F"]]
            for layer in order:
                k = self.new()
                for c in self._cells(layer, spot):
                    self.tie(k, c)
                chain.append(k)
            area = math.pi * v["drill"] * 1e-3 * PLATING
            g = area * (len(chain) - 1) / (RHO * BOARD_T)
            v["edges"] = [self.tie(a, b, g) for a, b in zip(chain, chain[1:])]
        for k, (s, _f, back, hole) in self.shape.items():
            for layer in order if hole else [pcbnew.B_Cu] if back else []:
                for c in self._cells(layer, s):
                    self.tie(k, c)

    def _solve(self):
        a, b, g = (np.array(c) for c in zip(*self.edges))
        for _idx, (p, q, w) in self.planes.values():
            a, b, g = (np.concatenate(c) for c in ((a, p), (b, q), (g, w)))
        n = self.n
        adj = sp.coo_matrix((g, (a, b)), shape=(n, n))
        self.ref = next(k for k, p in self.pads.items() if p[:2] == REF)
        lab = connected_components(adj, directed=False)[1]
        self.live = lab == lab[self.ref]
        self.live[self.ref] = False
        self.row = np.full(n, -1)
        self.row[self.live] = np.arange(self.live.sum())
        lap = (sp.diags(np.bincount(a, g, n) + np.bincount(b, g, n))
               - adj - adj.T).tocsr()
        self.lu = splu(lap[self.live][:, self.live].tocsc(),
                       permc_spec="MMD_AT_PLUS_A", options={"SymmetricMode": True},
                       diag_pivot_thresh=0.0)
        self.keys = [k for k in self.pads if self.live[k]]
        self.zp = self._z(self.keys)
        self.r = {k: self.zp[self.row[k], i] for i, k in enumerate(self.keys)}

    def _z(self, nodes):
        rhs = np.zeros((int(self.live.sum()), len(nodes)))
        for i, k in enumerate(nodes):
            if self.live[k]:
                rhs[self.row[k], i] = 1
        return self.lu.solve(rhs)

    def without(self, groups):
        """For each group of edges [(a, b, g)]: (share, {pad: added ohms}).
        share is how much of the group's own path the current has no other
        way around; at 1 its removal strands what it feeds."""
        nodes = sorted({n for es in groups for e in es for n in e[:2]})
        col = {k: i for i, k in enumerate(nodes)}
        z = np.zeros((len(self.keys), len(nodes)))      # pad x node
        zz = np.zeros((len(nodes), len(nodes)))
        rp = [self.row[k] for k in self.keys]
        ok = np.array([self.live[k] for k in nodes])
        rn = self.row[np.array(nodes)]
        for s in range(0, len(nodes), 200):
            x = self._z(nodes[s:s + 200])
            z[:, s:s + 200] = x[rp]
            zz[ok, s:s + 200] = x[rn[ok]]
        out = []
        for es in groups:
            i, j = [col[e[0]] for e in es], [col[e[1]] for e in es]
            g = np.array([e[2] for e in es])
            d = z[:, i] - z[:, j]
            m = (zz[np.ix_(i, i)] - zz[np.ix_(i, j)]
                 - zz[np.ix_(j, i)] + zz[np.ix_(j, j)])
            q = np.sqrt(g)
            vals, vec = np.linalg.eigh(m * q[:, None] * q[None, :])
            # past SOLE only what pads do not feel may be singular
            y = (d * q) @ vec
            lost = np.zeros(len(d))
            for c, lam in enumerate(vals):
                hit = y[:, c] ** 2
                lost += np.where(hit < 1e-12, 0, np.inf if lam > SOLE
                                 else hit / (1 - lam))
            out.append((float(max(vals)), dict(zip(self.keys, lost))))
        return out

    # --- the things whose removal is priced --------------------------------

    def links(self):
        """F.Cu runs between junctions, pads and vias: [(points, edge)]."""
        at = {}
        for e in self.fedge:
            for n in self.edges[e][:2]:
                at.setdefault(n, []).append(e)
        stop = {v["F"] for v in self.vias} | \
            {a for a, b, _g in self.edges if b in self.pads} | \
            {n for n, es in at.items() if len(es) != 2}
        xy = {k: p for p, k in self.point.items()}
        seen, out = set(), []
        for n in stop & set(at):
            for e in at[n]:
                if e in seen:
                    continue
                run, cur = [n], e
                while True:
                    seen.add(cur)
                    a, b = self.edges[cur][:2]
                    run.append(b if a == run[-1] else a)
                    if run[-1] in stop:
                        break
                    cur = next(x for x in at[run[-1]] if x != cur)
                out.append(([xy[k] for k in run], e))
        pads = unary_union([s[0] for s in self.shape.values() if s[1]])
        return [(pts, e) for pts, e in out
                if LineString(pts).difference(pads).length >= LINK_MIN]

    def share(self, edges):
        """What edges add to each pad's resistance, in ohms, pad order."""
        out = np.zeros(len(self.keys))
        for a, b, g in edges:
            za, zb = (self.zp[self.row[n]] if self.live[n] else 0
                      for n in (a, b))
            out += g * (za - zb) ** 2
        return out

    def necks(self):
        """[(width, (x, y), edges)]: cuts across the pour at the places that
        vanish when it is eroded by half of width, narrowest first."""
        idx, (p, q, g) = self.planes[pcbnew.B_Cu]
        order = np.argsort(p)
        out, seen = [], []
        for w in NECKS:
            for piece in getattr(self.fill, "geoms", [self.fill]):
                core = piece.buffer(-w / 2)
                core = [c for c in getattr(core, "geoms", [core])
                        if c.area > NECK_MIN]
                if len(core) < 2:
                    continue
                grown = [c.buffer(w / 2 + 0.005) for c in core]
                rest = piece.difference(unary_union(grown))
                for c in getattr(rest, "geoms", [rest]):
                    if c.is_empty or sum(c.distance(x) < 0.01
                                         for x in grown) < 2:
                        continue
                    at = c.representative_point()
                    if any(at.distance(s) < 1.0 for s in seen):
                        continue
                    cells = self._cells(pcbnew.B_Cu, c.buffer(0.08))
                    pick = np.zeros(len(p), bool)
                    for n in cells:
                        lo, hi = np.searchsorted(p, [n, n + 1], sorter=order)
                        pick[order[lo:hi]] = True
                    es = [(int(a), int(b), float(x)) for a, b, x
                          in zip(p[pick], q[pick], g[pick])]
                    if es and len(es) < 400:
                        seen.append(at)
                        out.append((w, (at.x, at.y), es))
        return out


def near(net, xy):
    k = min(net.pads, key=lambda k: net.shape[k][0].distance(Point(xy)))
    return f"{net.pads[k][0]}.{net.pads[k][1]}"


def cost(net, lost):
    """(worst added milliohms, pads stranded, the pads hit hardest)."""
    out = [k for k, v in lost.items() if v == np.inf]
    fin = {k: v for k, v in lost.items() if v != np.inf}
    worst = max(fin, key=fin.get) if fin else None
    name = [f"{net.pads[k][0]}.{net.pads[k][1]}" for k in out or [worst]]
    return (np.inf if out else fin[worst] * 1e3), len(out), name


def draw(net, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    idx, (p, q, g) = net.planes[pcbnew.B_Cu]
    v = np.zeros(net.n)
    v[net.live] = net.zp.sum(1) / len(net.keys)
    cur = np.abs(v[p] - v[q]) * g / H
    dens = np.zeros(net.n)
    np.maximum.at(dens, p, cur)
    np.maximum.at(dens, q, cur)
    img = np.ma.masked_less_equal(dens[idx], 0)
    fig, ax = plt.subplots(figsize=(15, 7.6))
    m = ax.imshow(img, extent=(-H / 2, net.W + H / 2, net.Hh + H / 2, -H / 2),
                  cmap="viridis", norm=matplotlib.colors.LogNorm(
                      vmax=np.percentile(img.compressed(), 99.8),
                      vmin=np.percentile(img.compressed(), 20)))
    fig.colorbar(m, ax=ax, shrink=.6, pad=.01,
                 label="B.Cu current density, share of the total per mm")
    ks = net.keys
    s = ax.scatter([net.pads[k][2][0] for k in ks],
                   [net.pads[k][2][1] for k in ks],
                   c=[net.r[k] * 1e3 for k in ks], cmap="Reds", s=45,
                   edgecolors="black", linewidths=.7)
    fig.colorbar(s, ax=ax, shrink=.6, pad=.02,
                 label="GND pad to battery terminal, mΩ")
    x, y = net.pads[net.ref][2]
    ax.plot(x, y, "*", ms=18, mfc="white", mec="black")
    ax.set_title(f"GND return, B.Cu seen from the front ({os.path.basename(path)})")
    ax.set_xlim(0, net.W)
    ax.set_ylim(net.Hh, 0)
    fig.tight_layout()
    fig.savefig(path, dpi=110)


def main():
    args = sys.argv[1:]
    full = "--all" in args
    png = args[args.index("--png") + 1] if "--png" in args else None
    files = [a for a in args if a.endswith(".kicad_pcb")]
    b = pcbnew.LoadBoard(files[0] if files else DEFAULT_BOARD)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    net = Net(b)
    if "--json" in args:
        print(json.dumps([[*p, *q, net.share([net.edges[i]]).sum() * 1e3]
                          for i, (p, q, _w) in net.fedge.items()]))
        return
    top = None if full else 12

    print(f"{b.GetCopperLayerCount()} layers, {len(net.pads)} GND pads, "
          f"{len(net.vias)} GND vias")
    for k, p in net.pads.items():
        if k not in net.r and k != net.ref:
            print(f"  NOT CONNECTED in this model: {p[0]}.{p[1]} {p[2]}")
    rs = sorted(net.r.values())
    print(f"pads: to {REF[0]}.{REF[1]}, median {rs[len(rs) // 2] * 1e3:.1f} "
          f"mohm, worst {rs[-1] * 1e3:.1f}, sum {sum(rs) * 1e3:.0f}")
    for k in sorted(net.r, key=net.r.get, reverse=True)[:top]:
        r, n, (x, y) = net.pads[k]
        print(f"  {net.r[k] * 1e3:6.1f}  {r}.{n} ({x:.2f}, {y:.2f})")

    links, necks = net.links(), net.necks()
    e = net.edges
    rows = [(net.share([e[i] for i in v["edges"]]),
             f"via  ({v['at'][0]:.2f}, {v['at'][1]:.2f}) by "
             f"{near(net, v['at'])}") for v in net.vias]
    ends = {(a, b) for a, b, _g in e}
    of = {}
    for i in net.fedge:
        of.setdefault(e[i][:2], i)
    for pts, _i in links:
        ks = [net.point[p] for p in pts]
        es = [e[of[k if k in ends else k[::-1]]] for k in zip(ks, ks[1:])]
        n = sum(math.dist(a, c) for a, c in zip(pts, pts[1:]))
        rows.append((net.share(es), f"link ({pts[0][0]:.2f}, {pts[0][1]:.2f}).."
                     f"({pts[-1][0]:.2f}, {pts[-1][1]:.2f}) {n:.1f} mm by "
                     f"{near(net, pts[0])}, {near(net, pts[-1])}"))
    whole = sum(net.r.values())
    back = sum(sh.sum() for sh, _t in rows)
    print(f"weak: vias and links hold {back / whole:.0%} of the sum, the pour "
          f"and short stubs the rest")
    rows.sort(key=lambda x: -x[0].sum())
    for sh, text in rows[:top]:
        print(f"  {sh.sum() * 1e3:6.1f}  {text}; felt by "
              f"{int((sh > 5e-4).sum())} pads")
    res = net.without([[e[i] for i in v["edges"]] for v in net.vias]
                      + [[e[i]] for _p, i in links] + [es for *_x, es in necks])
    nv, nl = len(net.vias), len(links)
    rows = [(cost(net, lost), f"({v['at'][0]:.2f}, {v['at'][1]:.2f}) by "
             f"{near(net, v['at'])}")
            for v, (_s, lost) in zip(net.vias, res)]
    report("vias", rows, top)
    rows = []
    for (pts, _e), (_s, lost) in zip(links, res[nv:nv + nl]):
        n = sum(math.dist(a, c) for a, c in zip(pts, pts[1:]))
        rows.append((cost(net, lost), f"({pts[0][0]:.2f}, {pts[0][1]:.2f}).."
                     f"({pts[-1][0]:.2f}, {pts[-1][1]:.2f}) {n:.1f} mm by "
                     f"{near(net, pts[0])}, {near(net, pts[-1])}"))
    report("links", rows, top)
    rows = [(cost(net, lost), f"({x:.2f}, {y:.2f}) under {w} mm wide")
            for (w, (x, y), _es), (_s, lost) in zip(necks, res[nv + nl:])]
    report("necks", rows, None, weak=False)
    if png:
        draw(net, png)


def report(name, rows, top, weak=True):
    rows.sort(key=lambda r: r[0][0])
    sole = [r for r in rows if r[0][1]]
    rest = [r for r in rows if not r[0][1]]
    print(f"{name}: {len(rows)}, {len(sole)} the only tie of a pad, "
          f"{sum(r[0][0] < 0.1 for r in rest)} worth under 0.1 mohm to any pad")
    if weak:
        for (mohm, _n, who), text in rest[:top]:
            print(f"  +{mohm:6.2f}  {text}; most for {who[0]}")
    else:
        for (mohm, _n, who), text in reversed(rest):
            print(f"  +{mohm:6.2f}  {text}; most for {who[0]}")
    if not weak or top is None:
        for (_m, n, who), text in sole:
            print(f"    sole  {text}; strands {n}: {' '.join(who[:6])}")


if __name__ == "__main__":
    main()
