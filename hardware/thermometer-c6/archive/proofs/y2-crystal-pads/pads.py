#!/usr/bin/env python3
"""Y2 (YXC X201632MMB4SI, 2.0 x 1.6 mm, LCSC C383840): which pads are the
crystal and which are the can, and the land against the vendor's layout.

Run from hardware/thermometer-c6:
    python3 archive/proofs/y2-crystal-pads/pads.py 2>/dev/null

Sources, checked separately:
  1. YXC YSX211SL series datasheet, "Dimensions and Recommended Land
     Pattern": top view numbers the pads #1 bottom-left, #2 bottom-right,
     #3 top-right, #4 top-left; the crystal sits between #1 and #3, #2 and
     #4 are GND. Suggested layout: 0.90 x 0.80 pads, 0.50 apart in x and
     0.30 apart in y.
  2. KiCad's stock footprint at rotation 0.
  3. The board copper and its nets.

Writes pads-proof.png. Needs datasheets/YXC_YSX211SL.pdf (untracked) for
the image only.
"""
import math
import os
import subprocess
import sys
import tempfile

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, "verify")
from geom import load, rel  # noqa: E402

LIB = "/usr/share/kicad/footprints/Crystal.pretty"
NAME = "Crystal_SMD_2016-4Pin_2.0x1.6mm"
PDF = "datasheets/YXC_YSX211SL.pdf"

PAD_W, PAD_H, GAP_X, GAP_Y = 0.90, 0.80, 0.50, 0.30
DX, DY = (PAD_W + GAP_X) / 2, (PAD_H + GAP_Y) / 2
# Top view, x east, y south.
VENDOR = {1: (-DX, DY), 2: (DX, DY), 3: (DX, -DY), 4: (-DX, -DY)}
ROLE = {1: "crystal", 2: "GND", 3: "crystal", 4: "GND"}


def turn(x, y, deg):
    a = math.radians(deg)
    return (x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a))


def main():
    ok = True
    fp = pcbnew.FootprintLoad(LIB, NAME)
    print("1. footprint at rotation 0 vs vendor layout (mm)")
    print("   pad  footprint centre   vendor centre    size      role")
    for p in fp.Pads():
        n = int(p.GetNumber())
        x, y = p.GetPosition().x / 1e6, p.GetPosition().y / 1e6
        w, h = p.GetSize().x / 1e6, p.GetSize().y / 1e6
        vx, vy = VENDOR[n]
        good = math.hypot(x - vx, y - vy) < 0.005 and (w, h) == (PAD_W, PAD_H)
        ok &= good
        print(f"   {n}   ({x:+.3f},{y:+.3f})   ({vx:+.3f},{vy:+.3f})  "
              f"{w:.2f}x{h:.2f}  {ROLE[n]}{'' if good else '  <-- DIFFERS'}")

    b = load(fill=False)
    y2 = b.FindFootprintByReference("Y2")
    rot = y2.GetOrientationDegrees() % 360
    cx, cy = rel(y2.GetPosition())
    print(f"\n2. board: Y2 at ({cx:.3f}, {cy:.3f}) rotation {rot:g}")
    print("   pad  vendor turned       board copper      net       role")
    pads = {}
    for p in y2.Pads():
        n = int(p.GetNumber())
        pads[n] = p
        ex, ey = turn(*VENDOR[n], rot)
        x, y = rel(p.GetPosition())
        net = p.GetNetname()
        good = (math.hypot(x - cx - ex, y - cy - ey) < 0.005 and
                ((net == "GND") == (ROLE[n] == "GND")))
        ok &= good
        print(f"   {n}   ({cx + ex:7.3f},{cy + ey:7.3f})  ({x:7.3f},{y:7.3f})  "
              f"{net:<9} {ROLE[n]}{'' if good else '  <-- MISMATCH'}")
    xt = {pads[1].GetNetname(), pads[3].GetNetname()}
    ok &= xt == {"RF_XTA", "RF_XTB"}
    print(f"   crystal pads 1 and 3 carry {sorted(xt)}; the crystal has no polarity")

    print("\n3. each crystal net: U7 pin, crystal pad, load capacitor")
    for net, upin in (("RF_XTA", "4"), ("RF_XTB", "5")):
        ends = []
        for ref in ("U7", "Y2", "C37", "C38"):
            for p in b.FindFootprintByReference(ref).Pads():
                if p.GetNetname() == net:
                    ends.append(f"{ref}.{p.GetNumber()}")
        length = sum(t.GetLength() for t in b.GetTracks()
                     if t.GetNetname() == net and t.Type() != pcbnew.PCB_VIA_T) / 1e6
        vias = sum(1 for t in b.GetTracks()
                   if t.GetNetname() == net and t.Type() == pcbnew.PCB_VIA_T)
        ok &= f"U7.{upin}" in ends and len(ends) == 3
        print(f"   {net}: {', '.join(ends)}; track {length:.2f} mm, {vias} vias")

    image(b, y2, rot, (cx, cy))
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def image(b, y2, rot, c):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5.5))
    if os.path.exists(PDF):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["pdftoppm", "-r", "250", "-png", "-f", "1", "-l", "1",
                            PDF, os.path.join(d, "p")], check=True)
            im = Image.open(os.path.join(d, os.listdir(d)[0])).convert("RGB")
        w, h = im.size
        im = im.crop((int(.58 * w), int(.655 * h), int(.86 * w), int(.755 * h)))
        a1.imshow(im.rotate(rot, expand=True, fillcolor="white"))
    a1.set_axis_off()
    a1.set_title(f"YXC datasheet, top view crystal connection,\nturned {rot:g} deg "
                 "counter-clockwise like Y2", fontsize=10)

    col = {"RF_XTA": "#d1242f", "RF_XTB": "#bf8700", "GND": "#8c959f"}
    for ref in ("Y2", "C37", "C38", "U7"):
        for p in b.FindFootprintByReference(ref).Pads():
            if not p.IsOnCopperLayer() or p.GetNumber() == "25":
                continue
            net = p.GetNetname()
            if ref == "U7" and net not in ("RF_XTA", "RF_XTB"):
                continue
            bb = p.GetBoundingBox()
            a2.add_patch(Rectangle((bb.GetX() / 1e6 - 100, bb.GetY() / 1e6 - 100),
                                   bb.GetWidth() / 1e6, bb.GetHeight() / 1e6,
                                   fc=col.get(net, "#1f6feb"), ec="k", lw=.4, alpha=.85))
            x, y = rel(p.GetPosition())
            a2.text(x, y, f"{ref}.{p.GetNumber()}\n{net}", fontsize=6,
                    ha="center", va="center")
    for t in b.GetTracks():
        if t.GetNetname() in ("RF_XTA", "RF_XTB") and t.Type() != pcbnew.PCB_VIA_T:
            (x1, y1), (x2, y2_) = rel(t.GetStart()), rel(t.GetEnd())
            a2.plot([x1, x2], [y1, y2_], color=col[t.GetNetname()], lw=2,
                    alpha=.6, solid_capstyle="round")
    a2.set_xlim(c[0] - 3.5, c[0] + 5.5)
    a2.set_ylim(c[1] + 3.5, c[1] - 3.0)
    a2.set_aspect("equal")
    a2.set_xlabel("board x (mm)")
    a2.set_ylabel("board y (mm), north up")
    a2.set_title("Board copper: pad and net (red XTA, amber XTB, grey GND)",
                 fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "pads-proof.png"), dpi=140)


if __name__ == "__main__":
    sys.exit(main())
