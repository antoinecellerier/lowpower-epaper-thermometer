#!/usr/bin/env python3
"""AE1, the top-side land the 868 MHz wire antenna is soldered to.

Run from hardware/thermometer-c6:
    python3 archive/proofs/ae1-wire-land/land.py 2>/dev/null

There is no vendor part: the footprint is local
(local.pretty/WireLand_1.5x3.0mm_Drill0.9mm.kicad_mod). The claims are
about where its copper sits on the board, so every number is read from the
generated board file and compared with the board outline and the rules.
Writes land-proof.png.
"""
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, "verify")
from geom import load, rel  # noqa: E402
import pcb_layout as pl  # noqa: E402  (geom puts generator/ on the path)

EDGE_RULE = 0.30       # copper to board edge, thermometer-c6.kicad_dru
WIRE_MAX = 0.80        # largest wire the anchor hole is meant for, mm


def main():
    ok = True
    b = load(fill=False)
    W, H = pl.BOARD["size"]
    ae = b.FindFootprintByReference("AE1")
    cx, cy = rel(ae.GetPosition())
    print(f"board {W} x {H} mm; AE1 at ({cx:.3f}, {cy:.3f}) rotation "
          f"{ae.GetOrientationDegrees():g}, layer {ae.GetLayerName()}")
    land = hole = None
    for p in ae.Pads():
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
            land = p
        else:
            hole = p
    bb = land.GetBoundingBox()
    x1, y1 = rel(pcbnew.VECTOR2I(bb.GetX(), bb.GetY()))
    x2, y2 = rel(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom()))
    ls = land.GetLayerSet()
    print("\n1. the land")
    print(f"   copper x {x1:.3f}..{x2:.3f}, y {y1:.3f}..{y2:.3f} "
          f"({x2 - x1:.2f} x {y2 - y1:.2f} mm), net {land.GetNetname()}")
    top = ls.Contains(pcbnew.F_Cu) and not ls.Contains(pcbnew.B_Cu)
    mask = ls.Contains(pcbnew.F_Mask)
    paste = ls.Contains(pcbnew.F_Paste)
    print(f"   top copper only: {top}; mask open: {mask}; paste: {paste}")
    ok &= top and mask and not paste
    gaps = {"north": y1, "south": H - y2, "west": x1, "east": W - x2}
    side = min(gaps, key=gaps.get)
    print(f"   nearest board edge: {side}, {gaps[side]:.3f} mm from the copper "
          f"(rule {EDGE_RULE:.2f})")
    ok &= gaps[side] >= EDGE_RULE - 1e-6 and gaps[side] < 0.6

    hx, hy = rel(hole.GetPosition())
    drill = hole.GetDrillSize().x / 1e6
    ring = hole.GetSize().x / 1e6
    print("\n2. the anchor hole")
    print(f"   centre ({hx:.3f}, {hy:.3f}), drill {drill:.2f}, pad {ring:.2f}, "
          f"plated: {hole.GetAttribute() == pcbnew.PAD_ATTRIB_PTH}, "
          f"net {hole.GetNetname()}")
    inner = {"north": hy - y1, "south": y2 - hy, "west": hx - x1, "east": x2 - hx}[side]
    print(f"   {inner:.3f} mm in from the land's edge end, "
          f"{(y2 - y1) - inner:.3f} mm from its inner end")
    print(f"   clears a {WIRE_MAX:.2f} mm wire by {(drill - WIRE_MAX) / 2:.3f} per side")
    ok &= hole.GetNetname() == land.GetNetname() and drill > WIRE_MAX

    print("\n3. what stands on the bottom side")
    bottom = [f"{f.GetReference()}" for f in b.GetFootprints() if f.GetLayerName() == "B.Cu"]
    print(f"   footprints on B.Cu: {bottom or 'none'}")
    print("   AE1's only bottom feature is the anchor hole's annulus; a wire tip "
          "cut flush there is the single thing that can stand proud")

    print("\n4. distance to other radios and parts")
    ko = None
    for z in b.Zones():
        if z.GetIsRuleArea():
            zb = z.GetBoundingBox()
            zx1, zy1 = rel(pcbnew.VECTOR2I(zb.GetX(), zb.GetY()))
            zx2, zy2 = rel(pcbnew.VECTOR2I(zb.GetRight(), zb.GetBottom()))
            if zx1 < 1 and zx2 < 12:     # the 2.4 GHz antenna keep-out, west edge
                ko = (zx1, zy1, zx2, zy2)
    if ko:
        print(f"   2.4 GHz antenna keep-out x {ko[0]:.2f}..{ko[2]:.2f}, "
              f"y {ko[1]:.2f}..{ko[3]:.2f}; AE1 copper starts "
              f"{x1 - ko[2]:.2f} mm east of it")
    near = []
    for f in b.GetFootprints():
        if f.GetReference() == "AE1":
            continue
        for p in f.Pads():
            if not p.IsOnCopperLayer() or p.GetNetname() == land.GetNetname():
                continue
            pb = p.GetBoundingBox()
            px1, py1 = rel(pcbnew.VECTOR2I(pb.GetX(), pb.GetY()))
            px2, py2 = rel(pcbnew.VECTOR2I(pb.GetRight(), pb.GetBottom()))
            dx = max(px1 - x2, x1 - px2, 0)
            dy = max(py1 - y2, y1 - py2, 0)
            near.append(((dx * dx + dy * dy) ** .5, f"{f.GetReference()}.{p.GetNumber()}",
                         p.GetNetname()))
    for d, name, net in sorted(near)[:4]:
        print(f"   nearest foreign pad {name} ({net}): {d:.2f} mm")
    ant = [(t.GetLength() / 1e6, t.GetLayerName()) for t in b.GetTracks()
           if t.GetNetname() == land.GetNetname() and t.Type() != pcbnew.PCB_VIA_T]
    print(f"   {land.GetNetname()} track: {sum(a for a, _ in ant):.2f} mm on "
          f"{sorted({l for _, l in ant})}")

    attrs = ae.GetAttributes()
    nobom = bool(attrs & pcbnew.FP_EXCLUDE_FROM_BOM)
    nopos = bool(attrs & pcbnew.FP_EXCLUDE_FROM_POS_FILES)
    print(f"\n5. assembly: excluded from BOM {nobom}, from placement {nopos}")
    ok &= nobom and nopos

    image(b, ae, (x1, y1, x2, y2), (hx, hy, drill), side, gaps[side], W)
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def image(b, ae, land, hole, side, gap, W):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Rectangle

    x1, y1, x2, y2 = land
    fig, ax = plt.subplots(figsize=(9, 6))
    ax.add_patch(Rectangle((0, 0), W, 40, fc="#eef6ee", ec="none"))
    ax.axhline(0, color="k", lw=1.5)
    ax.text(x1 - 7.8, -0.25, "board edge (north)", fontsize=8, va="bottom")
    for f in b.GetFootprints():
        for p in f.Pads():
            if not p.IsOnCopperLayer():
                continue
            pb = p.GetBoundingBox()
            px, py = rel(pcbnew.VECTOR2I(pb.GetX(), pb.GetY()))
            if not (x1 - 8 < px < x2 + 8 and py < y2 + 4):
                continue
            mine = f.GetReference() == "AE1"
            ax.add_patch(Rectangle((px, py), pb.GetWidth() / 1e6, pb.GetHeight() / 1e6,
                                   fc="#d1242f" if mine else "#8c959f", ec="k",
                                   lw=.4, alpha=.8 if mine else .5))
            if not mine:
                ax.text(px + pb.GetWidth() / 2e6, py + pb.GetHeight() / 2e6,
                        f"{f.GetReference()}.{p.GetNumber()}", fontsize=5,
                        ha="center", va="center")
    for t in b.GetTracks():
        if t.GetNetname() == "RF_ANT" and t.Type() != pcbnew.PCB_VIA_T:
            (ax1, ay1), (ax2, ay2) = rel(t.GetStart()), rel(t.GetEnd())
            ax.plot([ax1, ax2], [ay1, ay2], color="#d1242f", lw=3, alpha=.6)
    ax.add_patch(Circle(hole[:2], hole[2] / 2, fc="white", ec="k", lw=.8))
    ax.annotate(f"anchor hole, drill {hole[2]:.2f}", hole[:2], (x2 + 1.2, hole[1] + .2),
                fontsize=8, arrowprops=dict(arrowstyle="->"))
    ax.annotate("", (x1 - .5, 0), (x1 - .5, y1), arrowprops=dict(arrowstyle="<->"))
    ax.text(x1 - .65, y1 / 2, f"{gap:.2f}", fontsize=8, ha="right", va="center")
    ax.annotate("", (x1, y2 + .45), (x2, y2 + .45), arrowprops=dict(arrowstyle="<->"))
    ax.text(x1 - .1, y2 + .45, f"{x2 - x1:.2f}", fontsize=8, ha="right", va="center")
    ax.annotate("", (x2 + .5, y1), (x2 + .5, y2), arrowprops=dict(arrowstyle="<->"))
    ax.text(x2 + .6, y2 - .25, f"{y2 - y1:.2f}", fontsize=8, va="center")
    ax.annotate("", ((x1 + x2) / 2, -0.9), ((x1 + x2) / 2, y1 + .9),
                arrowprops=dict(arrowstyle="->", color="#d1242f", lw=2))
    ax.text((x1 + x2) / 2 + .3, -0.75, "wire leaves over the edge", fontsize=8,
            color="#d1242f", va="center")
    ax.set_xlim(x1 - 8, x2 + 8)
    ax.set_ylim(y2 + 4, -1.5)
    ax.set_aspect("equal")
    ax.set_xlabel("board x (mm)")
    ax.set_ylabel("board y (mm)")
    ax.set_title("AE1 land (red) on the top copper, from thermometer-c6.kicad_pcb",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "land-proof.png"), dpi=140)


if __name__ == "__main__":
    sys.exit(main())
