#!/usr/bin/env python3
"""Render a readable placement/routing map of the generated board.

Draws board outline, courtyards, pads (F.Cu red / B.Cu blue), tracks, vias,
keep-out rule areas, reference labels, and an airwire for each connection
still open (GND vias and through-hole GND pads count as tied by the planes).
Output: out/pcb-map.png (and a zoomed crop when
--crop x1 y1 x2 y2 in board-mm is given).

Usage: python3 verify/plot_pcb.py [--crop x1 y1 x2 y2] [-o out.png]
"""

import collections
import math
import os
import sys

import pcbnew
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJECT, "generator"))

import pcb_layout as pl  # noqa: E402

SCALE = 50  # px/mm
OX, OY = pl.BOARD["origin"]
W = pl.BBOX[2] - pl.BBOX[0]
H = pl.BBOX[3] - pl.BBOX[1]
OY += pl.BBOX[1]  # the outline starts north of the body origin
MARGIN = 3.0


def to_px(x_mm, y_mm):
    return ((x_mm - OX + MARGIN) * SCALE, (y_mm - OY + MARGIN) * SCALE)


def nm_to_px(pos):
    return to_px(pos.x / 1e6, pos.y / 1e6)


def bbox_px(bb):
    x1, y1 = to_px(bb.GetLeft() / 1e6, bb.GetTop() / 1e6)
    x2, y2 = to_px(bb.GetRight() / 1e6, bb.GetBottom() / 1e6)
    return [x1, y1, x2, y2]


def mst_edges(points):
    """Prim's MST over a point list; returns index pairs."""
    n = len(points)
    if n < 2:
        return []
    in_tree = [False] * n
    dist = [float("inf")] * n
    parent = [-1] * n
    dist[0] = 0
    edges = []
    for _ in range(n):
        u = min((i for i in range(n) if not in_tree[i]), key=lambda i: dist[i])
        in_tree[u] = True
        if parent[u] >= 0:
            edges.append((parent[u], u))
        ux, uy = points[u]
        for v in range(n):
            if not in_tree[v]:
                d = (points[v][0] - ux) ** 2 + (points[v][1] - uy) ** 2
                if d < dist[v]:
                    dist[v] = d
                    parent[v] = u
    return edges


