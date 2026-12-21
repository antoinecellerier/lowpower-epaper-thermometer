#!/usr/bin/env python3
"""Independent restatement of PCB intent, checked against the saved board.

Reads thermometer-c6.kicad_pcb with pcbnew and asserts what the layout must
guarantee regardless of how pcb.py generated it:

 1. Every pad carries exactly the net circuit.py intends (via the exported
    netlist, same matching rules as verify/check_netlist.py).
 2. The antenna rule area exists and no copper item intersects it, on any
    of the four layers, and no courtyard but U1's sits in it. The h1-corner
    rule area exists and no pour reaches it on In1.Cu, In2.Cu or B.Cu.
 3. The sensor-island rule areas exist and no pour reaches the island, with
    one exception: In1.Cu's GND fill crosses the north bridge inside
    pcb_layout.BRIDGE_GND, the return path under the three F.Cu tracks, and
    nowhere else in the island region. No In1.Cu track enters the region. The
    east bridge carries no copper at all. On the two-layer variant no pour
    reaches the island on F.Cu or B.Cu, and GND crosses the north bridge as
    one B.Cu track, at least 0.3mm wide, whose copper spans the slot's width
    inside BRIDGE_GND. On both boards at most BRIDGE_SIGNALS tracks of
    other nets cross the bridge, counted over every layer: the bridge's
    copper cross-section sets the heat it leaks, whichever layer carries it.
 4. Every assembled (non-DNP, LCSC-carrying) footprint is on the top side
    (JLCPCB economy assembly is single-sided).
 5. Tracks on the battery-current nets are >= 0.5mm wide, and the +3V3 trunk
    (LDO -> module -> panel load switch) is joined by 0.5mm copper alone.
 6. The board outline is closed, matches pcb_layout.BOARD, and rounds all four
    corners with R=corner_r arcs concentric with the corner insets (H1 NW,
    H2 SE); the sensor slot is the board's only cut-out, 1.0mm wide, with a
    1.8-2.5mm bridge to the north edge and another to the east edge.
 7. Both M2 mounting holes exist with 2.2mm drills, and no courtyard enters
    either screw-head circle (the footprint's dia 4.4 Cmts.User marker).
 8. Required silkscreen strings exist (only once SILK is authored).
 9. J4 and J3 orientation/datum guards; four copper layers (the committed
    board), or two for a board passed as the two-layer variant.
11. No courtyard in the antenna strip or a mounting hole's screw-head circle.
12. J1's "+" / "-" silk marks sit at the pads the netlist makes positive
    (feeds Q6's drain) and negative (GND).
13. Via rules (verify/via_rules.py): no via in a pad but U1's GND centre pad,
    none under a metal body, a 0.35mm mask dam to every pad opening, and
    nothing foreign on or under the 32k crystal.
14. Track rules (verify/track_rules.py): a track end in a pad sits on the pad
    centre, no micron slivers, no width change at a joint outside a pad.
15. Bench pads: the board carries exactly the fifteen test points of
    TEST_POINTS and no other. Each is one bare round pad of at least 1.5mm
    on the stated side and net, out of the BOM and the placement file, and
    its silk label is on the same side. Pads on one side sit at least 2.0mm
    apart centre to centre. The mounting holes carry no net.

--report additionally prints the per-net ratsnest MST total (placement
metric) without failing.
"""

import importlib
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(PROJECT, "generator"))
sys.path.insert(0, HERE)

import circuit  # noqa: E402
import pcb_layout as pl  # noqa: E402
from check_netlist import load_netlist  # noqa: E402
import via_rules  # noqa: E402
import track_rules  # noqa: E402

BOARD_PATH = os.path.join(PROJECT, "thermometer-c6.kicad_pcb")
NETLIST = os.path.join(PROJECT, "out", "netlist.net")

POWER_NETS = {"VBAT", "VSYS", "EPD_VCC"}
# +3V3 only carries the 465mA refresh burst between the LDO, the module and
# the panel load switch; the rest of the net is pull-ups and sensor stubs.
TRUNK_3V3 = [("U2", "5"), ("U1", "3"), ("Q2", "2")]
REQUIRED_SILK = ["CHARGE INDOORS", "rev "]

# The bench pads (user decision 2026-11-12): ref -> (net, side, silk label).
# TP1/TP2 GND anchors, TP3..TP7 the panel bus less RES, TP8 UART0 TXD0,
# TP9 the radio's DIO0, TP10 3V3, TP11 the radio's RESET, TP12 the switched
# panel rail, TP13 the panel's RES, TP14 the radio's NSS, TP15 its DIO2.
TEST_POINTS = {
    "TP1": ("GND", "F", "GND"),
    "TP2": ("GND", "B", "GND"),
    "TP3": ("EPD_BUSY", "B", "BUSY"),
    "TP4": ("EPD_DC", "B", "DC"),
    "TP5": ("EPD_CS", "B", "CS"),
    "TP6": ("EPD_SCK", "B", "SCK"),
    "TP7": ("EPD_MOSI", "B", "MOSI"),
    "TP8": ("RF_MISO", "B", "MISO\nCPU TX"),
    "TP9": ("RF_DIO", "B", "DIO0"),
    "TP10": ("+3V3", "B", "3V3"),
    "TP11": ("RF_RESET", "B", "RST"),
    "TP12": ("EPD_VCC", "B", "3V3"),
    "TP13": ("EPD_RST", "B", "RST"),
    "TP14": ("RF_NSS", "B", "CS"),
    "TP15": ("RF_DIO2", "B", "DIO2"),
    "TP16": ("SDA", "B", "SDA"),
    "TP17": ("SCL", "B", "SCL"),
    "TP18": ("EPD_PWR_EN", "B", "PNL EN\nCPU RX"),
    "TP19": ("LED_STATUS", "B", "LED\nIO15"),
}
TP_MIN_DIA = 1.5    # mm
TP_MIN_PITCH = 2.0  # mm, centre to centre on one side
TP_LABEL_REACH = 3.0  # mm, label centre to pad centre

