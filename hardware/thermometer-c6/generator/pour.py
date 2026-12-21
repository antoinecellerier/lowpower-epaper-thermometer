#!/usr/bin/env python3
"""A fast model of the 2-layer variant's B.Cu GND pour, for scoring copper
moves before the gate.

Usage: python3 generator/pour.py [BOARD ...]   (default: the rendered
2-layer board) prints the model next to KiCad's own fill of each board.

The variant's only ground plane is that pour, and every B.Cu lane cuts it,
so tidying is judged by what it leaves the pour. The model fills like KiCad:
the zone outline less the edge clearance, less every non-GND B.Cu item
grown by its clearance and every no-fill keep-out; then it drops what is
narrower than the zone's minimum width and every piece that touches no GND
copper (the zone removes islands). It measures:

  area     filled mm2
  islands  pieces left
  largest  mm2 of the biggest piece
  depth    the integral of min(distance to the fill's edge, DEPTH_CAP) over
           the fill, in mm3 read as mm2 of room: a gap counts by how deep
           it is, so merging two narrow gaps into one wide one always
           scores, whichever side the room ends up on.

Parts never move while tidying, so pads, holes, keep-outs and the outline
are read once from a rendered board; tracks and vias are passed in, in the
generator's coordinates.
"""
import math
import os
import re
import sys

from shapely import STRtree
from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
L2BOARD = os.path.join(PROJECT, "out", "2layer", "thermometer-c6.kicad_pcb")
DRU = os.path.join(PROJECT, "thermometer-c6.kicad_dru")
ORIGIN = 100.0
DEPTH_CAP = 1.0
DEPTH_STEPS = 4      # midpoint rule over [0, DEPTH_CAP]
VIA_DIA = 0.6
RES = 8              # buffer segments per quarter circle


def _poly(ps, i):
    """Outline i of a SHAPE_POLY_SET, holes included, as a shapely Polygon."""
    def ring(ch):
        return [(ch.CPoint(k).x / 1e6 - ORIGIN, ch.CPoint(k).y / 1e6 - ORIGIN)
                for k in range(ch.PointCount())]
    return Polygon(ring(ps.Outline(i)),
                   [ring(ps.Hole(i, h)) for h in range(ps.HoleCount(i))])


def _polys(ps):
    return [_poly(ps, i) for i in range(ps.OutlineCount())]


def _hv_nets():
    """Nets the DRU gives the larger clearance outside the fan-out area."""
    text = open(DRU).read()
    m = re.search(r"\(rule hv-clearance\s+\(condition \"([^\"]*)\"\)\s+"
                  r"\(constraint clearance \(min ([\d.]+)mm\)", text)
    return set(re.findall(r"A\.NetName == '([^']*)'", m.group(1))), \
        float(m.group(2))