def seg_dist(p, a, b):
    """Distance from point P to segment AB (any consistent unit)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0 if n == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def open_links(board):
    """Airwires still open: [(p, q)] in nm, one MST per net over its copper
    clusters. A cluster is pads, tracks and vias that touch; every GND via and
    through-hole GND pad joins one cluster, the planes."""
    nets = collections.defaultdict(list)   # net -> [(kind, layers, geom, pts)]
    for fp in board.Footprints():
        for pad in fp.Pads():
            if pad.GetNetCode() <= 0:
                continue
            bb = pad.GetBoundingBox()
            c = (pad.GetPosition().x, pad.GetPosition().y)
            through = pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH
            lay = None if through else (
                pcbnew.F_Cu if pad.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu)
            nets[pad.GetNetname()].append(
                ("via" if through else "pad", lay,
                 (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom()), [c]))
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            c = (t.GetPosition().x, t.GetPosition().y)
            r = t.GetWidth(pcbnew.F_Cu) / 2
            nets[t.GetNetname()].append(
                ("via", None, (c[0] - r, c[1] - r, c[0] + r, c[1] + r), [c]))
        else:
            a = (t.GetStart().x, t.GetStart().y)
            e = (t.GetEnd().x, t.GetEnd().y)
            nets[t.GetNetname()].append(("seg", t.GetLayer(), t.GetWidth() / 2, [a, e]))

    def touch(u, v):
        if u[1] is not None and v[1] is not None and u[1] != v[1]:
            return False
        if u[0] == "seg" and v[0] == "seg":
            return any(seg_dist(p, *v[3]) <= v[2] for p in u[3]) or \
                any(seg_dist(p, *u[3]) <= u[2] for p in v[3])
        if u[0] != "seg" and v[0] != "seg":
            return not (u[2][2] < v[2][0] or v[2][2] < u[2][0]
                        or u[2][3] < v[2][1] or v[2][3] < u[2][1])
        s, o = (u, v) if u[0] == "seg" else (v, u)
        x0, y0, x1, y1 = o[2]
        (ax, ay), (bx, by) = s[3]
        n = max(1, int(math.dist(s[3][0], s[3][1]) / 20000))
        return any(x0 <= ax + (bx - ax) * k / n <= x1 and
                   y0 <= ay + (by - ay) * k / n <= y1 for k in range(n + 1))

    links = []
    for net, items in nets.items():
        root = list(range(len(items)))

        def find(i):
            while root[i] != i:
                root[i] = root[root[i]]
                i = root[i]
            return i
        plane = None
        for i, u in enumerate(items):
            if net == "GND" and u[0] == "via":
                if plane is None:
                    plane = i
                root[find(i)] = find(plane)
            for j in range(i):
                if find(i) != find(j) and touch(u, items[j]):
                    root[find(i)] = find(j)
        groups = collections.defaultdict(list)
        for i, u in enumerate(items):
            groups[find(i)].extend(u[3])
        groups = list(groups.values())
        done, todo = [groups[0]], groups[1:]
        while todo:
            _, p, q, g = min(((math.dist(p, q), p, q, g) for g in todo for q in g
                              for d_ in done for p in d_), key=lambda r: r[0])
            links.append((p, q))
            todo = [t for t in todo if t is not g]
            done.append(g)
    return links


def main():
    args = sys.argv[1:]
    out = os.path.join(PROJECT, "out", "pcb-map.png")
    crop = None
    if "-o" in args:
        i = args.index("-o")
        out = args[i + 1]
        del args[i:i + 2]
    if "--crop" in args:
        i = args.index("--crop")
        crop = [float(v) for v in args[i + 1:i + 5]]

    board = pcbnew.LoadBoard(os.path.join(PROJECT, "thermometer-c6.kicad_pcb"))
    img = Image.new("RGB", (int((W + 2 * MARGIN) * SCALE), int((H + 2 * MARGIN) * SCALE)),
                    "white")
    d = ImageDraw.Draw(img, "RGBA")
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
        font_s = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 11)
    except OSError:
        font = font_s = ImageFont.load_default()

    # board outline as drawn on Edge.Cuts (corner arcs, sensor slot), so the
    # map shows the real profile a part near an edge has to clear
    for g in board.GetDrawings():
        if g.GetLayer() != pcbnew.Edge_Cuts:
            continue
        if g.GetShape() == pcbnew.SHAPE_T_ARC:
            pts = [nm_to_px(p) for p in g.GetPolyPoints()] if hasattr(g, "GetPolyPoints") else []
            if not pts:
                a0 = g.GetArcAngleStart().AsDegrees()
                sw = g.GetArcAngle().AsDegrees()
                c, rr = g.GetCenter(), g.GetRadius()
                import math
                pts = [nm_to_px(pcbnew.VECTOR2I(
                    int(c.x + rr * math.cos(math.radians(a0 + sw * k / 24))),
                    int(c.y + rr * math.sin(math.radians(a0 + sw * k / 24)))))
                    for k in range(25)]
            d.line(pts, fill="black", width=3)
        else:
            d.line([*nm_to_px(g.GetStart()), *nm_to_px(g.GetEnd())],
                   fill="black", width=3)

    # keep-out rule areas
    for z in board.Zones():
        if z.GetIsRuleArea():
            d.rectangle(bbox_px(z.GetBoundingBox()), fill=(255, 200, 120, 70),
                        outline=(200, 120, 0), width=2)

    # copper zone outlines (authored extents, not fills)
    for z in board.Zones():
        if not z.GetIsRuleArea():
            d.rectangle(bbox_px(z.GetBoundingBox()), outline=(0, 0, 255, 40), width=1)

    # courtyards + refs + pads
    for fp in board.Footprints():
        crt = fp.GetCourtyard(pcbnew.F_CrtYd)
        if crt.OutlineCount():
            d.rectangle(bbox_px(crt.BBox()), outline=(150, 150, 150), width=1)
        for pad in fp.Pads():
            layers = pad.GetLayerSet()
            on_f = layers.Contains(pcbnew.F_Cu)
            color = (200, 30, 30, 180) if on_f else (30, 30, 200, 180)
            d.rectangle(bbox_px(pad.GetBoundingBox()), fill=color)
        pos = nm_to_px(fp.GetPosition())
        ref = fp.GetReference()
        d.text((pos[0] + 2, pos[1] - 16), ref, fill="black",
               font=font if ref in ("U1", "J3", "J4", "J1") else font_s)

    # tracks + vias
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA":
            p = nm_to_px(t.GetPosition())
            r = t.GetWidth(pcbnew.F_Cu) / 2e6 * SCALE
            d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r],
                      outline=(0, 120, 0), width=2)
        else:
            a, b_ = nm_to_px(t.GetStart()), nm_to_px(t.GetEnd())
            col = (200, 30, 30, 200) if t.GetLayer() == pcbnew.F_Cu else (30, 30, 200, 200)
            d.line([a, b_], fill=col, width=max(2, int(t.GetWidth() / 1e6 * SCALE)))

    links = open_links(board)
    total_mm = sum(math.dist(p, q) for p, q in links) / 1e6
    for p, q in links:
        d.line([to_px(p[0] / 1e6, p[1] / 1e6), to_px(q[0] / 1e6, q[1] / 1e6)],
               fill=(0, 140, 220, 160), width=2)
    label = f"{len(links)} open links, ~{total_mm:.0f}mm"
    d.text((10, 5), label, fill="black", font=font)

    if crop:
        x1, y1 = to_px(OX + crop[0], OY - pl.BBOX[1] + crop[1])
        x2, y2 = to_px(OX + crop[2], OY - pl.BBOX[1] + crop[3])
        img = img.crop((int(x1), int(y1), int(x2), int(y2)))
        img = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)

    os.makedirs(os.path.dirname(out), exist_ok=True)
    img.save(out)
    print(f"plot: {out} ({label})")


if __name__ == "__main__":
    main()