ORIGIN = tuple(pl.BOARD["origin"])

failures = []


def fail(msg):
    failures.append(msg)


def rel(pos):
    """Absolute VECTOR2I -> board-relative mm."""
    return (pos.x / 1e6 - ORIGIN[0], pos.y / 1e6 - ORIGIN[1])


def check_corner_arcs(board):
    """All four corners rounded R=BOARD['corner_r'], each arc a quarter turn
    centred on that corner's (r, r) inset, joined by the four straight edges.

    The centres are the point of the whole shape: H1/H2 sit on the NW/SE ones,
    so hole and edge stay concentric and the ring of material around each mount
    is uniform (r - hole_radius all the way round). A radius change, a moved
    mount or a corner that reverted to a square would each break that, and none
    of them shows up in a bounding-box check -- so assert the arcs themselves.
    """
    r = pl.BOARD.get("corner_r")
    if not r:
        fail("pcb_layout.BOARD has no corner_r: the rounded outline is part of "
             "the design, a square board is a regression")
        return
    w, h = pl.BOARD["size"]
    want = {(r, r), (w - r, r), (r, h - r), (w - r, h - r)}
    # The outer profile is 4 corner arcs + 4 segments; the sensor slot adds
    # its own closed contour (4 arcs + 4 segments, checked by check_slot).
    arcs, segs, other = [], [], 0
    for d in board.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts:
            continue
        shape = getattr(d, "GetShape", None)
        if shape is None:
            other += 1
        elif shape() == pcbnew.SHAPE_T_ARC:
            arcs.append(d)
        elif shape() == pcbnew.SHAPE_T_SEGMENT:
            segs.append(d)
        else:
            other += 1
    want_n = 8 if getattr(pl, "SLOT", None) else 4
    if len(arcs) != want_n or len(segs) != want_n or other:
        fail(f"Edge.Cuts is {len(arcs)} arcs + {len(segs)} segments "
             f"+ {other} other, want exactly {want_n} arcs + {want_n} segments")
        return
    arcs = [a for a in arcs if abs(a.GetRadius() / 1e6 - r) < 0.01]
    if len(arcs) != 4:
        fail(f"{len(arcs)} Edge.Cuts arcs have the corner radius R{r}, want 4")
    seen = set()
    for a in arcs:
        cx, cy = rel(a.GetCenter())
        rad = a.GetRadius() / 1e6
        ang = abs(a.GetArcAngle().AsDegrees())
        if abs(rad - r) > 0.01:
            fail(f"corner arc at ({cx:.2f},{cy:.2f}) is R{rad:.3f}, want R{r}")
        if abs(ang - 90.0) > 0.5:
            fail(f"corner arc at ({cx:.2f},{cy:.2f}) sweeps {ang:.1f} deg, want 90")
        hit = [c for c in want
               if abs(c[0] - cx) < 0.01 and abs(c[1] - cy) < 0.01]
        if hit:
            seen.add(hit[0])
        else:
            fail(f"corner arc centre ({cx:.2f},{cy:.2f}) is not a corner inset")
    for c in sorted(want - seen):
        fail(f"corner ({c[0]:.2f},{c[1]:.2f}) has no R{r} arc")
    for ref, centre in (("H1", (r, r)), ("H2", (w - r, h - r))):
        fp = board.FindFootprintByReference(ref)
        if fp is None:
            fail(f"{ref} mounting hole missing")
            continue
        x, y = rel(fp.GetPosition())
        if abs(x - centre[0]) > 0.01 or abs(y - centre[1]) > 0.01:
            fail(f"{ref} at ({x:.2f},{y:.2f}) is not concentric with its corner "
                 f"arc at ({centre[0]:.2f},{centre[1]:.2f})")


def check_slot(board):
    """The sensor-island slot is the board's only cut-out: one hole in the
    board polygon, 1.0mm wide (JLC non-plated slot minimum), ending 1.8-2.5mm
    short of the north edge and of the east edge (the two bridges), and clear
    of the corner arcs."""
    slot = getattr(pl, "SLOT", None)
    polys = pcbnew.SHAPE_POLY_SET()
    if not board.GetBoardPolygonOutlines(polys, False):
        return  # reported by check 6
    holes = sum(polys.HoleCount(i) for i in range(polys.OutlineCount()))
    if not slot:
        if holes:
            fail(f"board outline has {holes} cut-outs and pcb_layout has no SLOT")
        return
    if polys.OutlineCount() != 1 or holes != 1:
        fail(f"board polygon is {polys.OutlineCount()} outline(s) with {holes} "
             f"hole(s), want 1 outline with the sensor slot as its only hole")
        return
    hole = polys.Hole(0, 0)
    pts = [rel(hole.CPoint(i)) for i in range(hole.PointCount())]
    w, h = pl.BOARD["size"]
    north = min(y for _, y in pts)
    east = w - max(x for x, _ in pts)
    for what, gap in (("north", north), ("east", east)):
        if not 1.8 <= gap <= 2.5:
            fail(f"sensor slot leaves a {gap:.3f}mm {what} bridge, want 1.8-2.5mm")
    width = (max(x for x, y in pts if y < pl.SLOT_N_END)
             - min(x for x, y in pts if y < pl.SLOT_N_END))
    if abs(width - slot["width"]) > 0.02 or slot["width"] < 1.0:
        fail(f"sensor slot vertical leg is {width:.3f}mm wide, want "
             f"{slot['width']} (>= 1.0, JLC non-plated slot minimum)")
    r = pl.BOARD["corner_r"]
    if any(x > w - r and y < r for x, y in pts):
        fail("sensor slot reaches into the NE corner arc's square")


