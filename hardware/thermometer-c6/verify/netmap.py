#!/usr/bin/env python3
"""Draw chosen nets in colour over the whole board, everything else grey.

Usage: python3 verify/netmap.py OUT.png NET [NET ...] [--crop x0,y0,x1,y1] [--true] [BOARD]

Front copper is solid, back copper dashed, vias ringed, the nets' pads
labelled REF.PAD. Large parts are outlined with their reference. The chosen
nets are drawn 1.6 times their width so they stand out; --true draws them at
their real width, for judging gaps. Axes are
board mm, origin at the north-west corner. For following where a net goes
and what it wraps around; `plot_pcb.py` is the placement map and
`make pcb-img` the real render.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, Rectangle  # noqa: E402
import pcbnew  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geom import load, rel, pl  # noqa: E402

COLS = ["#d00000", "#0050d0", "#00a040", "#c07000", "#a000c0", "#00a0b0",
        "#e040a0", "#707000", "#404040", "#ff8000"]


def main():
    args = sys.argv[1:]
    crop = None
    if "--crop" in args:
        i = args.index("--crop")
        crop = [float(v) for v in args[i + 1].split(",")]
        del args[i:i + 2]
    fat = 1.0 if "--true" in args else 1.6
    args = [a for a in args if a != "--true"]
    boards = [a for a in args if a.endswith(".kicad_pcb")]
    args = [a for a in args if not a.endswith(".kicad_pcb")]
    if len(args) < 2:
        sys.exit(__doc__)
    out, nets = args[0], args[1:]
    b = load(boards[0], fill=False) if boards else load(fill=False)
    bw, bh = pl.BOARD["size"]
    x0, y0, x1, y1 = crop or (-0.5, -0.5, bw + 0.5, bh + 0.5)
    wide = 22.0
    fig, ax = plt.subplots(figsize=(wide, wide * (y1 - y0) / (x1 - x0) + 1))
    ax.add_patch(Rectangle((0, 0), bw, bh, fc="none", ec="k", lw=1))
    col = {n: COLS[i % len(COLS)] for i, n in enumerate(nets)}

    def corner(bb):
        return (rel(pcbnew.VECTOR2I(bb.GetLeft(), bb.GetTop())),
                rel(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom())))

    for fp in b.Footprints():
        a, c = corner(fp.GetBoundingBox(False))
        if (c[0] - a[0]) * (c[1] - a[1]) > 6:
            ax.add_patch(Rectangle(a, c[0] - a[0], c[1] - a[1], fc="#f4f4e8",
                                   ec="#b0b090", lw=0.6, zorder=0))
            ax.text((a[0] + c[0]) / 2, (a[1] + c[1]) / 2, fp.GetReference(),
                    fontsize=9, color="#909070", ha="center", va="center",
                    zorder=0.5, clip_on=True)
        for p in fp.Pads():
            a, c = corner(p.GetBoundingBox())
            n = p.GetNetname()
            hit = n in col
            ax.add_patch(Rectangle(a, c[0] - a[0], c[1] - a[1],
                                   fc=col.get(n, "#dddddd"), ec="none",
                                   alpha=0.9 if hit else 0.6,
                                   zorder=4 if hit else 1))
            if hit:
                ax.text((a[0] + c[0]) / 2, a[1] - 0.15,
                        f"{fp.GetReference()}.{p.GetNumber()}", fontsize=6,
                        ha="center", zorder=9, clip_on=True)
    pt_per_mm = 72 * wide / (x1 - x0)
    for t in b.GetTracks():
        n = t.GetNetname()
        hit = n in col
        if t.Type() == pcbnew.PCB_VIA_T:
            ax.add_patch(Circle(rel(t.GetPosition()), 0.3,
                                fc=col.get(n, "#b8b8b8"),
                                ec="k" if hit else "none", lw=0.6,
                                zorder=6 if hit else 2))
        elif t.Type() == pcbnew.PCB_TRACE_T:
            a, c = rel(t.GetStart()), rel(t.GetEnd())
            back = t.GetLayer() == pcbnew.B_Cu
            ax.plot([a[0], c[0]], [a[1], c[1]], color=col.get(n, "#c8c8c8"),
                    lw=t.GetWidth() / 1e6 * pt_per_mm * (fat if hit else 1),
                    solid_capstyle="round",
                    ls=(0, (2.5, 1.2)) if (hit and back) else "-",
                    zorder=5 if hit else 1.5, alpha=1 if hit else 0.8)
    ax.set_title("solid = front, dashed = back", fontsize=11, loc="left")
    ax.legend(handles=[plt.Line2D([], [], color=col[n], lw=3, label=n)
                       for n in nets], loc="upper left",
              bbox_to_anchor=(0, -0.03), ncol=6, frameon=False, fontsize=11)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y1, y0)
    ax.set_aspect("equal")
    ax.grid(lw=0.2)
    fig.savefig(out, dpi=85, bbox_inches="tight")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