class Fixed:
    """Everything the pour sees that tidying never moves."""

    def __init__(self, board_file=L2BOARD):
        import pcbnew
        b = pcbnew.LoadBoard(board_file)
        ds = b.GetDesignSettings()
        self.edge = ds.m_CopperEdgeClearance / 1e6
        self.hole_clr = ds.m_HoleClearance / 1e6
        zone = next(z for z in b.Zones() if not z.GetIsRuleArea()
                    and z.GetNetname() == "GND" and z.IsOnLayer(pcbnew.B_Cu))
        self.clr = zone.GetLocalClearance() / 1e6
        self.minw = zone.GetMinThickness() / 1e6
        outline = pcbnew.SHAPE_POLY_SET()
        b.GetBoardPolygonOutlines(outline, False)
        board = unary_union(_polys(outline)).buffer(-self.edge, RES)
        self.area = unary_union(_polys(zone.Outline())).intersection(board)
        self.hv, self.hv_clr = _hv_nets()
        self.fanout = None
        walls = []
        for z in b.Zones():
            if not z.GetIsRuleArea() or not z.IsOnLayer(pcbnew.B_Cu):
                continue
            if z.GetZoneName() == "fpc-fanout":
                self.fanout = unary_union(_polys(z.Outline()))
            if z.GetDoNotAllowZoneFills():
                walls += _polys(z.Outline())
        anchors, spokes = [], []
        gap = zone.GetThermalReliefGap() / 1e6
        sw = zone.GetThermalReliefSpokeWidth() / 1e6
        err = pcbnew.FromMM(0.005)
        for fp in b.GetFootprints():
            for p in fp.Pads():
                if not p.IsOnLayer(pcbnew.B_Cu):
                    if p.HasHole():
                        c = p.GetPosition()
                        r = max(p.GetDrillSize().x, p.GetDrillSize().y) / 2e6
                        walls.append(Point(c.x / 1e6 - ORIGIN,
                                           c.y / 1e6 - ORIGIN)
                                     .buffer(r + self.hole_clr, RES))
                    continue
                ps = pcbnew.SHAPE_POLY_SET()
                p.TransformShapeToPolygon(ps, pcbnew.B_Cu, 0, err,
                                          pcbnew.ERROR_INSIDE)
                shape = unary_union(_polys(ps))
                if p.GetNetname() == "GND":
                    # thermal relief: the pad sits in a ring of no fill,
                    # crossed by four spokes; the pad itself is not fill, so
                    # pieces spoked to one pad stay separate pieces
                    ring = shape.buffer(gap, RES)
                    walls.append(ring)
                    c = p.GetPosition()
                    cx, cy = c.x / 1e6 - ORIGIN, c.y / 1e6 - ORIGIN
                    reach = math.hypot(*(v / 1e6 for v in
                                         (p.GetBoundingBox().GetWidth(),
                                          p.GetBoundingBox().GetHeight()))) \
                        + gap
                    a0 = math.radians(p.GetThermalSpokeAngle().AsDegrees())
                    for k in range(4):
                        a = a0 + k * math.pi / 2
                        arm = LineString([(cx, cy), (cx + reach * math.cos(a),
                                                     cy + reach * math.sin(a))])
                        spokes.append(arm.buffer(sw / 2, cap_style="flat")
                                      .intersection(ring.difference(shape)))
                else:
                    walls.append(shape.buffer(self._clr(p.GetNetname(),
                                                        shape.centroid), RES))
        self.walls = unary_union(walls)
        self.pad_anchors = anchors + spokes
        self.spokes = spokes

    def _clr(self, net, at):
        if net in self.hv and not (self.fanout is not None
                                   and self.fanout.contains(at)):
            return max(self.clr, self.hv_clr)
        return self.clr


_FIXED = None


def fixed():
    global _FIXED
    if _FIXED is None:
        _FIXED = Fixed()
    return _FIXED


def _cut(fx, net, w, pts):
    """A track's keep-away from the pour. A net whose clearance depends on
    where it runs is taken a segment at a time."""
    if net not in fx.hv:
        return [LineString(pts).buffer(w / 2 + fx.clr, RES)]
    return [LineString(s).buffer(w / 2 + fx._clr(net, LineString(s).centroid),
                                 RES) for s in zip(pts, pts[1:])]


def measure(tracks, vias, fx=None, want_depth=True):
    """tracks: [(net, layer, width, [(x, y), ...])], vias: [(net, x, y)] in
    generator coordinates, the 2-layer variant's copper. Returns a dict with
    area, islands, largest and depth (see the module docstring)."""
    fx = fx or fixed()
    cuts, anchors = [fx.walls], list(fx.pad_anchors)
    for net, layer, w, pts in tracks:
        if layer != "B.Cu" or len(pts) < 2:
            continue
        line = LineString(pts)
        if net == "GND":
            anchors.append(line)
        else:
            cuts += _cut(fx, net, w, pts)
    for net, x, y in vias:
        if net == "GND":
            anchors.append(Point(x, y))
        else:
            cuts.append(Point(x, y).buffer(VIA_DIA / 2 + fx._clr(net, Point(x, y)),
                                           RES))
    free = fx.area.difference(unary_union(cuts))
    h = fx.minw / 2
    fill = free.buffer(-h, RES).buffer(h, RES)
    parts = list(fill.geoms) if isinstance(fill, MultiPolygon) else \
        [fill] if not fill.is_empty else []
    tree = STRtree(anchors)
    kept = [g for g in parts
            if any(g.intersects(anchors[k]) for k in tree.query(g))]
    # a spoke reaching a kept piece is fill too
    kept = unary_union(kept + [sp for sp in fx.spokes
                               if any(sp.intersects(g) for g in kept)])
    kept = list(kept.geoms) if isinstance(kept, MultiPolygon) else [kept]
    areas = sorted((g.area for g in kept), reverse=True)
    out = {"area": sum(areas), "islands": len(areas),
           "largest": areas[0] if areas else 0.0, "pieces": kept}
    if want_depth:
        keep = unary_union(kept)
        dt = DEPTH_CAP / DEPTH_STEPS
        out["depth"] = sum(keep.buffer(-(k + 0.5) * dt, RES).area * dt
                           for k in range(DEPTH_STEPS))
    return out