def pt_in_rect(p, rect, grow=0.0):
    return (rect[0] - grow <= p[0] <= rect[2] + grow
            and rect[1] - grow <= p[1] <= rect[3] + grow)


def rects_overlap(a, rect):
    return not (a[2] < rect[0] or a[0] > rect[2]
                or a[3] < rect[1] or a[1] > rect[3])


def seg_hits_rect(a, b, rect, grow=0.0):
    """Liang-Barsky: does segment a->b touch `rect` grown by `grow`?
    Square corners make this conservative, which is the safe direction."""
    x1, y1, x2, y2 = (rect[0] - grow, rect[1] - grow,
                      rect[2] + grow, rect[3] + grow)
    dx, dy = b[0] - a[0], b[1] - a[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a[0] - x1), (dx, x2 - a[0]),
                 (-dy, a[1] - y1), (dy, y2 - a[1])):
        if p == 0:
            if q < 0:
                return False
        else:
            r = q / p
            if p < 0:
                if r > t1:
                    return False
                t0 = max(t0, r)
            else:
                if r < t0:
                    return False
                t1 = min(t1, r)
    return True


# Tracks of nets other than GND allowed across the north bridge, all layers
# together: +3V3, SCL and SDA. The SDA pull-up R10 sits on the island.
BRIDGE_SIGNALS = 3


def check_bridge_signals(board):
    """Both boards: count the non-GND tracks crossing the north bridge's
    centre line (the slot leg's x, north of the slot's end), on any layer."""
    xm = pl.SLOT["leg_x"]
    got = []
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA" or t.GetNetname() == "GND":
            continue
        (ax, ay), (bx, by) = rel(t.GetStart()), rel(t.GetEnd())
        if (ax - xm) * (bx - xm) >= 0:
            continue
        y = ay + (by - ay) * (xm - ax) / (bx - ax)
        if y <= pl.SLOT_N_END:
            got.append(f"{t.GetNetname()} on "
                       f"{pcbnew.BOARD.GetStandardLayerName(t.GetLayer())}")
    if len(got) > BRIDGE_SIGNALS:
        fail(f"{len(got)} non-GND tracks cross the north bridge, want at most "
             f"{BRIDGE_SIGNALS}: {', '.join(sorted(got))}")


def check_bridge_track_2l(board):
    """Two-layer variant: GND crosses the north bridge as one B.Cu track. The
    bridge is the slot's width (x) north of the slot, y up to BRIDGE_GND's
    south side. One B.Cu GND track touching it is a straight run at least
    0.3mm wide whose copper lies inside BRIDGE_GND's y-range and spans the
    slot's width."""
    sx1 = pl.SLOT["leg_x"] - pl.SLOT["width"] / 2
    sx2 = pl.SLOT["leg_x"] + pl.SLOT["width"] / 2
    by1, by2 = pl.BRIDGE_GND[1], pl.BRIDGE_GND[3]
    bridge = (sx1, by1, sx2, by2)
    spans = 0
    for t in board.GetTracks():
        if t.GetClass() == "PCB_VIA" or t.GetLayer() != pcbnew.B_Cu:
            continue
        (ax, ay), (bx, by) = rel(t.GetStart()), rel(t.GetEnd())
        hw = t.GetWidth() / 2e6
        if not seg_hits_rect((ax, ay), (bx, by), bridge, hw):
            continue
        if t.GetNetname() != "GND":
            continue
        if (ay == by and by1 <= ay - hw and ay + hw <= by2 and 2 * hw >= 0.3
                and min(ax, bx) <= sx1 and max(ax, bx) >= sx2):
            spans += 1
    if spans != 1:
        fail(f"{spans} B.Cu GND tracks span the north bridge ({sx1}..{sx2}) "
             f"inside BRIDGE_GND's y-range {by1}..{by2} at >= 0.3mm, want one")


def build_alias():
    exported = load_netlist(NETLIST)
    alias = {}
    unmatched = dict(exported)
    for cname, pins in circuit.NETS.items():
        ps = {(r, str(p)) for r, p in pins}
        if not cname.startswith("~"):
            alias[cname] = cname
            unmatched.pop(cname, None)
        else:
            hits = [n for n, ep in unmatched.items() if ep == ps]
            if len(hits) == 1:
                alias[cname] = hits[0]
                unmatched.pop(hits[0])
    return exported, alias


def trunk_connected(board, netname, pad_keys, min_width):
    """True if pad_keys are one component of `netname` copper built only from
    tracks at least min_width wide (plus vias, which carry any width)."""
    items = [t for t in board.GetTracks() if t.GetNetname() == netname
             and (t.GetClass() == "PCB_VIA"
                  or t.GetWidth() >= min_width)]  # vias carry any width
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    # A track endpoint joins whatever same-net copper it lands on: another
    # track's body (HitTest covers the width), a via, or a pad.
    ends = []
    for i, t in enumerate(items):
        find(("i", i))
        if t.GetClass() == "PCB_VIA":
            ends.append((("i", i), t.GetPosition(), None))
        else:
            for p in (t.GetStart(), t.GetEnd()):
                ends.append((("i", i), p, t.GetLayer()))
    for node, pos, layer in ends:
        for j, t in enumerate(items):
            if t.GetClass() != "PCB_VIA" and layer is not None \
                    and t.GetLayer() != layer:
                continue
            if t.HitTest(pos, 0):
                union(node, ("i", j))
    for fp in board.Footprints():
        for pad in fp.Pads():
            key = (fp.GetReference(), str(pad.GetNumber()))
            if key not in pad_keys:
                continue
            for node, pos, _ in ends:
                if pad.HitTest(pos, 0):
                    union(node, ("p", key))
    roots = {find(("p", k)) for k in pad_keys if ("p", k) in parent}
    return len(roots) == 1 and len(pad_keys) == len(
        [k for k in pad_keys if ("p", k) in parent])


