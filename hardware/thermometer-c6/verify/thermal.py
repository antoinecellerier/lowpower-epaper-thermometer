#!/usr/bin/env python3
"""Steady-state 2D thermal sheet model of the board: temperature rise at a part.

The board is one conducting sheet on a square grid. Each cell conducts in-plane
with  sum over copper layers (K_CU * thickness * copper coverage) + k_FR4 *
board thickness,  loses heat to ambient through a film coefficient h on both
faces (convection + linearised radiation, THE calibration parameter) and on
exposed edges, and receives the power of any part whose pads cover it. Copper
coverage per layer is rasterised from the board file (tracks, pads, vias,
filled zones; zones are refilled on load), the board shape from Edge.Cuts
(slots are air). Copper thickness comes from the board file's stackup block,
1 oz on every layer when it has none (rev A).

Usage: python3 verify/thermal.py [BOARD] [options]
  BOARD              board file; default thermometer-c6.kicad_pcb
  --h H              film coefficient per face, W/m2K (default 10, unfitted)
  --fit RISE         solve for the h that gives RISE (K) at the probe
  --probe REF        part whose pad area is averaged (default U5)
  --source REF=W     power in watts over REF's pad bounding box; repeatable,
                     overrides DEFAULT_SOURCES per ref (REF=0 removes one)
  --no-default       start from no sources instead of DEFAULT_SOURCES
  --cut LAYER BOX    remove copper in BOX = x1,y1,x2,y2 (board mm); repeatable
  --add LAYER BOX    add copper in BOX; LAYER is F.Cu, In1.Cu, ..., or all
  --void BOX         remove board material (a slot); --fill BOX adds bare FR4
  --section BOX      report the copper width per layer crossing an
                     axis-aligned line x1,y1,x2,y2
  --grid MM          cell size (default 0.15)
  --kfr4 K           in-plane FR4 conductivity, W/mK (default 0.8)
  --no-edge          no film loss on the board edges and slot walls
  --png OUT          heat map (needs matplotlib)
  --transient S      also simulate S seconds of warm-up from ambient with the
                     sources switched on at t = 0; prints the rise of the
                     probe, of each --also part and of the board mean over
                     time, and the time each takes to reach 50% and 90% of
                     its steady-state rise
  --also REF         extra part to report in --transient; repeatable
  --mass REF=JK      lumped heat capacity in J/K added over REF's pad box
                     (a module can, a connector shell); repeatable
Edits apply in the order given, before the solve, to the in-memory raster
only; the board file is never written.

DEFAULT_SOURCES is the rev A "USB host attached, pack charging" operating
point. Every figure in it is an ESTIMATE, nothing was measured in that mode.

The transient uses the heat capacity of the laminate and its copper only,
from handbook densities; parts add none unless given with --mass, so the
times it prints are lower bounds for a populated board.

Limits: one sheet, so no through-thickness gradient (copper on any layer is
treated as tied to every other layer in the same cell; a track over a plane
really needs ~3 mm of overlap to couple); ambient air is a fixed film, not
heated by the board; no enclosure, panel or battery; steady state only.
Copper on a single layer and the same copper moved to another layer of equal
thickness are indistinguishable here.
"""

import os
import re
import sys

import numpy as np
import pcbnew
import scipy.optimize
import scipy.sparse
import scipy.sparse.linalg

from geom import DEFAULT_BOARD, load, rel

K_CU = 385.0     # W/mK, handbook value for copper foil
K_FR4 = 0.8      # W/mK in-plane, handbook estimate (through-plane is ~0.3)
RHOC_CU = 3.45e6   # J/m3K, handbook: 8960 kg/m3 x 385 J/kgK
RHOC_FR4 = 2.0e6   # J/m3K, handbook estimate: ~1850 kg/m3 x ~1100 J/kgK
T_CU_DEFAULT = 0.035  # mm, 1 oz, for a board file without a stackup block
SUPERSAMPLE = 4

