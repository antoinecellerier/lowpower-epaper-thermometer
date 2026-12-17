#!/usr/bin/env python3
"""U7 (SX1231H, QFN-24 5x5) land, pin numbering and pin 1 on the board.

Run from hardware/thermometer-c6:
    python3 archive/proofs/u7-sx1231h-land/land.py 2>/dev/null

Three sources, checked separately:
  1. Semtech SX1231H datasheet rev 1: Figure 2 (pin diagram, top view),
     Table 1 (pin names), Figure 43 (package), Figure 44 (land pattern).
     The numbers below are typed from those pages.
  2. KiCad's stock footprint, loaded at rotation 0 from the library.
  3. The copper of the generated board, with its nets.

Prints every comparison and writes land-proof.png: the datasheet's pin
diagram turned the way the part sits on the board, beside the board copper.
Needs datasheets/SX1231H_rev1.pdf (untracked) for the image only.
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

LIB = "/usr/share/kicad/footprints/Package_DFN_QFN.pretty"
NAME = "QFN-24-1EP_5x5mm_P0.65mm_EP3.25x3.25mm"
PDF = "datasheets/SX1231H_rev1.pdf"

# Datasheet Figure 44, recommended land pattern (mm).
LAND = dict(C=4.90, G=4.10, H=3.30, K=3.30, P=0.65, X=0.35, Y=0.80, Z=5.70)
# Datasheet Figure 43, package (mm, nominal).
PKG = dict(b=0.30, L=0.40, D=5.00, D1=3.25, e=0.65)
# Datasheet Table 1.
NAMES = {1: "VBAT1", 2: "VR_ANA", 3: "VR_DIG", 4: "XTA", 5: "XTB", 6: "RESET",
         7: "DIO0", 8: "DIO1", 9: "DIO2", 10: "DIO3", 11: "DIO4", 12: "DIO5",
         13: "VBAT2", 14: "GND", 15: "SCK", 16: "MISO", 17: "MOSI", 18: "NSS",
         19: "RXTX", 20: "GND", 21: "RFIO", 22: "GND", 23: "PA_BOOST",
         24: "VR_PA", 25: "GROUND (exposed pad)"}
# The net each pin must carry on this board; None = left unconnected.
WANT = {1: "+3V3", 2: "RF_VRANA", 3: "RF_VRDIG", 4: "RF_XTA", 5: "RF_XTB",
        6: "RF_RESET", 7: "RF_DIO", 8: None, 9: None, 10: None, 11: None,
        12: None, 13: "+3V3", 14: "GND", 15: "EPD_SCK", 16: "RF_MISO",
        17: "EPD_MOSI", 18: "RF_NSS", 19: None, 20: "GND", 21: "RF_IO",
        22: "GND", 23: None, 24: "RF_VRPA", 25: "GND"}


def figure2(pin):
    """Pad centre of `pin` in the datasheet's top view (Figure 2), x east,
    y south, part centre at 0: 1-6 down the west side, 7-12 east along the
    south side, 13-18 up the east side, 19-24 west along the north side."""
    r = LAND["C"] / 2
    side, i = divmod(pin - 1, 6)
    o = (i - 2.5) * LAND["P"]
    return [(-r, o), (o, r), (r, -o), (-o, -r)][side]


def turn(x, y, deg):
    """KiCad footprint rotation: counter-clockwise on screen, y down."""
    a = math.radians(deg)
    return (x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a))


def bbox(pad, origin=(0.0, 0.0)):
    b = pad.GetBoundingBox()
    return (b.GetX() / 1e6 - origin[0], b.GetY() / 1e6 - origin[1],
            b.GetRight() / 1e6 - origin[0], b.GetBottom() / 1e6 - origin[1])


def main():
    ok = True

    # ---- 1. stock footprint at rotation 0 against the datasheet ----------
    fp = pcbnew.FootprintLoad(LIB, NAME)
    pads = {int(p.GetNumber()): p for p in fp.Pads() if p.IsOnCopperLayer()}
    print("1. footprint at rotation 0 vs datasheet Figure 2 (pad centres, mm)")
    worst = 0.0
    for n in range(1, 25):
        x, y = pads[n].GetPosition().x / 1e6, pads[n].GetPosition().y / 1e6
        ex, ey = figure2(n)
        worst = max(worst, math.hypot(x - ex, y - ey))
    print(f"   worst centre error over pins 1-24: {worst:.3f}")
    ok &= worst < 0.005
    x1, y1, x2, y2 = bbox(pads[3])       # a plain west-side pad
    length, width = x2 - x1, y2 - y1
    span = -2 * pads[3].GetPosition().x / 1e6
    z, g = span + length, span - length
    e = bbox(pads[25])
    rows = [("row centre span C", span, LAND["C"]),
            ("pad length Y", length, LAND["Y"]),
            ("pad width X", width, LAND["X"]),
            ("outer span Z", z, LAND["Z"]),
            ("inner span G", g, LAND["G"]),
            ("exposed pad H = K", e[2] - e[0], LAND["H"]),
            ("pitch P", abs(pads[3].GetPosition().y - pads[2].GetPosition().y) / 1e6, LAND["P"])]
    print("   dimension             footprint  datasheet  delta")
    for name, a, b in rows:
        print(f"   {name:<20} {a:9.3f} {b:10.3f} {a - b:+6.3f}")
    print(f"   lead is b={PKG['b']:.2f} x L={PKG['L']:.2f}; pad overhangs it by "
          f"{(width - PKG['b']) / 2:+.3f} per side, toe "
          f"{(z - PKG['D']) / 2:+.3f}, heel {(PKG['D'] - 2 * PKG['L'] - g) / 2:+.3f}")

    # ---- 2. board copper against the datasheet, turned by U7's rotation --
    b = load(fill=False)
    u7 = b.FindFootprintByReference("U7")
    rot = u7.GetOrientationDegrees() % 360
    cx, cy = rel(u7.GetPosition())
    print(f"\n2. board: U7 at ({cx:.3f}, {cy:.3f}) rotation {rot:g}, "
          f"layer {u7.GetLayerName()}")
    bp = {}
    for p in u7.Pads():
        if p.IsOnCopperLayer():
            bp[int(p.GetNumber())] = p
    worst = 0.0
    print("   pin name       datasheet turned     board copper      net")
    for n in range(1, 26):
        ex, ey = (0.0, 0.0) if n == 25 else turn(*figure2(n), rot)
        x, y = rel(bp[n].GetPosition())
        worst = max(worst, math.hypot(x - cx - ex, y - cy - ey))
        net = bp[n].GetNetname()
        want = WANT[n]
        good = (net == want) if want else net.startswith("unconnected-")
        ok &= good
        print(f"   {n:>2} {NAMES[n][:10]:<10} ({cx + ex:7.3f},{cy + ey:7.3f})  "
              f"({x:7.3f},{y:7.3f})  {net if want else '(none)':<10}"
              f"{'' if good else '  <-- MISMATCH'}")
    print(f"   worst centre error: {worst:.3f}")
    ok &= worst < 0.005
    p1 = rel(bp[1].GetPosition())
    side = ("north" if p1[1] < cy - 2 else "south" if p1[1] > cy + 2 else
            "west" if p1[0] < cx else "east")
    print(f"   pin 1 is on the {side} row at ({p1[0]:.3f}, {p1[1]:.3f})")

    # ---- 3. which neighbours face which side -----------------------------
    print("\n3. neighbours (pad centre to pad centre, mm)")
    for a, c in (("U7.4", "Y2.3"), ("U7.5", "Y2.1"), ("U7.21", "L3.1"),
                 ("U7.24", "C36.1"), ("U7.2", "C34.1"), ("U7.3", "C35.1"),
                 ("U7.1", "C31.1"), ("U7.13", "C33.1")):
        pa = b.FindFootprintByReference(a.split(".")[0]).FindPadByNumber(a.split(".")[1])
        pc = b.FindFootprintByReference(c.split(".")[0]).FindPadByNumber(c.split(".")[1])
        (xa, ya), (xc, yc) = rel(pa.GetPosition()), rel(pc.GetPosition())
        same = pa.GetNetname() == pc.GetNetname()
        ok &= same
        print(f"   {a:<6} -> {c:<6} {math.hypot(xa - xc, ya - yc):5.2f}  "
              f"net {pa.GetNetname()}{'' if same else '  <-- NETS DIFFER'}")

    image(b, u7, bp, rot, (cx, cy))
    print("\nRESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def image(b, u7, bp, rot, c):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(13, 6.5))
    if os.path.exists(PDF):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["pdftoppm", "-r", "200", "-png", "-f", "9", "-l", "9",
                            PDF, os.path.join(d, "p")], check=True)
            im = Image.open(os.path.join(d, os.listdir(d)[0])).convert("RGB")
        w, h = im.size
        im = im.crop((int(.26 * w), int(.195 * h), int(.68 * w), int(.49 * h)))
        im = im.rotate(rot, expand=True)   # PIL turns counter-clockwise too
        a1.imshow(im)
    a1.set_axis_off()
    a1.set_title(f"Datasheet Figure 2 (top view), turned {rot:g} deg "
                 "counter-clockwise like U7", fontsize=10)

    for n, p in bp.items():
        x1, y1, x2, y2 = bbox(p, (100, 100))
        col = "#d1242f" if n == 1 else "#8c959f" if n == 25 else "#bf8700"
        a2.add_patch(Rectangle((x1, y1), x2 - x1, y2 - y1, fc=col, ec="k",
                               lw=.4, alpha=.25 if n == 25 else .9))
        if n == 25:
            continue
        x, y = rel(p.GetPosition())
        dx, dy = x - c[0], y - c[1]
        k = 1.0 / max(abs(dx), abs(dy))
        net = p.GetNetname()
        lab = f"{n} {NAMES[n]}" + ("" if net.startswith("unconnected") else f" = {net}")
        vert = abs(dy) > abs(dx)
        a2.text(x + dx * k * .75, y + dy * k * .75, lab, fontsize=7,
                rotation=90 if vert else 0,
                ha="center" if vert else ("left" if dx > 0 else "right"),
                va=("top" if dy > 0 else "bottom") if vert else "center")
    for ref in ("Y2", "L3", "C36", "C34", "C35", "C31", "C33"):
        f = b.FindFootprintByReference(ref)
        for p in f.Pads():
            if not p.IsOnCopperLayer():
                continue
            x1, y1, x2, y2 = bbox(p, (100, 100))
            a2.add_patch(Rectangle((x1, y1), x2 - x1, y2 - y1, fc="#1f6feb",
                                   ec="k", lw=.3, alpha=.5))
            a2.text((x1 + x2) / 2, (y1 + y2) / 2, f"{ref}.{p.GetNumber()}",
                    fontsize=5, ha="center", va="center")
    for g in u7.GraphicalItems():
        if g.GetLayerName() == "F.SilkS" and g.GetClass() == "PCB_SHAPE":
            bb = g.GetBoundingBox()
            a2.add_patch(Rectangle((bb.GetX() / 1e6 - 100, bb.GetY() / 1e6 - 100),
                                   bb.GetWidth() / 1e6, bb.GetHeight() / 1e6,
                                   fc="none", ec="#1a7f37", lw=.8))
    p1 = rel(bp[1].GetPosition())
    a2.annotate("pin 1", p1, (p1[0] + 2.2, p1[1] - 3.3), fontsize=10,
                color="#d1242f", arrowprops=dict(arrowstyle="->", color="#d1242f"))
    a2.set_xlim(c[0] - 6.5, c[0] + 6.5)
    a2.set_ylim(c[1] + 6.5, c[1] - 6.5)
    a2.set_aspect("equal")
    a2.set_xlabel("board x (mm)")
    a2.set_ylabel("board y (mm), north up")
    a2.set_title("Board copper: pin, datasheet name = net "
                 "(blue: the parts each side faces)", fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "land-proof.png"), dpi=140)


if __name__ == "__main__":
    sys.exit(main())