def main():
    report = "--report" in sys.argv
    # Optional positional: the board to check (default = committed board). The
    # netlist / pcb_layout intent it is compared against is always the project's.
    positional = [a for a in sys.argv[1:] if not a.startswith("-")]
    board_path = positional[0] if positional else BOARD_PATH
    board = pcbnew.LoadBoard(board_path)
    exported, alias = build_alias()

    # The board's copper layer count selects the pcb_layout variant it is
    # checked against (PCB_LAYERS). The committed board is always four layers.
    global pl
    layers = board.GetCopperLayerCount()
    if os.path.abspath(board_path) == BOARD_PATH and layers != 4:
        fail(f"committed board has {layers} copper layers, want 4")
    if layers in (2, 4) and layers != pl.LAYERS:
        os.environ["PCB_LAYERS"] = str(layers)
        pl = importlib.reload(pl)

    # 1. pad nets == intent
    want = {}
    for name, pins in exported.items():
        for rp in pins:
            want[rp] = name
    for fp in board.Footprints():
        ref = fp.GetReference()
        for pad in fp.Pads():
            num = str(pad.GetNumber())
            if not num:
                continue
            expected = want.get((ref, num), "")
            got = pad.GetNetname()
            if num == "MP" or (ref, num) not in want:
                if got and (ref, num) not in want:
                    fail(f"pad {ref}.{num} unexpectedly on net {got}")
                continue
            if got != expected:
                fail(f"pad {ref}.{num}: net '{got}' != intended '{expected}'")

    # 2-3. rule areas + nothing inside them
    areas = {z.GetZoneName(): z for z in board.Zones() if z.GetIsRuleArea()}
    island_areas = ("U5-sensor", "U5-sensor-in1-east", "U5-sensor-in1-south")
    if pl.LAYERS == 2:
        island_areas = ("U5-sensor",)
    # pour-only keep-outs: tracks, vias and pads are legal inside
    pour_only = ("h1-corner",)
    for needed in ("antenna", "east-bridge") + island_areas + pour_only:
        if needed not in areas:
            fail(f"rule area '{needed}' missing")
    rects = {k["name"]: k["rect"] for k in pl.KEEPOUTS}
    # vias are only barred from rule areas whose keepout forbids them (antenna);
    # the sensor keep-outs relax vias=False so a single GND stitch via can buy a
    # low-inductance B-plane ground for the sensor's GND pad (pcb_layout.py).
    via_forbidden = {k["name"]: k.get("vias", True) for k in pl.KEEPOUTS}
    # the island's own parts (sensor, its decoupling and the SDA pull-up)
    # sit inside by design
    sensor_pads_ok = {"U5", "C12", "C13", "R10"}
    track_forbidden = {k["name"]: k.get("tracks", True) for k in pl.KEEPOUTS}
    for name in ("antenna", "east-bridge") + island_areas + pour_only:
        if name not in areas or name not in rects:
            continue
        z, rect = areas[name], rects[name]
        for t in board.GetTracks():
            if t.GetClass() == "PCB_VIA":
                if not via_forbidden.get(name, True):
                    continue
                r = pl.DEFAULT_VIA["diameter"] / 2
                if pt_in_rect(rel(t.GetPosition()), rect, r):
                    fail(f"via on net {t.GetNetname()} intersects rule area {name}")
            elif track_forbidden.get(name, True):
                hw = t.GetWidth() / 2e6
                if seg_hits_rect(rel(t.GetStart()), rel(t.GetEnd()), rect, hw):
                    fail(f"track on net {t.GetNetname()} intersects the "
                         f"{name} keep-out")
        for fp in board.Footprints():
            if name in pour_only:
                break
            for pad in fp.Pads():
                if name in island_areas and fp.GetReference() in sensor_pads_ok:
                    continue
                bb = pad.GetBoundingBox()
                pr = (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())
                if pad.IsOnCopperLayer() and rects_overlap(
                        [c / 1e6 - o for c, o in zip(pr, ORIGIN * 2)], rect):
                    fail(f"pad {fp.GetReference()}.{pad.GetNumber()} intersects rule area {name}")
        for zz in board.Zones():
            if zz.GetIsRuleArea() or not zz.IsFilled():
                continue
            for layer in zz.GetLayerSet().Seq():
                if not z.GetLayerSet().Contains(layer):
                    continue
                inter = pcbnew.SHAPE_POLY_SET(zz.GetFilledPolysList(layer))
                area_poly = pcbnew.SHAPE_POLY_SET(z.Outline())
                inter.BooleanIntersection(area_poly)
                if inter.OutlineCount() and inter.Area() > 1e6:  # > 0.001mm^2
                    fail(f"zone fill on {pcbnew.BOARD.GetStandardLayerName(layer)} "
                         f"reaches rule area {name} "
                         f"({inter.Area()/1e12:.3f}mm^2)")

    # 3b. the island region is closed to pour on F.Cu, In2.Cu and B.Cu by the
    #     U5-sensor area, and on In1.Cu everywhere but the BRIDGE_GND box;
    #     on two layers the U5-sensor area closes F.Cu and B.Cu and a B.Cu
    #     track takes BRIDGE_GND's place
    def rect_poly(rect):
        chain = pcbnew.SHAPE_LINE_CHAIN()
        for x, y in ((rect[0], rect[1]), (rect[2], rect[1]),
                     (rect[2], rect[3]), (rect[0], rect[3])):
            chain.Append(pcbnew.VECTOR2I(pcbnew.FromMM(x + ORIGIN[0]),
                                         pcbnew.FromMM(y + ORIGIN[1])))
        chain.SetClosed(True)
        poly = pcbnew.SHAPE_POLY_SET()
        poly.AddOutline(chain)
        return poly

    island_layers = (pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)
    if pl.LAYERS == 2:
        island_layers = (pcbnew.F_Cu, pcbnew.B_Cu)
    if "U5-sensor" in areas:
        got = areas["U5-sensor"].GetLayerSet()
        for layer in island_layers:
            if not got.Contains(layer):
                fail("rule area U5-sensor does not cover "
                     f"{pcbnew.BOARD.GetStandardLayerName(layer)}")
        if rects.get("U5-sensor") != pl.ISLAND:
            fail("rule area U5-sensor is not the ISLAND rectangle")
    bx1, by1, bx2, by2 = pl.BRIDGE_GND
    ix1, iy1, ix2, iy2 = pl.ISLAND
    if not (bx1 == ix1 and by1 == iy1 and bx2 <= ix1 + 2.4 and by2 <= 2.0):
        fail(f"BRIDGE_GND {pl.BRIDGE_GND} is not a box on the north bridge "
             "(west and north sides on ISLAND's, east side <= 2.4mm east of "
             "its west side, south side <= 2.0)")
    check_bridge_signals(board)
    if pl.LAYERS == 2:
        check_bridge_track_2l(board)
    in1_island = 0.0
    for zz in board.Zones():
        if zz.GetIsRuleArea() or not zz.IsFilled():
            continue
        if not zz.GetLayerSet().Contains(pcbnew.In1_Cu):
            continue
        inside = pcbnew.SHAPE_POLY_SET(zz.GetFilledPolysList(pcbnew.In1_Cu))
        inside.BooleanIntersection(rect_poly(pl.ISLAND))
        in1_island += inside.Area()
        stray = pcbnew.SHAPE_POLY_SET(inside)
        stray.BooleanSubtract(rect_poly(pl.BRIDGE_GND))
        if stray.OutlineCount() and stray.Area() > 1e6:
            fail("In1.Cu fill reaches the sensor island outside BRIDGE_GND "
                 f"({stray.Area()/1e12:.3f}mm^2)")
        if zz.GetNetname() != "GND" and inside.Area() > 1e6:
            fail(f"In1.Cu fill on net {zz.GetNetname()} crosses the north bridge")
    if pl.LAYERS == 4 and in1_island < 1.0e12:  # the strip is about 3.6mm^2
        fail("In1.Cu GND does not cross the north bridge "
             f"({in1_island/1e12:.3f}mm^2 inside the island region)")
    for t in board.GetTracks():
        if t.GetClass() != "PCB_VIA" and t.GetLayer() == pcbnew.In1_Cu \
                and seg_hits_rect(rel(t.GetStart()), rel(t.GetEnd()),
                                  pl.ISLAND, t.GetWidth() / 2e6):
            fail(f"In1.Cu track on net {t.GetNetname()} enters the island region")

    # 4. assembled parts all on top
    dnp = {c["ref"] for c in circuit.COMPONENTS if c.get("dnp") or not c.get("lcsc")}
    for fp in board.Footprints():
        if fp.GetReference() not in dnp and fp.GetLayer() != pcbnew.F_Cu:
            fail(f"{fp.GetReference()} is assembled but not on the top side")

    # 5a. power-net track widths, except the J4 fan-out stubs where the 0.5mm
    #     pad pitch forbids 0.5mm (same exception as the .kicad_dru rules)
    wide = {alias.get(n, n) for n in POWER_NETS}
    fanouts = [areas[n].GetBoundingBox() for n in ("fpc-fanout",) if n in areas]
    for t in board.GetTracks():
        if t.GetClass() == "PCB_TRACK" and t.GetNetname() in wide:
            if any(bb.Contains(t.GetBoundingBox()) for bb in fanouts):
                continue
            if t.GetWidth() < pcbnew.FromMM(0.499):
                fail(f"track on {t.GetNetname()} is {t.GetWidth()/1e6:.2f}mm wide (<0.5)")

    # 5b. the +3V3 trunk pads must be joined by >=0.5mm copper alone
    if not trunk_connected(board, "+3V3", TRUNK_3V3, pcbnew.FromMM(0.499)):
        fail("+3V3 trunk (U2.5 - U1.3 - Q2.2) is not connected by 0.5mm copper")

    # 6. closed outline, expected size, four corner arcs concentric with the
    #    corner insets (H1/H2 sit on two of those centres).
    outlines = pcbnew.SHAPE_POLY_SET()
    if not board.GetBoardPolygonOutlines(outlines, False):
        fail("board outline is not closed")
    else:
        bb = outlines.BBox()
        w, h = bb.GetWidth() / 1e6, bb.GetHeight() / 1e6
        ew, eh = pl.BOARD["size"]
        if abs(w - ew) > 0.2 or abs(h - eh) > 0.2:
            fail(f"outline {w:.1f}x{h:.1f} != pcb_layout.BOARD {ew}x{eh}")
    check_corner_arcs(board)
    check_slot(board)

    # 7. mounting holes
    holes = 0
    for fp in board.Footprints():
        if fp.GetReference().startswith("H"):
            for pad in fp.Pads():
                d = pad.GetDrillSize().x / 1e6
                if abs(d - 2.2) > 0.01:
                    fail(f"{fp.GetReference()} drill {d:.2f}mm != 2.2mm")
                holes += 1
    if holes != 2:
        fail(f"expected 2 M2 mounting holes, found {holes}")

    # 8. silk strings (once authored)
    if pl.SILK:
        texts = [t.GetText() for t in board.Drawings()
                 if isinstance(t, pcbnew.PCB_TEXT)]
        blob = " | ".join(texts)
        for req in REQUIRED_SILK:
            if req not in blob:
                fail(f"required silk text missing: '{req}'")

    # 9. J4 FPC orientation guard. A 180-deg body flip (mouth-west vs mouth-east)
    #    passes BOTH netlist parity and DRC: the pads carry the intended nets
    #    whichever way the housing opens, and clearance is face-agnostic. Only
    #    the STEP/land-pattern geometry tells the two apart -- exactly the error
    #    that shipped to preview (2026-07-19 respin fixed it). Pin the geometry:
    #    contact tails / pad column WEST, mouth EAST flush with the board edge,
    #    pad 1 at the NORTH end (rot 90; pad numbering flipped to keep it north).
    j4 = next((fp for fp in board.Footprints()
               if fp.GetReference() == "J4"), None)
    if j4 is None:
        fail("J4 footprint missing")
    else:
        cx, cy = rel(j4.GetPosition())
        pads = {str(p.GetNumber()): rel(p.GetPosition())
                for p in j4.Pads() if str(p.GetNumber()) not in ("", "MP")}
        # (a) pin 1 north: pad 1 sits above (smaller y than) the body centre
        if "1" not in pads:
            fail("J4 pad 1 missing")
        elif not pads["1"][1] < cy:
            fail(f"J4 pad 1 (y={pads['1'][1]:.2f}) not north of centre y={cy:.2f}")
        # (b) contact tails west: the signal pad column is west of the body centre
        colx = pads["1"][0] if "1" in pads else cx
        if not colx < cx - 0.5:
            fail(f"J4 pad column (x={colx:.2f}) not west of centre x={cx:.2f}")
        # (c) the body opens EAST, and is the depth the part actually has.
        #     Datum = the SMT contact row. Measured from the STEP's FACE
        #     VERTICES (local.3dmodels/XUNPU_FPC-05FB-24PH20.step, bbox
        #     Y[-5.150,+0.250]): mouth face 4.95mm from the feet, rear/actuator
        #     wall 0.45mm behind them, body 5.40mm deep. A 180-deg flip makes
        #     mouth_off negative, so this catches the same error the old
        #     "reaches the east edge" test did -- but it ALSO pins the depth,
        #     which the old test could not: the footprint shipped a 7.05mm body
        #     until 2026-07-20, because bounding-boxing raw CARTESIAN_POINTs
        #     picked up LINE / AXIS2_PLACEMENT_3D origins owning no geometry
        #     (archive/proofs/j3-land/ section 7). The mouth is now ~1.6mm
        #     inboard of the east edge instead of flush -- fine for an FPC, the
        #     cable just inserts deeper -- so "near the edge" is no longer the
        #     invariant.
        fabx = [rel(p)[0] for g in j4.GraphicalItems()
                if g.GetLayerName() == "F.Fab" and g.GetClass().startswith("PCB_SHAPE")
                for p in (g.GetStart(), g.GetEnd())]
        if not fabx:
            fail("J4 F.Fab body outline missing")
        else:
            mouth_off, rear_off = max(fabx) - colx, colx - min(fabx)
            if abs(mouth_off - 4.95) > 0.10:
                fail(f"J4 mouth face is {mouth_off:+.3f}mm east of the contact row, "
                     f"expected +4.95 (STEP); flipped mouth-west, or the body "
                     f"depth regressed?")
            if abs(rear_off - 0.45) > 0.10:
                fail(f"J4 rear wall is {rear_off:+.3f}mm west of the contact row, "
                     f"expected +0.45 (STEP)")
            east = pl.BOARD["size"][0]
            if max(fabx) > east:
                fail(f"J4 body (max-x={max(fabx):.2f}) overhangs the east edge "
                     f"(x={east})")

    # 9b. J3 USB-C orientation AND datum guard. Same flip trap as J4 (a 180-deg
    #     flip keeps every pad on its net and stays DRC-clean), plus the datum
    #     error that flip once masked. Both are asserted against HRO's own
    #     drawing rather than against whatever the board currently says:
    #
    #       archive/proofs/j3-datum/ parsed the datasheet's vector content
    #       stream and proved "5.79" is PCB EDGE -> NPTH POST CENTRELINE (not to
    #       the pad row) and "4.18" is shell-slot centre to shell-slot centre.
    #       So off the mating (south) board edge the chain is, in mm:
    #         front shell slot  2.11   (drawing 2.1078, HRO tol +-0.05)
    #         + 4.18 -> rear shell slot        (drawing 4.1716)
    #         + 3.65 -> NPTH plastic post      (STEP-measured post axis; the
    #                                           drawing's 3.6716 is the outlier)
    #         + 4.925 -> SMT pad row centre    (archive/proofs/j3-land land:
    #                                           heel 4.200 from the front slot
    #                                           + 1.45/2)
    #       Test (e) asserts the front shell pad is ON the board, so a datum
    #       regression fails here instead of being waived at fab time.
    j3 = next((fp for fp in board.Footprints()
               if fp.GetReference() == "J3"), None)
    if j3 is None:
        fail("J3 footprint missing")
    else:
        edge = pl.BOARD["size"][1]          # mating edge: south, y = H
        rot = j3.GetOrientationDegrees() % 360
        pads = {str(p.GetNumber()): rel(p.GetPosition())
                for p in j3.Pads() if str(p.GetNumber()) not in ("", "SH")}
        # distances INBOARD from the south edge
        shell = sorted({round(edge - rel(p.GetPosition())[1], 3)
                        for p in j3.Pads() if str(p.GetNumber()) == "SH"})
        npth = sorted({round(edge - rel(p.GetPosition())[1], 3)
                       for p in j3.Pads() if str(p.GetNumber()) == ""})
        # (a) rotation 0 (mouth-south)
        if abs(((rot + 180) % 360) - 180) > 1:
            fail(f"J3 rotation is {rot:.0f}, expected 0 (mouth-south)")
        # (b) the datasheet chain off the south board edge
        if len(shell) != 2:
            fail(f"J3: expected 2 distinct shell-slot rows, got {shell}")
        elif len(npth) != 1:
            fail(f"J3: expected 1 NPTH post row, got {npth}")
        else:
            front, rear = shell
            for got, want, what in ((front, 2.110, "front shell slot from the south edge"),
                                    (rear - front, 4.180, "front->rear shell slot span"),
                                    (npth[0] - front, 3.650, "front slot->NPTH post")):
                if abs(got - want) > 0.05:
                    fail(f"J3 {what} is {got:.3f}, expected {want:.3f} "
                         f"(HRO drawing, tol +-0.05)")
            # (c) the SMT land sits where archive/proofs/j3-land put it
            row = pads.get("A1")
            if row is None:
                fail("J3 pad A1 missing")
            else:
                d_row = edge - row[1]
                if abs((d_row - front) - 4.925) > 0.05:
                    fail(f"J3 pad row is {d_row - front:.3f} from the front shell "
                         f"slot, expected 4.925 (land: heel 4.200 + 1.45/2)")
                # (d) mouth-south: the tail row is INBOARD of both shell rows
                if not d_row > rear:
                    fail(f"J3 pad row ({d_row:.3f} from the south edge) is not "
                         f"inboard of the rear shell slot ({rear:.3f}); flipped?")
        # (e) every shell pad is ON the board
        for p in j3.Pads():
            if str(p.GetNumber()) != "SH":
                continue
            bot = p.GetBoundingBox().GetBottom() / 1e6 - ORIGIN[1]
            if bot > edge:
                fail(f"J3 shell pad at x={rel(p.GetPosition())[0]:.2f} overhangs "
                     f"the south board edge by {bot - edge:.3f}mm; J3 is placed "
                     f"too far south (datum regression)")
        # (f) the mouth itself overhangs the south edge (edge-launch)
        fabmy = [rel(p)[1] for g in j3.GraphicalItems()
                 if g.GetLayerName() == "F.Fab" and g.GetClass().startswith("PCB_SHAPE")
                 for p in (g.GetStart(), g.GetEnd())]
        if fabmy and max(fabmy) < edge:
            fail(f"J3 mouth (F.Fab max-y={max(fabmy):.3f}) does not reach the "
                 f"south edge (y={edge}); is the connector flipped mouth-north?")

    # 10. four copper layers (F signal, In1 GND plane, In2 GND, B signal+GND),
    #     or two (F signal, B signal+GND) for the two-layer variant
    if board.GetCopperLayerCount() != pl.LAYERS:
        fail(f"board has {board.GetCopperLayerCount()} copper layers, "
             f"want {pl.LAYERS}")

    # 11. courtyards: none but U1's in the antenna strip, none in a mounting
    #     hole's screw-head circle (the footprint's dia 4.4 Cmts.User marker)
    ant = rects.get("antenna")
    heads = []
    for fp in board.Footprints():
        if fp.GetReference().startswith("H"):
            heads.append((fp.GetReference(), rel(fp.GetPosition()), 2.2))
    for fp in board.Footprints():
        ref = fp.GetReference()
        crt = fp.GetCourtyard(pcbnew.F_CrtYd)
        if not crt.OutlineCount():
            continue
        if ant and ref != "U1":
            bb = crt.BBox()
            cr = (bb.GetLeft() / 1e6 - ORIGIN[0], bb.GetTop() / 1e6 - ORIGIN[1],
                  bb.GetRight() / 1e6 - ORIGIN[0], bb.GetBottom() / 1e6 - ORIGIN[1])
            if cr[0] < ant[2] and cr[2] > ant[0] and cr[1] < ant[3] and cr[3] > ant[1]:
                fail(f"{ref} courtyard enters the antenna strip")
        for href, (hx, hy), hr in heads:
            if href == ref:
                continue
            c = pcbnew.VECTOR2I(int(round((hx + ORIGIN[0]) * 1e6)),
                                int(round((hy + ORIGIN[1]) * 1e6)))
            if crt.Collide(c, int(round(hr * 1e6))):
                fail(f"{ref} courtyard enters {href}'s screw-head circle")

    # 12. battery polarity silk. J1's positive pad is the one whose net feeds
    #     the reverse-battery P-FET's drain (Q6.3), with Q6's source on VBAT
    #     and its gate on GND; the negative pad is J1's GND pad. The "+" and
    #     "-" F.SilkS marks must each sit nearer their own pad than the other.
    j1 = board.FindFootprintByReference("J1")
    marks = {t.GetText(): rel(t.GetPosition()) for t in board.Drawings()
             if isinstance(t, pcbnew.PCB_TEXT) and t.GetLayer() == pcbnew.F_SilkS
             and t.GetText() in ("+", "-")}
    if j1 is None or set(marks) != {"+", "-"}:
        fail("J1 polarity silk: need J1 and exactly one '+' and one '-' F.SilkS mark")
    else:
        net_of = {rp: n for n, pins in exported.items() for rp in pins}
        q6 = {p: net_of.get(("Q6", p)) for p in ("1", "2", "3")}
        jp = {str(p.GetNumber()): p for p in j1.Pads() if str(p.GetNumber()) in ("1", "2")}
        pos = [n for n, p in jp.items() if p.GetNetname() == q6["3"]]
        neg = [n for n, p in jp.items() if p.GetNetname() == "GND"]
        if q6["1"] != "GND" or q6["2"] != "VBAT" or len(pos) != 1 or len(neg) != 1:
            fail(f"J1 polarity: cannot derive +/- (Q6 G/S/D nets {q6['1']}/"
                 f"{q6['2']}/{q6['3']}, J1 pads {[(n, p.GetNetname()) for n, p in jp.items()]})")
        else:
            for sign, own, other in (("+", pos[0], neg[0]), ("-", neg[0], pos[0])):
                mx, my = marks[sign]

                def dist(n):
                    px, py = rel(jp[n].GetPosition())
                    return ((px - mx) ** 2 + (py - my) ** 2) ** 0.5
                if not dist(own) < dist(other):
                    fail(f"J1 '{sign}' silk at ({mx:.2f},{my:.2f}) is nearer "
                         f"J1.{other} than J1.{own}")

    # 13. via placement rules
    for line in via_rules.check(board):
        fail(f"via rule {line}")

    # 14. track hygiene rules
    for line in track_rules.check(board):
        fail(f"track rule {line}")

    # 15. bench pads
    tps = {fp.GetReference(): fp for fp in board.Footprints()
           if fp.GetReference().startswith("TP")}
    if set(tps) != set(TEST_POINTS):
        fail(f"test points on the board {sorted(tps)} != {sorted(TEST_POINTS)}")
    texts = [t for t in board.Drawings() if isinstance(t, pcbnew.PCB_TEXT)]
    centres = {}
    for ref, (net, side, label) in TEST_POINTS.items():
        fp = tps.get(ref)
        if fp is None:
            continue
        cu, silk = ((pcbnew.F_Cu, pcbnew.F_SilkS) if side == "F"
                    else (pcbnew.B_Cu, pcbnew.B_SilkS))
        pads = list(fp.Pads())
        if len(pads) != 1:
            fail(f"{ref} has {len(pads)} pads, want one")
            continue
        pad = pads[0]
        if pad.GetNetname() != net:
            fail(f"{ref} is on net '{pad.GetNetname()}', want '{net}'")
        if fp.GetLayer() != cu or not pad.IsOnLayer(cu) \
                or pad.GetLayerSet().CuStack().size() != 1:
            fail(f"{ref} is not a single-layer pad on the {side} side")
        bb = pad.GetBoundingBox()
        dia = min(bb.GetWidth(), bb.GetHeight()) / 1e6
        if pad.GetShape(cu) != pcbnew.PAD_SHAPE_CIRCLE or dia < TP_MIN_DIA - 1e-6:
            fail(f"{ref} pad is not a round pad of >= {TP_MIN_DIA}mm ({dia:.2f})")
        if pad.GetDrillSize().x:
            fail(f"{ref} pad is drilled")
        mask = pcbnew.F_Mask if side == "F" else pcbnew.B_Mask
        paste = pcbnew.F_Paste if side == "F" else pcbnew.B_Paste
        if not pad.IsOnLayer(mask) or pad.IsOnLayer(paste):
            fail(f"{ref} pad must be open in the mask and carry no paste")
        if not fp.IsExcludedFromBOM() or not fp.IsExcludedFromPosFiles():
            fail(f"{ref} must be excluded from the BOM and the position file")
        c = rel(pad.GetPosition())
        centres[ref] = (side, c)
        near = [t for t in texts if t.GetText() == label and t.GetLayer() == silk
                and ((rel(t.GetPosition())[0] - c[0]) ** 2
                     + (rel(t.GetPosition())[1] - c[1]) ** 2) ** 0.5
                <= TP_LABEL_REACH]
        if len(near) != 1:
            fail(f"{ref}: {len(near)} '{label}' silk labels on its side within "
                 f"{TP_LABEL_REACH}mm, want one")
    refs = sorted(centres)
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            (sa, ca), (sb, cb) = centres[a], centres[b]
            d = ((ca[0] - cb[0]) ** 2 + (ca[1] - cb[1]) ** 2) ** 0.5
            if sa == sb and d < TP_MIN_PITCH - 1e-6:
                fail(f"{a} and {b} are {d:.2f}mm apart, want >= {TP_MIN_PITCH}")
    for fp in board.Footprints():
        if fp.GetReference().startswith("H"):
            for pad in fp.Pads():
                if pad.GetNetname():
                    fail(f"{fp.GetReference()} is on net {pad.GetNetname()}; "
                         f"the mounting holes stay unconnected")

    if report:
        pts = {}
        for fp in board.Footprints():
            for pad in fp.Pads():
                if pad.GetNetCode() > 0:
                    pts.setdefault(pad.GetNetname(), []).append(pad.GetPosition())
        total = 0.0
        for net, plist in pts.items():
            # Prim MST
            n = len(plist)
            if n < 2:
                continue
            intree = [False] * n
            dist = [float("inf")] * n
            dist[0] = 0
            for _ in range(n):
                u = min((i for i in range(n) if not intree[i]), key=lambda i: dist[i])
                intree[u] = True
                total += dist[u] ** 0.5 / 1e6 if dist[u] != float("inf") and dist[u] else 0
                for v in range(n):
                    if not intree[v]:
                        d = float((plist[v] - plist[u]).EuclideanNorm()) ** 2
                        if d < dist[v]:
                            dist[v] = d
        print(f"check_pcb report: ratsnest MST ~{total:.0f}mm, "
              f"{len(list(board.Footprints()))} footprints")

    if failures:
        print(f"check_pcb: {len(failures)} FAILURES")
        for f_ in failures:
            print(" ", f_)
        sys.exit(1)
    print("check_pcb: OK")


if __name__ == "__main__":
    main()