# Rev A on USB with a host attached and the pack charging. All estimates:
#   I_chg 100 mA is the R3 = 10k programming value, VBUS 5.0 V and VBAT 3.7 V
#   are assumed (the pack state was not recorded), I_sys 16 mA is the awake
#   current ppk2.py read on board 2 on battery (docs/notes.md, 2026-08-11
#   deployment figures), carried over to USB where the service window holds
#   the CPU awake; D2 forward drop 0.3 V and red LED drop 1.8 V are assumed.
DEFAULT_SOURCES = {
    "U4": 0.130,   # (5.0 - 3.7) V * 100 mA
    "U1": 0.053,   # 3.3 V * 16 mA
    "U2": 0.022,   # (5.0 - 0.3 - 3.3) V * 16 mA
    "D2": 0.005,   # 0.3 V * 16 mA
    "R4": 0.009,   # (5.0 - 1.8 - 0.2) V over 1k: 3 mA
    "D1": 0.005,   # 1.8 V * 3 mA
}


def stackup(path, board):
    """{layer name: copper thickness mm} and the board thickness in mm."""
    text = open(path).read()
    found = dict(re.findall(
        r'\(layer\s+"([^"]+\.Cu)"\s*\(type\s+"copper"\)\s*\(thickness\s+([\d.]+)\)',
        text))
    names = [board.GetLayerName(l) for l in board.GetEnabledLayers().CuStack()]
    cu = {n: float(found.get(n, T_CU_DEFAULT)) for n in names}
    return cu, board.GetDesignSettings().GetBoardThickness() / 1e6, bool(found)


def contours(polyset):
    """Every closed contour (outlines and holes) of a SHAPE_POLY_SET as an
    (n, 2) array in board mm."""
    out = []
    for i in range(polyset.OutlineCount()):
        chains = [polyset.Outline(i)]
        chains += [polyset.Hole(i, h) for h in range(polyset.HoleCount(i))]
        for c in chains:
            out.append(np.array([rel(c.CPoint(k))
                                 for k in range(c.PointCount())]))
    return out


def box_coverage(box, x0, y0, d, nx, ny):
    """Fraction of each cell covered by an axis-aligned box."""
    x1, y1, x2, y2 = box
    x1, x2 = sorted((x1, x2))
    y1, y2 = sorted((y1, y2))
    xl = x0 + d * np.arange(nx)
    yl = y0 + d * np.arange(ny)
    ox = np.clip(np.minimum(x2, xl + d) - np.maximum(x1, xl), 0, d) / d
    oy = np.clip(np.minimum(y2, yl + d) - np.maximum(y1, yl), 0, d) / d
    return np.outer(oy, ox)


