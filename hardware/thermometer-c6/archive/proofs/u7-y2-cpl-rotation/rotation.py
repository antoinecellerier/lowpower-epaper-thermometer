#!/usr/bin/env python3
"""CPL rotation delta from pad geometry: the turn that lays JLC's own
footprint for a part (EasyEDA, by LCSC number) onto the KiCad footprint at
zero rotation, pad number by pad number.

Run from hardware/thermometer-c6/:
    python3 archive/proofs/u7-y2-cpl-rotation/rotation.py
Reads easyeda-pads.json beside it (parse.py made it), the generated board
and generator/fab_cpl.py. Writes rotation-proof.png beside it.
"""
import json
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, "generator")
import circuit  # noqa: E402
import fab_cpl  # noqa: E402

# Parts whose delta a JLC order preview settled on 2026-07-18 (fab_cpl.py
# `verified:`) and whose pad numbers the datasheet fixes. They test the method.
CALIBRATION = ("J1", "Q6", "Q5", "Q3", "U1", "U2", "U3", "U4", "U5", "D2", "D4")
CLAIMS = ("U7", "Y2")
FIT = 0.35     # mm, worst pad-centre mismatch a matching turn may leave
MARGIN = 1.0   # mm, by which every other turn must be worse


def rot(p, deg):
    """KiCad sense: positive is counter-clockwise on screen, y down."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (p[0] * c + p[1] * s, -p[0] * s + p[1] * c)


def centred(pads):
    xs = [p[1] for p in pads]
    ys = [p[2] for p in pads]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return [(n, x - cx, y - cy) for n, x, y in pads]


def kicad_pads(fp):
    out, rects = [], []
    for pad in fp.Pads():
        if not pad.IsOnCopperLayer() or not str(pad.GetNumber()):
            continue
        q = pad.GetFPRelativePosition()
        out.append((str(pad.GetNumber()), q.x / 1e6, q.y / 1e6))
        rects.append((pad.GetSize(pcbnew.F_Cu).x / 1e6, pad.GetSize(pcbnew.F_Cu).y / 1e6))
    return out, rects


def errors(k, e):
    common = {n for n, _, _ in k} & {n for n, _, _ in e}
    errs = {}
    for d in (0, 90, 180, 270):
        errs[d] = max(min(math.dist((x, y), rot((ex, ey), d))
                          for en, ex, ey in e if en == n)
                      for n, x, y in k if n in common)
    return errs, len(common)


def main():
    easy = json.load(open(os.path.join(HERE, "easyeda-pads.json")))
    board = pcbnew.LoadBoard("thermometer-c6.kicad_pcb")
    lcsc = {c["ref"]: c.get("lcsc") for c in circuit.COMPONENTS}
    ok = True
    panels = []
    print(f"{'ref':5}{'LCSC':10}{'KiCad footprint':30}{'0':>6}{'90':>6}{'180':>6}"
          f"{'270':>6}  fits  fab_cpl")
    for ref in CALIBRATION + CLAIMS:
        fp = board.FindFootprintByReference(ref)
        name = str(fp.GetFPID().GetLibItemName())
        k, rects = kicad_pads(fp)
        shift = centred(k)
        e = centred(easy[lcsc[ref]]["pads"])
        errs, n = errors(shift, e)
        best = min(errs, key=errs.get)
        others = min(v for d, v in errs.items() if d != best)
        fits = [best] if errs[best] <= FIT and others - errs[best] >= MARGIN else []
        table = fab_cpl.delta_for(ref, name)[0]
        good = fits == [table]
        ok &= good
        print(f"{ref:5}{lcsc[ref]:10}{name[:28]:30}"
              + "".join(f"{errs[d]:6.2f}" for d in (0, 90, 180, 270))
              + f"  {'/'.join(map(str, fits)) or '-':5} {table:4}  "
              + ("ok" if good else "MISMATCH") + f"  ({n} pads)")
        panels.append((ref, shift, rects, e, table, errs))
    draw(panels)
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def draw(panels):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    want = [("U7", None), ("U7", 270), ("Y2", None), ("U2", None)]
    by = {p[0]: p for p in panels}
    fig, axes = plt.subplots(1, 4, figsize=(18, 5.2))
    for ax, (ref, force) in zip(axes, want):
        _, k, rects, e, table, errs = by[ref]
        d = table if force is None else force
        for (n, x, y), (w, h) in zip(k, rects):
            ax.add_patch(Rectangle((x - w / 2, y - h / 2), w, h, fc="#c9c9c9", ec="#666", lw=0.5))
            if n == "1":
                ax.annotate("KiCad pad 1", (x, y), (x - 0.2, y - 0.9), fontsize=8,
                            arrowprops=dict(arrowstyle="-", lw=0.6))
        for n, x, y in e:
            px, py = rot((x, y), d)
            ax.plot(px, py, "o", ms=4, color="#d62728" if n == "1" else "#1f77b4")
            if n == "1":
                ax.annotate("JLC pad 1", (px, py), (px + 0.3, py + 0.9), fontsize=8,
                            color="#d62728", arrowprops=dict(arrowstyle="-", lw=0.6, color="#d62728"))
        r = max(max(abs(x), abs(y)) for _, x, y in k) + 1.3
        ax.set_xlim(-r, r)
        ax.set_ylim(r, -r)
        ax.set_aspect("equal")
        tag = "fab_cpl value" if force is None else "community-table value"
        ax.set_title(f"{ref}: JLC footprint turned {d}° ({tag})\n"
                     f"worst pad mismatch {errs[d]:.2f} mm", fontsize=10)
        ax.set_xlabel("mm, footprint frame at zero rotation")
    fig.suptitle("Grey: KiCad pads. Dots: pad centres of JLC's footprint for the same LCSC part.",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "rotation-proof.png"), dpi=110)


if __name__ == "__main__":
    sys.exit(main())