def depth_window(tracks, vias, box, fx=None):
    """The depth term of measure() inside box = (x0, y0, x1, y1), with no
    island removal: cheap enough to rank candidate moves. Two calls with the
    same box, before and after a move whose copper stays DEPTH_CAP plus a
    clearance clear of its sides, differ exactly as measure()'s depth does,
    except where the move makes or joins an island; measure() itself has the
    last word."""
    from shapely.geometry import box as rect
    fx = fx or fixed()
    win = rect(*box)
    cuts = [fx.walls.intersection(win)]
    x0, y0, x1, y1 = box
    for net, layer, w, pts in tracks:
        if layer != "B.Cu" or net == "GND" or len(pts) < 2:
            continue
        if max(p[0] for p in pts) < x0 - 1 or min(p[0] for p in pts) > x1 + 1 \
                or max(p[1] for p in pts) < y0 - 1 \
                or min(p[1] for p in pts) > y1 + 1:
            continue
        cuts += _cut(fx, net, w, pts)
    for net, x, y in vias:
        if net != "GND" and x0 - 1 < x < x1 + 1 and y0 - 1 < y < y1 + 1:
            cuts.append(Point(x, y).buffer(
                VIA_DIA / 2 + fx._clr(net, Point(x, y)), RES))
    h = fx.minw / 2
    fill = fx.area.intersection(win).difference(unary_union(cuts)) \
        .buffer(-h, RES).buffer(h, RES)
    dt = DEPTH_CAP / DEPTH_STEPS
    return sum(fill.buffer(-(k + 0.5) * dt, RES).area * dt
               for k in range(DEPTH_STEPS))


def from_board(board_file):
    """(tracks, vias) of a rendered board, in generator coordinates."""
    import pcbnew
    b = pcbnew.LoadBoard(board_file)
    tracks, vias = [], []
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            p = t.GetPosition()
            vias.append((t.GetNetname(), p.x / 1e6 - ORIGIN, p.y / 1e6 - ORIGIN))
        elif t.Type() == pcbnew.PCB_TRACE_T:
            s, e = t.GetStart(), t.GetEnd()
            tracks.append((t.GetNetname(), t.GetLayerName(), t.GetWidth() / 1e6,
                           [(s.x / 1e6 - ORIGIN, s.y / 1e6 - ORIGIN),
                            (e.x / 1e6 - ORIGIN, e.y / 1e6 - ORIGIN)]))
    return tracks, vias


def kicad_fill(board_file):
    """KiCad's own fill of the B.Cu GND zone, refilled here: the fill a
    rendered board holds is pcb.py's, made before the project's rules were
    loaded. The project file must sit beside the board.
    Returns (area, islands, largest)."""
    import pcbnew
    b = pcbnew.LoadBoard(board_file)
    zs = b.Zones()
    pcbnew.ZONE_FILLER(b).Fill(zs)
    for z in zs:
        if z.GetNetname() == "GND" and z.IsOnLayer(pcbnew.B_Cu) \
                and not z.GetIsRuleArea():
            areas = sorted((g.area for g in
                            _polys(z.GetFilledPolysList(pcbnew.B_Cu))),
                           reverse=True)
            return sum(areas), len(areas), areas[0] if areas else 0.0


def main():
    import time
    for f in sys.argv[1:] or [L2BOARD]:
        t0 = time.time()
        fx = Fixed(f)
        t1 = time.time()
        m = measure(*from_board(f), fx=fx)
        t2 = time.time()
        k = kicad_fill(f)
        print(f"{f}\n  model: area {m['area']:.1f}  islands {m['islands']}  "
              f"largest {m['largest']:.1f}  depth {m['depth']:.1f}  "
              f"({(t2 - t1) * 1000:.0f} ms, fixed items {t1 - t0:.1f} s)\n"
              f"  kicad: area {k[0]:.1f}  islands {k[1]}  largest {k[2]:.1f}")


if __name__ == "__main__":
    main()