class Model:
    def __init__(self, path=None, grid=0.15, k_fr4=K_FR4):
        self.path = path or DEFAULT_BOARD
        self.d = grid
        self.k_fr4 = k_fr4
        b = load(self.path)
        self.t_cu, self.t_board, self.has_stackup = stackup(self.path, b)
        outline = pcbnew.SHAPE_POLY_SET()
        if not b.GetBoardPolygonOutlines(outline, False):
            raise SystemExit("thermal: Edge.Cuts does not close")
        bb = outline.BBox()
        (xa, ya), (xb, yb) = rel(bb.GetOrigin()), rel(bb.GetEnd())
        self.x0, self.y0 = xa, ya
        self.nx = int(np.ceil((xb - xa) / grid - 1e-9))
        self.ny = int(np.ceil((yb - ya) / grid - 1e-9))
        self.board = self._raster(outline)
        self.cov = {}
        for lid in b.GetEnabledLayers().CuStack():
            ps = pcbnew.SHAPE_POLY_SET()
            b.ConvertBrdLayerToPolygonalContours(lid, ps)
            ps.Simplify()
            self.cov[b.GetLayerName(lid)] = self._raster(ps)
        self.parts = {}
        for fp in b.GetFootprints():
            xs, ys = [], []
            for pad in fp.Pads():
                bx = pad.GetBoundingBox()
                for p in (bx.GetOrigin(), bx.GetEnd()):
                    x, y = rel(p)
                    xs.append(x)
                    ys.append(y)
            if xs:
                self.parts[fp.GetReference()] = (min(xs), min(ys),
                                                 max(xs), max(ys))

    def _raster(self, polyset):
        """Area coverage per cell, even-odd rule over a simplified poly set
        (disjoint outlines with holes), supersampled SUPERSAMPLE x."""
        s = SUPERSAMPLE
        d = self.d / s
        nx, ny = self.nx * s, self.ny * s
        acc = np.zeros((ny, nx + 1), dtype=np.int32)
        for pts in contours(polyset):
            a, e = pts, np.roll(pts, -1, axis=0)
            ylo = np.minimum(a[:, 1], e[:, 1])
            yhi = np.maximum(a[:, 1], e[:, 1])
            jlo = np.ceil((ylo - self.y0) / d - 0.5).astype(int)
            jhi = np.ceil((yhi - self.y0) / d - 0.5).astype(int)
            cnt = np.maximum(jhi - jlo, 0)
            if not cnt.sum():
                continue
            k = np.repeat(np.arange(len(a)), cnt)
            j = jlo[k] + np.arange(cnt.sum()) - np.repeat(
                np.cumsum(cnt) - cnt, cnt)
            yc = self.y0 + (j + 0.5) * d
            x = a[k, 0] + (yc - a[k, 1]) * (e[k, 0] - a[k, 0]) / (
                e[k, 1] - a[k, 1])
            col = np.clip(np.ceil((x - self.x0) / d - 0.5).astype(int), 0, nx)
            ok = (j >= 0) & (j < ny)
            np.add.at(acc, (j[ok], col[ok]), 1)
        inside = (np.cumsum(acc, axis=1)[:, :nx] & 1).astype(float)
        return inside.reshape(self.ny, s, self.nx, s).mean(axis=(1, 3))

    def _box(self, box):
        return box_coverage(box, self.x0, self.y0, self.d, self.nx, self.ny)

    def _layers(self, layer):
        if layer == "all":
            return list(self.cov)
        if layer not in self.cov:
            raise SystemExit(f"thermal: no copper layer {layer!r} "
                             f"(have {', '.join(self.cov)})")
        return [layer]

    def cut(self, layer, box):
        for l in self._layers(layer):
            self.cov[l] = self.cov[l] * (1 - self._box(box))

    def add(self, layer, box):
        for l in self._layers(layer):
            self.cov[l] = 1 - (1 - self.cov[l]) * (1 - self._box(box))

    def void(self, box):
        self.board = self.board * (1 - self._box(box))

    def fill(self, box):
        self.board = 1 - (1 - self.board) * (1 - self._box(box))

    def cells(self, box):
        """Boolean mask of board cells whose centre lies in the box."""
        x1, y1, x2, y2 = box
        xc = self.x0 + self.d * (np.arange(self.nx) + 0.5)
        yc = self.y0 + self.d * (np.arange(self.ny) + 0.5)
        m = np.outer((yc >= y1) & (yc <= y2), (xc >= x1) & (xc <= x2))
        return m & (self.board >= 0.5)

    def section(self, box):
        """Copper width per layer (mm) crossing an axis-aligned line, and the
        board width it spans."""
        x1, y1, x2, y2 = box
        h = self.d / 2
        if abs(x1 - x2) < 1e-9:
            m = self.cells((x1 - h, min(y1, y2), x1 + h, max(y1, y2)))
        elif abs(y1 - y2) < 1e-9:
            m = self.cells((min(x1, x2), y1 - h, max(x1, x2), y1 + h))
        else:
            raise SystemExit("thermal: --section needs an axis-aligned line")
        out = {l: float(c[m].sum() * self.d) for l, c in self.cov.items()}
        return out, float(m.sum() * self.d)

    def system(self, h, sources, edge=True):
        """The linear system A T = q over board cells: (A, q, loss, mask)."""
        mask = self.board >= 0.5
        d = self.d * 1e-3
        sheet = np.full(mask.shape, self.k_fr4 * self.t_board * 1e-3)
        for l, c in self.cov.items():
            sheet += K_CU * self.t_cu[l] * 1e-3 * c
        idx = -np.ones(mask.shape, dtype=np.int64)
        n = int(mask.sum())
        idx[mask] = np.arange(n)
        neighbours = np.zeros(mask.shape)
        rows, cols, vals = [], [], []
        diag = np.zeros(n)
        for sl_a, sl_b in (((slice(None), slice(None, -1)),
                            (slice(None), slice(1, None))),
                           ((slice(None, -1), slice(None)),
                            (slice(1, None), slice(None)))):
            both = mask[sl_a] & mask[sl_b]
            sa, sb = sheet[sl_a][both], sheet[sl_b][both]
            g = 2 * sa * sb / (sa + sb)       # square cells: W/K per link
            ia, ib = idx[sl_a][both], idx[sl_b][both]
            rows += [ia, ib]
            cols += [ib, ia]
            vals += [-g, -g]
            np.add.at(diag, ia, g)
            np.add.at(diag, ib, g)
            neighbours[sl_a] += both
            neighbours[sl_b] += both
        loss = np.full(n, 2 * h * d * d)
        if edge:
            loss += h * self.t_board * 1e-3 * d * (4 - neighbours[mask])
        q = np.zeros(mask.shape)
        for ref, w in sources.items():
            if not w:
                continue
            if ref not in self.parts:
                raise SystemExit(f"thermal: no part {ref!r} on this board")
            m = self.cells(self.parts[ref])
            if not m.any():
                raise SystemExit(f"thermal: {ref} covers no board cell")
            q[m] += w / m.sum()
        rows.append(np.arange(n))
        cols.append(np.arange(n))
        vals.append(diag + loss)
        a = scipy.sparse.csc_matrix(
            (np.concatenate(vals), (np.concatenate(rows),
                                    np.concatenate(cols))), shape=(n, n))
        return a, q[mask], loss, mask

    def solve(self, h, sources, edge=True):
        """Temperature rise over ambient (K) per cell, NaN off the board.
        Returns (T, balance) with balance = (power in, power lost)."""
        a, q, loss, mask = self.system(h, sources, edge)
        t = scipy.sparse.linalg.spsolve(a, q)
        out = np.full(mask.shape, np.nan)
        out[mask] = t
        return out, (float(q.sum()), float((loss * t).sum()))

    def transient(self, h, sources, seconds, probes, masses, edge=True):
        """Warm-up from ambient with the sources switched on at t = 0, by
        implicit Euler. Returns (times, {name: rise per time}) for each part
        in PROBES and for "board" (the board mean). MASSES adds a lumped heat
        capacity in J/K over a part's pad box."""
        a, q, _, mask = self.system(h, sources, edge)
        d = self.d * 1e-3
        cap = np.full(mask.shape, RHOC_FR4 * self.t_board * 1e-3)
        for l, c in self.cov.items():
            cap += (RHOC_CU - RHOC_FR4) * self.t_cu[l] * 1e-3 * c
        cap *= d * d
        for ref, jk in masses.items():
            m = self.cells(self.parts[ref])
            cap[m] += jk / m.sum()
        cap = cap[mask]
        steps = 600
        dt = seconds / steps
        lu = scipy.sparse.linalg.splu(
            (a + scipy.sparse.diags(cap / dt)).tocsc())
        sel = {r: self.cells(self.parts[r])[mask] for r in probes}
        t = np.zeros(len(q))
        times = dt * np.arange(steps + 1)
        curves = {r: [0.0] for r in list(sel) + ["board"]}
        for _ in range(steps):
            t = lu.solve(cap / dt * t + q)
            for r, m in sel.items():
                curves[r].append(float(t[m].mean()))
            curves["board"].append(float(t.mean()))
        return times, {r: np.array(v) for r, v in curves.items()}

    def rise(self, t, ref):
        return float(np.nanmean(t[self.cells(self.parts[ref])]))

    def fit(self, target, sources, ref, edge=True):
        f = lambda h: self.rise(self.solve(h, sources, edge)[0], ref) - target
        return scipy.optimize.brentq(f, 0.5, 500.0, xtol=1e-3)

    def png(self, t, out, sources, probe, title):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        ext = (self.x0, self.x0 + self.nx * self.d,
               self.y0 + self.ny * self.d, self.y0)
        fig, ax = plt.subplots(figsize=(9, 6.5), dpi=130)
        im = ax.imshow(t, extent=ext, cmap="inferno", interpolation="nearest")
        fig.colorbar(im, ax=ax, label="rise over ambient (K)", shrink=0.85)
        xc = self.x0 + self.d * (np.arange(self.nx) + 0.5)
        yc = self.y0 + self.d * (np.arange(self.ny) + 0.5)
        cs = ax.contour(xc, yc, np.nan_to_num(t, nan=np.nanmin(t)), 8,
                        colors="white", linewidths=0.4, alpha=0.6)
        ax.clabel(cs, fontsize=6, fmt="%.1f")
        for ref in list(k for k, w in sources.items() if w) + [probe]:
            x1, y1, x2, y2 = self.parts[ref]
            colour = "cyan" if ref == probe else "lime"
            ax.add_patch(plt.Rectangle((x1, y1), x2 - x1, y2 - y1, fill=False,
                                       edgecolor=colour, linewidth=0.9))
            label = ref if ref == probe else f"{ref} {sources[ref]*1e3:.0f}mW"
            ax.text(x1, y1 - 0.3, label, color=colour, fontsize=7)
        ax.set_title(title, fontsize=9)
        ax.set_xlabel("x (board mm)")
        ax.set_ylabel("y (board mm)")
        fig.tight_layout()
        fig.savefig(out)
        plt.close(fig)


def parse_box(s):
    v = [float(x) for x in s.split(",")]
    if len(v) != 4:
        raise SystemExit(f"thermal: box needs x1,y1,x2,y2, got {s!r}")
    return v


def main():
    args = sys.argv[1:]
    path, h, fit, probe, grid, k_fr4 = None, 10.0, None, "U5", 0.15, K_FR4
    edge, png, defaults = True, None, True
    overrides, edits, sections = {}, [], []
    transient, also, masses = None, [], {}
    i = 0

    def take(n=1):
        nonlocal i
        vals = args[i + 1:i + 1 + n]
        if len(vals) < n:
            raise SystemExit(f"thermal: {args[i]} needs {n} value(s)")
        i += n
        return vals if n > 1 else vals[0]

    while i < len(args):
        a = args[i]
        if a == "--h":
            h = float(take())
        elif a == "--fit":
            fit = float(take())
        elif a == "--probe":
            probe = take()
        elif a == "--grid":
            grid = float(take())
        elif a == "--kfr4":
            k_fr4 = float(take())
        elif a == "--png":
            png = take()
        elif a == "--transient":
            transient = float(take())
        elif a == "--also":
            also.append(take())
        elif a == "--mass":
            ref, jk = take().split("=")
            masses[ref] = float(jk)
        elif a == "--no-edge":
            edge = False
        elif a == "--no-default":
            defaults = False
        elif a == "--source":
            ref, w = take().split("=")
            overrides[ref] = float(w)
        elif a in ("--cut", "--add"):
            layer, box = take(2)
            edits.append((a[2:], layer, parse_box(box)))
        elif a in ("--void", "--fill"):
            edits.append((a[2:], None, parse_box(take())))
        elif a == "--section":
            sections.append(parse_box(take()))
        elif a.startswith("--"):
            raise SystemExit(f"thermal: unknown option {a}\n{__doc__}")
        else:
            path = a
        i += 1

    m = Model(path, grid, k_fr4)
    for kind, layer, box in edits:
        if layer is None:
            getattr(m, kind)(box)
        else:
            getattr(m, kind)(layer, box)
    sources = dict(DEFAULT_SOURCES) if defaults else {}
    sources.update(overrides)
    sources = {r: w for r, w in sources.items() if w}
    if not sources:
        raise SystemExit("thermal: no sources")

    print(f"{os.path.basename(m.path)}: {m.nx}x{m.ny} cells of {grid} mm, "
          f"board {m.t_board} mm, k_FR4 {k_fr4}, "
          + ("stackup from file" if m.has_stackup
             else "no stackup in file, 1 oz assumed"))
    area = (m.board >= 0.5).sum() * grid * grid
    for l, c in m.cov.items():
        cu = (c * (m.board >= 0.5)).sum() * grid * grid
        print(f"  {l:7s} {m.t_cu[l]*1e3:5.1f} um  copper {cu:7.1f} mm2 "
              f"({100*cu/area:4.1f}% of {area:.0f} mm2)")
    for box in sections:
        per, width = m.section(box)
        print(f"  section {box}: board {width:.2f} mm; copper "
              + ", ".join(f"{l} {w:.2f}" for l, w in per.items()) + " mm")
    if fit is not None:
        h = m.fit(fit, sources, probe, edge)
        print(f"  fitted h = {h:.2f} W/m2K for {fit} K at {probe}")
    t, (p_in, p_out) = m.solve(h, sources, edge)
    print("  sources: " + ", ".join(f"{r} {w*1e3:.0f} mW"
                                    for r, w in sources.items())
          + f"; total {p_in*1e3:.1f} mW")
    print(f"  h = {h:.2f} W/m2K per face, edge loss {'on' if edge else 'off'}; "
          f"energy balance: lost {p_out*1e3:.3f} mW of {p_in*1e3:.3f} mW in "
          f"({100*(p_out/p_in-1):+.1e} %)")
    jy, jx = np.unravel_index(np.nanargmax(t), t.shape)
    print(f"  rise: mean {np.nanmean(t):.2f} K, min {np.nanmin(t):.2f} K, "
          f"max {np.nanmax(t):.2f} K at ({m.x0+(jx+.5)*grid:.1f}, "
          f"{m.y0+(jy+.5)*grid:.1f})")
    print(f"  {probe} rise over ambient: {m.rise(t, probe):.2f} K")
    if transient:
        times, curves = m.transient(h, sources, transient, [probe] + also,
                                    masses, edge)
        final = {r: (np.nanmean(t) if r == "board" else m.rise(t, r))
                 for r in curves}
        marks = [x for x in (10, 30, 60, 120, 180, 300, 600, 900, 1800, 3600)
                 if x <= transient]
        print(f"  warm-up over {transient:.0f} s"
              + (", masses " + ", ".join(f"{r} {v} J/K" for r, v in masses.items())
                 if masses else ", laminate and copper heat capacity only"))
        print("    t (s)   " + "".join(f"{r:>9s}" for r in curves))
        for x in marks:
            k = int(np.argmin(np.abs(times - x)))
            print(f"    {x:6d}  " + "".join(f"{curves[r][k]:9.2f}" for r in curves))
        for r, c in curves.items():
            def reach(frac):
                k = np.nonzero(c >= frac * final[r])[0]
                return f"{times[k[0]]:.0f} s" if len(k) else f">{transient:.0f} s"
            print(f"    {r}: steady {final[r]:.2f} K, 50% at {reach(0.5)}, "
                  f"90% at {reach(0.9)}")
    if png:
        m.png(t, png, sources, probe,
              f"{os.path.basename(m.path)}  h={h:.1f} W/m2K  "
              f"P={p_in*1e3:.0f} mW  {probe} +{m.rise(t, probe):.2f} K")
        print(f"  wrote {png}")


if __name__ == "__main__":
    main()
