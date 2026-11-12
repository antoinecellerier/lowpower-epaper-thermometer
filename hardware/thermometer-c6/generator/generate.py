#!/usr/bin/env python3
"""Generate thermometer-c6.kicad_sch (+ .kicad_pro, BOM CSV) from circuit.py
placed per layout.py.

Connectivity is computed, never drawn free-hand: circuit.py holds the net
map; layout.py holds per-component placement (zone, x, y, rotation) and
authored wire routes between pins. The generator:
  - resolves every route node ("REF.PIN" or an (x,y) waypoint) to exact
    coordinates, auto-inserting one L-bend for unaligned nodes,
  - refuses any route whose pin nodes span more than one net,
  - falls back to a wire stub + global label (or power symbol) for pins no
    route covers — cross-zone signals stay label-style like any datasheet,
  - places junction dots wherever >=3 same-net branches meet,
  - aborts on any cross-net geometric coincidence (point-on-point or
    point-on-segment): a silent KiCad net merge cannot survive generation,
and verify/ then re-checks the exported netlist against circuit.py.

Empirically derived instance transform (see git history for the probe):
symbol-space (px, py) -> sheet offset  rot0: (px, -py)   rot90: (-py, -px)
                                       rot180: (-px, py) rot270: (py, px)
"""

import csv
import os
import sys
import uuid

import sexp
import kicad_sym
from sexp import Quoted as Q

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(HERE)
PROJECT_NAME = "thermometer-c6"
LOCAL_LIB = os.path.join(HERE, "symbols", "local.kicad_sym")

NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")
ROOT_UUID = str(uuid.uuid5(NAMESPACE, "thermometer-c6-root"))

GRID = 1.27
STUB = 3.81
FRAME_MARGIN = 2.0  # zone frame clearance around its content
ZONE_GAP = 3.81     # clearance between zone frames
PAPER_MM = {"A4": (297, 210), "A3": (420, 297), "A2": (594, 420)}
# Drawable corner inset (page border plus the column/row reference band)
# and the title block size, from KiCad's default page layout
SHEET_CORNER = (12.7, 12.7)
TITLE_BLOCK = (110.0, 34.0)


def uid(key):
    return str(uuid.uuid5(NAMESPACE, "thermometer-c6/" + key))


def check_grid(v, what):
    if abs(v - round(v / GRID) * GRID) > 1e-4:
        raise SystemExit(f"OFF-GRID: {what} = {v}")
    return round(v, 4)


def xform(px, py, rot):
    if rot == 0:
        return (px, -py)
    if rot == 90:
        return (-py, -px)
    if rot == 180:
        return (-px, py)
    if rot == 270:
        return (py, px)
    raise SystemExit(f"unsupported rotation {rot}")


_DIR_VEC = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}
_VEC_DIR = {v: k for k, v in _DIR_VEC.items()}


class Placed:
    def __init__(self, comp, symbol, x, y, rot):
        self.comp = comp
        self.symbol = symbol
        self.x = x
        self.y = y
        self.rot = rot

    def pin_pos(self, number):
        p = self.symbol.pin(number)
        dx, dy = xform(p.x, p.y, self.rot)
        return (round(self.x + dx, 4), round(self.y + dy, 4))

    def pin_dir(self, number):
        """Outward (away from body) direction on the sheet, degrees
        (0=right, 90=screen-up, 180=left, 270=screen-down)."""
        p = self.symbol.pin(number)
        import math
        a = math.radians((p.angle + 180) % 360)
        vx, vy = round(math.cos(a)), round(math.sin(a))
        dx, dy = xform(vx, vy, self.rot)
        return _VEC_DIR[(round(dx), round(dy))]


def effects(size=1.27, justify=None, hide=False):
    e = ["effects", ["font", ["size", size, size]]]
    if justify:
        e.append(["justify", justify])
    if hide:
        e.append(["hide", "yes"])
    return e


# ---- text collision model --------------------------------------------------

# Glyph advances of KiCad's newstroke font at 1.27 mm (pcbnew PCB_TEXT
# bounding boxes, KiCad 10.0.7, measured as width("|c|") - width("||")).
# A string's ink width is the sum of its advances plus GLYPH_INK; other text
# sizes scale linearly.
_ADV = {
    " ": 0.968, "!": 0.605, '"': 0.968, "#": 1.27, "$": 1.21, "%": 1.451,
    "&": 1.572, "'": 0.605, "(": 0.847, ")": 0.847, "*": 0.968, "+": 1.572,
    ",": 0.605, "-": 1.572, ".": 0.605, "/": 1.33, ":": 0.605, ";": 0.605,
    "<": 1.572, "=": 1.572, ">": 1.572, "?": 1.089, "@": 1.633, "[": 0.847,
    "\\": 0.847, "]": 0.847, "^": 0.726, "_": 0.968, "`": 0.484, "{": 0.847,
    "|": 1.21, "}": 0.847, "~": 0.907,
    "A": 1.089, "B": 1.27, "C": 1.27, "D": 1.27, "E": 1.149, "F": 1.089,
    "G": 1.27, "H": 1.33, "I": 0.605, "J": 0.968, "K": 1.27, "L": 1.028,
    "M": 1.451, "N": 1.33, "O": 1.33, "P": 1.27, "Q": 1.33, "R": 1.27,
    "S": 1.21, "T": 0.968, "U": 1.33, "V": 1.089, "W": 1.451, "X": 1.21,
    "Y": 1.089, "Z": 1.21,
    "a": 1.149, "b": 1.149, "c": 1.089, "d": 1.149, "e": 1.089, "f": 0.726,
    "g": 1.149, "h": 1.149, "i": 0.605, "j": 0.605, "k": 1.028, "l": 0.665,
    "m": 1.693, "n": 1.149, "o": 1.149, "p": 1.149, "q": 1.149, "r": 0.786,
    "s": 1.028, "t": 0.726, "u": 1.149, "v": 0.968, "w": 1.33, "x": 1.028,
    "y": 0.968, "z": 1.028,
}
_ADV.update({str(d): 1.21 for d in range(10)})
GLYPH_INK = 0.2
# global label outline half-height incl. stroke (measured 1.33..1.35 on the
# PDF render; the outline centre line is at 1.27)
LABEL_HALF = 1.4
# A global label (input shape) outline is text_width() plus 2.3 mm of
# margins and arrow (measured on the PDF render: VBAT, USB_D-, VBUS_SENSE
# all within 0.02 mm of it).
LABEL_EXTRA = 2.3


def text_width(text, size=1.27):
    return (sum(_ADV.get(ch, 1.633) for ch in text) + GLYPH_INK) * size / 1.27


def bbox_label(text, pos, angle):
    """Bounding box of a global label incl. its shape outline."""
    length = text_width(text) + LABEL_EXTRA
    x, y = pos
    h = LABEL_HALF
    if angle == 0:
        return (x, y - h, x + length, y + h)
    if angle == 180:
        return (x - length, y - h, x, y + h)
    if angle == 90:
        return (x - h, y - length, x + h, y)
    return (x - h, y, x + h, y + length)


def bbox_text(text, x, y, justify=None):
    w = text_width(text)
    if justify == "left":
        return (x, y - 1.0, x + w, y + 1.0)
    if justify == "right":
        return (x - w, y - 1.0, x, y + 1.0)
    return (x - w / 2, y - 1.0, x + w / 2, y + 1.0)


TITLE_SIZE = 2.54


def title_place(zone, left, content_top):
    """Zone title (2.54 mm, left-justified) heading the zone: its text
    anchor and box, in a band just above the zone's content."""
    at = (round(left, 4), round(content_top - 2.5, 4))
    return at, (at[0], at[1] - 2.0, at[0] + text_width(zone, TITLE_SIZE), at[1] + 2.0)


def bbox_overlap(a, b, pad=0.2):
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0]
                or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def box_dist(a, b):
    dx = max(0.0, a[0] - b[2], b[0] - a[2])
    dy = max(0.0, a[1] - b[3], b[1] - a[3])
    return (dx * dx + dy * dy) ** 0.5



def seg_bbox(a, b, half=0.15):
    return (min(a[0], b[0]) - half, min(a[1], b[1]) - half,
            max(a[0], b[0]) + half, max(a[1], b[1]) + half)


def ink_bbox(pl):
    """Drawn extent of a placed symbol: union of its pin base points (tip +
    length toward the body) and every graphic primitive, plus a stroke."""
    import math
    xs, ys = [], []
    for p in pl.symbol.pins:
        a = math.radians(p.angle)
        bx = p.x + p.length * math.cos(a)
        by = p.y + p.length * math.sin(a)
        dx, dy = xform(bx, by, pl.rot)
        xs.append(pl.x + dx)
        ys.append(pl.y + dy)
    for (x1, y1, x2, y2) in pl.symbol.ink:
        for cx_, cy_ in ((x1, y1), (x2, y2)):
            dx, dy = xform(cx_, cy_, pl.rot)
            xs.append(pl.x + dx)
            ys.append(pl.y + dy)
    if not xs:
        xs, ys = [pl.x], [pl.y]
    return (min(xs) - 0.15, min(ys) - 0.15, max(xs) + 0.15, max(ys) + 0.15)


def body_bbox(pl):
    """Symbol body keep-out for field placement: the ink box plus 1.25 mm."""
    x1, y1, x2, y2 = ink_bbox(pl)
    return (x1 - 1.25, y1 - 1.25, x2 + 1.25, y2 + 1.25)


def stem_box(pl, p):
    """Pin line from tip to base plus the text lane beside it. KiCad draws
    the pin number above a horizontal pin and left of a vertical one,
    0.47..1.88 mm off the line (measured on the PDF render, U2 pin 5);
    names drawn outside the body (offset 0) take the opposite lane."""
    import math
    a = math.radians(p.angle)
    bx = p.x + p.length * math.cos(a)
    by = p.y + p.length * math.sin(a)
    dx1, dy1 = xform(p.x, p.y, pl.rot)
    dx2, dy2 = xform(bx, by, pl.rot)
    x1, x2 = sorted((pl.x + dx1, pl.x + dx2))
    y1, y2 = sorted((pl.y + dy1, pl.y + dy2))
    lane, line = 1.95, 0.15
    far = lane if _outside_name(pl.symbol, p) else line
    near = lane if pl.symbol.pin_numbers_shown else line
    if y1 == y2:  # horizontal stem: number above
        return (x1, y1 - near, x2, y2 + far)
    return (x1 - near, y1, x2 + far, y2)


def _outside_name(symbol, p):
    return (symbol.pin_names_shown and symbol.pin_name_offset == 0
            and p.name not in ("", "~"))


def shows_pin_text(symbol):
    """Pin numbers, or pin names drawn outside the body (offset 0), render
    along the pin stems."""
    return symbol.pin_numbers_shown or any(_outside_name(symbol, p) for p in symbol.pins)


def build_schematic(circuit, layout, origins):
    """Build the sheet with zone origins {zone: (x, y)}. Returns the sexp
    tree and each zone's frame relative to its origin."""
    comps = circuit.COMPONENTS
    nets = circuit.NETS
    nc = set((r, str(p)) for r, p in circuit.NC)
    power_syms = circuit.POWER_SYMBOLS

    symbols = {}
    for c in comps:
        if c["lib_id"] not in symbols:
            symbols[c["lib_id"]] = kicad_sym.load_symbol(c["lib_id"], LOCAL_LIB)
    for lib_id in set(power_syms.values()) | {"power:PWR_FLAG"}:
        symbols[lib_id] = kicad_sym.load_symbol(lib_id, LOCAL_LIB)

    by_ref = {c["ref"]: c for c in comps}
    if len(by_ref) != len(comps):
        raise SystemExit("duplicate references in COMPONENTS")

    # ---- pin -> net coverage bookkeeping --------------------------------
    net_of_pin = {}
    for name, pins in nets.items():
        if len(pins) < 2:
            raise SystemExit(f"net {name} has fewer than 2 pins")
        for ref, pin in pins:
            key = (ref, str(pin))
            if key in net_of_pin:
                raise SystemExit(f"pin {key} in two nets")
            net_of_pin[key] = name
    for key in nc:
        if key in net_of_pin:
            raise SystemExit(f"pin {key} both in net and NC")
        net_of_pin[key] = None

    have = set()
    for c in comps:
        for p in symbols[c["lib_id"]].pins:
            have.add((c["ref"], p.number))
    missing = set(net_of_pin) - have
    uncovered = have - set(net_of_pin)
    if missing:
        raise SystemExit(f"nets reference nonexistent pins: {sorted(missing)}")
    if uncovered:
        raise SystemExit(f"pins not assigned to any net or NC: {sorted(uncovered)}")

    # ---- placement -------------------------------------------------------
    placed = {}
    unplaced = [c["ref"] for c in comps if c["ref"] not in layout.PLACE]
    if unplaced:
        raise SystemExit(f"components missing from layout.PLACE: {unplaced}")
    for ref, (zone, rx, ry, rot) in layout.PLACE.items():
        if ref not in by_ref:
            raise SystemExit(f"layout.PLACE has unknown ref {ref}")
        ox, oy = origins[zone]
        x = check_grid(ox + rx, f"{ref} x")
        y = check_grid(oy + ry, f"{ref} y")
        placed[ref] = Placed(by_ref[ref], symbols[by_ref[ref]["lib_id"]], x, y, rot)

    # ---- authored wires --------------------------------------------------
    # route node: "REF.PIN" | (x, y) zone-relative waypoint
    wire_segments = []  # (net, p1, p2)
    routed_pins = set()

    def resolve(node, zone):
        if isinstance(node, str):
            ref, _, pin = node.partition(".")
            if ref not in placed:
                raise SystemExit(f"route references unknown component {ref}")
            return placed[ref].pin_pos(pin), (ref, pin)
        ox, oy = origins[zone]
        return (check_grid(ox + node[0], "wp x"), check_grid(oy + node[1], "wp y")), None

    for zone, route in layout.WIRES:
        pts = []
        pin_nets = set()
        for node in route:
            pos, pinkey = resolve(node, zone)
            if pinkey:
                if pinkey not in net_of_pin:
                    raise SystemExit(f"route pin {pinkey} unknown")
                pin_nets.add(net_of_pin[pinkey])
                routed_pins.add(pinkey)
            pts.append(pos)
        if len(pin_nets) != 1 or None in pin_nets:
            raise SystemExit(f"route {route} spans nets {pin_nets}")
        net = pin_nets.pop()
        for a, b in zip(pts, pts[1:]):
            if a == b:
                continue
            if a[0] != b[0] and a[1] != b[1]:
                corner = (b[0], a[1])  # horizontal, then vertical
                wire_segments.append((net, a, corner))
                wire_segments.append((net, corner, b))
            else:
                wire_segments.append((net, a, b))

    # coverage by coordinate: stacked pins (MINI-1 GND, USB VBUS pairs) are
    # covered when any pin at the same point is routed
    routed_points = {}
    for ref, pin in routed_pins:
        routed_points.setdefault(placed[ref].pin_pos(pin), set()).add(net_of_pin[(ref, pin)])
    for (ref, pin), net in net_of_pin.items():
        if net is None or (ref, pin) in routed_pins:
            continue
        pos = placed[ref].pin_pos(pin)
        if pos in routed_points:
            if net not in routed_points[pos]:
                raise SystemExit(f"stacked pin {ref}.{pin} at {pos} belongs to "
                                 f"{net} but point is routed as {routed_points[pos]}")
            routed_pins.add((ref, pin))

    # ---- authored power symbols and labels -------------------------------
    power_placements = []  # (lib_id, net, pos, rot, zone)
    for entry in layout.POWER:
        zone, net, rx, ry = entry[:4]
        rot = entry[4] if len(entry) > 4 else 0
        ox, oy = origins[zone]
        pos = (check_grid(ox + rx, "pwr x"), check_grid(oy + ry, "pwr y"))
        lib_id = power_syms.get(net)
        if lib_id is None:
            raise SystemExit(f"POWER entry for net {net} has no power symbol mapping")
        power_placements.append((lib_id, net, pos, rot, zone))

    label_placements = []  # (net, pos, angle)
    for zone, net, rx, ry, angle in layout.LABELS:
        ox, oy = origins[zone]
        pos = (check_grid(ox + rx, "lbl x"), check_grid(oy + ry, "lbl y"))
        if net not in nets:
            raise SystemExit(f"LABELS references unknown net {net}")
        label_placements.append((net, pos, angle))

    # ---- fallback stubs for unrouted pins ---------------------------------
    # nets named "~..." are anonymous (KiCad auto-names them; check_netlist
    # matches them by pin set) — they may not fall back, since the fallback
    # label would leak the "~" name onto the sheet.
    fallback = []  # (net, tip, end, dir)
    seen_fb = set()
    for name, pins in sorted(nets.items()):
        for ref, pin in pins:
            pin = str(pin)
            if (ref, pin) in routed_pins:
                continue
            if name.startswith("~"):
                raise SystemExit(f"anonymous net {name} has unrouted pin {ref}.{pin}")
            pl = placed[ref]
            tip = pl.pin_pos(pin)
            if (name, tip) in seen_fb:
                continue  # stacked pins (module GND, USB VBUS pairs): one stub
            seen_fb.add((name, tip))
            d = pl.pin_dir(pin)
            vx, vy = _DIR_VEC[d]
            end = (round(tip[0] + vx * STUB, 4), round(tip[1] + vy * STUB, 4))
            fallback.append((name, tip, end, d))
            wire_segments.append((name, tip, end))

    zone_of_pin = {}
    for name, pins in nets.items():
        for ref, pin in pins:
            zone_of_pin.setdefault((name, placed[ref].pin_pos(str(pin))),
                                   layout.PLACE[ref][0])
    # power symbols ending a fallback stub: (lib_id, net, pos, rot, zone).
    # GND's graphic hangs below its anchor, the others point up: flip when
    # the stub arrives from the wrong side.
    fallback_power = []
    for net, tip, end, d in fallback:
        if net in power_syms:
            if net == "GND":
                rot = 180 if d == 90 else 0
            else:
                rot = 180 if d == 270 else 0
            fallback_power.append((power_syms[net], net, end, rot, zone_of_pin[(net, tip)]))

    def power_geom(lib_id, net, pos, rot):
        """(symbol origin, value-text position or None, drawn box) of a power
        symbol or PWR_FLAG whose pin sits at pos. A power symbol's value sits
        past its graphic: GND's graphic hangs below its pin (value below),
        the others point up (value above), flipped by rotation."""
        s = symbols[lib_id]
        ppin = s.pins[0]
        dx, dy = xform(ppin.x, ppin.y, rot)
        px, py = round(pos[0] - dx, 4), round(pos[1] - dy, 4)
        box = ink_bbox(Placed(None, s, px, py, rot))
        if lib_id == "power:PWR_FLAG":
            return (px, py), None, box
        below = (net == "GND") == (rot == 0)
        vpos = (px, round(py + (4.4 if below else -4.4), 4))
        tb = bbox_text(net, *vpos)
        box = (min(box[0], tb[0]), min(box[1], tb[1]), max(box[2], tb[2]), max(box[3], tb[3]))
        return (px, py), vpos, box

    # ---- validation: power/label anchors must touch their net -------------
    def on_net_geometry(net, pos):
        for n, a, b in wire_segments:
            if n != net:
                continue
            if min(a[0], b[0]) - 1e-6 <= pos[0] <= max(a[0], b[0]) + 1e-6 and \
               min(a[1], b[1]) - 1e-6 <= pos[1] <= max(a[1], b[1]) + 1e-6 and \
               (a[0] == b[0] == pos[0] or a[1] == b[1] == pos[1] or pos in (a, b)):
                return True
        return False

    for lib_id, net, pos, rot, zone_ in power_placements:
        if not on_net_geometry(net, pos):
            raise SystemExit(f"power symbol {net} at {pos} touches no {net} wire")
    for net, pos, angle in label_placements:
        if not on_net_geometry(net, pos):
            raise SystemExit(f"label {net} at {pos} touches no {net} wire")

    # every named net must carry at least one name source (label or power
    # symbol); anonymous "~" nets are named by KiCad automatically
    named = {net for _, net, _, _, _ in power_placements}
    named |= {net for net, _, _ in label_placements}
    named |= {f for f, _, _, d in fallback}
    for name in nets:
        if name not in named and not name.startswith("~"):
            raise SystemExit(f"net {name} has no label or power symbol anywhere")

    # ---- collision check ---------------------------------------------------
    net_points = {}

    def add_point(net, p):
        net_points.setdefault(p, set()).add(net)

    for net, a, b in wire_segments:
        add_point(net, a)
        add_point(net, b)
    for (ref, pin), net in net_of_pin.items():
        add_point(net if net else f"<NC {ref}.{pin}>", placed[ref].pin_pos(pin))

    merges = []
    for p, names in net_points.items():
        if len(names) > 1:
            merges.append(f"point {p} shared by nets {sorted(names)}")
    for net, a, b in wire_segments:
        (x1, y1), (x2, y2) = a, b
        for q, qnames in net_points.items():
            if q == a or q == b:
                continue
            for qn in qnames:
                if qn == net:
                    continue
                qx, qy = q
                if x1 == x2 == qx and min(y1, y2) - 1e-6 < qy < max(y1, y2) + 1e-6:
                    merges.append(f"net {qn} point {q} lies on {net} wire {a}-{b}")
                elif y1 == y2 == qy and min(x1, x2) - 1e-6 < qx < max(x1, x2) + 1e-6:
                    merges.append(f"net {qn} point {q} lies on {net} wire {a}-{b}")
    if merges:
        raise SystemExit("GEOMETRIC NET MERGES:\n  " + "\n  ".join(sorted(set(merges))))

    # ---- junctions ---------------------------------------------------------
    # authored power-symbol pins count as branches too: a pin lying
    # mid-segment only connects in KiCad when a junction dot is present
    for lib_id, net, pos, rot, zone_ in power_placements:
        add_point(net, pos)
    junctions = set()
    for p, names in net_points.items():
        net = next(iter(names))
        branches = 0
        for n, a, b in wire_segments:
            if n != net:
                continue
            if p == a or p == b:
                branches += 1
            elif (a[0] == b[0] == p[0] and min(a[1], b[1]) < p[1] < max(a[1], b[1])) or \
                 (a[1] == b[1] == p[1] and min(a[0], b[0]) < p[0] < max(a[0], b[0])):
                branches += 2
        # pins at this point add branches too
        pin_count = 0
        for (ref, pin), n in net_of_pin.items():
            if n == net and placed[ref].pin_pos(str(pin)) == p:
                pin_count = 1  # stacked pins count once
                break
        if not pin_count:
            for lib_id, n_, pos, rot, zone_ in power_placements:
                if n_ == net and pos == p:
                    pin_count = 1
                    break
        branches += pin_count
        if branches >= 3:
            junctions.add(p)

    # ---- PWR_FLAG placement -------------------------------------------------
    # one per declared net: at its layout.FLAGS anchor, else the first power
    # symbol, fallback stub end or wire end of that net
    flag_places = []  # (net, pos, zone)
    for net in sorted(circuit.PWR_FLAG_NETS):
        if net in getattr(layout, "FLAGS", {}):
            fz, fx, fy = layout.FLAGS[net]
            fox, foy = origins[fz]
            pos = (check_grid(fox + fx, "flag x"), check_grid(foy + fy, "flag y"))
            # a pin mid-wire stays unconnected in KiCad without a junction
            if not any(n_ == net and pos in (a_, b_) for n_, a_, b_ in wire_segments):
                raise SystemExit(f"FLAGS anchor for {net} at {pos} is no {net} wire end")
            flag_places.append((net, pos, fz))
            continue
        cand = [(p_, z_) for _, n_, p_, _, z_ in power_placements + fallback_power if n_ == net]
        cand += [(end, zone_of_pin[(n_, tip)]) for n_, tip, end, _ in fallback if n_ == net]
        if not cand:
            raise SystemExit(f"PWR_FLAG net {net} has no layout.FLAGS anchor, "
                             f"power symbol or fallback stub")
        flag_places.append((net, cand[0][0], cand[0][1]))

    # ---- field autoplacement (Reference/Value) ------------------------------
    # Greedy collision-aware placement: try above / right / below / left of
    # each symbol body, scored against wires, bodies, pin stems, labels,
    # power symbols and previously placed fields, plus one point per other
    # symbol nearer a field than its own. First zero-score candidate wins;
    # none is a layout error.
    obstacles = []
    for net_, a_, b_ in wire_segments:
        obstacles.append(seg_bbox(a_, b_))
    bodies = {}
    for ref_, pl_ in placed.items():
        bodies[ref_] = body_bbox(pl_)
        obstacles.append(bodies[ref_])
    # pin number/name texts render along the pin outside the body outline —
    # keep fields away from the pin stems of symbols that show them
    stems = {}  # ref -> [(pin, box)]
    for ref_, pl_ in placed.items():
        if not shows_pin_text(pl_.symbol):
            continue
        stems[ref_] = [(p_, stem_box(pl_, p_)) for p_ in pl_.symbol.pins]
        obstacles.extend(b_ for _, b_ in stems[ref_])
    label_items = []  # (net, anchor, bbox, zone)
    for net_, tip_, end_, d_ in fallback:
        if net_ not in power_syms:
            label_items.append((net_, end_, bbox_label(net_, end_, d_), zone_of_pin[(net_, tip_)]))
    for zone_, net_, rx_, ry_, angle_ in layout.LABELS:
        pos_ = (round(origins[zone_][0] + rx_, 4), round(origins[zone_][1] + ry_, 4))
        label_items.append((net_, pos_, bbox_label(net_, pos_, angle_), zone_))
    label_boxes = [(n_, b_) for n_, _, b_, _ in label_items]
    # power symbols and PWR_FLAGs: (lib_id, net, pin pos, rot, zone, box)
    power_items = []
    for lib_id_, net_, pos_, rot_, zone_ in power_placements + fallback_power:
        power_items.append((lib_id_, net_, pos_, rot_, zone_, power_geom(lib_id_, net_, pos_, rot_)[2]))
    for net_, pos_, zone_ in flag_places:
        power_items.append(("power:PWR_FLAG", net_, pos_, 0, zone_,
                            power_geom("power:PWR_FLAG", net_, pos_, 0)[2]))
    obstacles.extend(it[5] for it in power_items)
    obstacles.extend(b for _, b in label_boxes)

    # whole drawn symbol, pin lines included, for the nearest-symbol rule
    inks = {}
    for ref_, pl_ in placed.items():
        b_ = ink_bbox(pl_)
        for p_ in pl_.symbol.pins:
            tx_, ty_ = pl_.pin_pos(p_.number)
            b_ = (min(b_[0], tx_), min(b_[1], ty_), max(b_[2], tx_), max(b_[3], ty_))
        inks[ref_] = b_
    field_layout = {}
    field_fail = []
    for c in comps:
        ref = c["ref"]
        # test points hide their Value (it would duplicate the adjacent net
        # label); only the Reference needs a spot
        tp_only = c["lib_id"] == "Connector:TestPoint"
        bx1, by1, bx2, by2 = bodies[ref]
        cx, cy = (bx1 + bx2) / 2, (by1 + by2) / 2
        cands = [
            ((cx, by1 - 3.5, None), (cx, by1 - 1.3, None)),          # above
            ((bx2 + 0.8, cy - 1.2, "left"), (bx2 + 0.8, cy + 1.2, "left")),   # right
            ((cx, by2 + 1.3, None), (cx, by2 + 3.5, None)),          # below
            ((bx1 - 0.8, cy - 1.2, "right"), (bx1 - 0.8, cy + 1.2, "right")),  # left
            # far variants clear one wire/text lane beyond the near spots
            ((cx, by1 - 6.0, None), (cx, by1 - 3.8, None)),          # above-far
            ((cx, by2 + 3.8, None), (cx, by2 + 6.0, None)),          # below-far
            ((bx2 + 0.8, cy - 3.7, "left"), (bx2 + 0.8, cy - 1.3, "left")),   # right-high
            ((bx2 + 0.8, cy + 1.3, "left"), (bx2 + 0.8, cy + 3.7, "left")),   # right-low
            ((cx, by1 - 8.5, None), (cx, by1 - 6.3, None)),          # above-far2
            ((cx, by2 + 6.3, None), (cx, by2 + 8.5, None)),          # below-far2
            # diagonal quadrants — free space often lives in the corners
            ((bx1 - 0.8, by1 - 3.5, "right"), (bx1 - 0.8, by1 - 1.3, "right")),
            ((bx2 + 0.8, by1 - 3.5, "left"), (bx2 + 0.8, by1 - 1.3, "left")),
            ((bx1 - 0.8, by2 + 1.3, "right"), (bx1 - 0.8, by2 + 3.5, "right")),
            ((bx2 + 0.8, by2 + 1.3, "left"), (bx2 + 0.8, by2 + 3.5, "left")),
        ]
        if ref in layout.FIELD_POS:
            (orx, ory, orj), (ovx, ovy, ovj) = layout.FIELD_POS[ref]
            pl_ = placed[ref]
            cands.insert(0, ((pl_.x + orx, pl_.y + ory, orj),
                             (pl_.x + ovx, pl_.y + ovy, ovj)))
        def texts(cand):
            """(box, anchor) per shown field; the anchor is the justification
            point, where reading starts"""
            (rx, ry, rj), (vx, vy, vj) = cand
            out = [(bbox_text(ref, rx, ry, rj), (rx, ry, rx, ry))]
            if not tp_only:
                out.append((bbox_text(c["value"], vx, vy, vj), (vx, vy, vx, vy)))
            return out

        def nearer(anchor):
            """Other symbols nearer the anchor than this one: a field reads
            as belonging to the nearest symbol."""
            own = box_dist(anchor, inks[ref])
            return [r_ for r_, ib in inks.items() if r_ != ref and box_dist(anchor, ib) < own]

        best, best_score = None, None
        for cand in cands:
            score = 0
            for tb, anchor in texts(cand):
                for ob in obstacles:
                    if ob is bodies[ref]:
                        continue
                    if bbox_overlap(tb, ob):
                        score += 1
                score += len(nearer(anchor))
            if best_score is None or score < best_score:
                best, best_score = cand, score
            if score == 0:
                break
        field_layout[ref] = best
        if best_score:
            near = sorted({r_ for _, anchor in texts(best) for r_ in nearer(anchor)})
            field_fail.append(f"fields of {ref} collide in every candidate spot "
                              f"(best: {best_score} overlaps"
                              + (f"; nearer to {', '.join(near)}" if near else "") + ")")
        (rx, ry, rj), (vx, vy, vj) = best
        obstacles.append(bbox_text(ref, rx, ry, rj))
        if not tp_only:
            obstacles.append(bbox_text(c["value"], vx, vy, vj))

    # ---- readability checks (fatal: LAYOUT ERRORS) --------------------------
    warns = []
    def _on_seg(q, a, b):
        return (min(a[0], b[0]) - 1e-6 <= q[0] <= max(a[0], b[0]) + 1e-6
                and min(a[1], b[1]) - 1e-6 <= q[1] <= max(a[1], b[1]) + 1e-6
                and (a[0] == b[0] == q[0] or a[1] == b[1] == q[1]))

    for net_, a_, b_ in wire_segments:
        sb = seg_bbox(a_, b_, 0.05)
        for ref_, bb in bodies.items():
            own = any(_on_seg(placed[ref_].pin_pos(p.number), a_, b_)
                      for p in placed[ref_].symbol.pins)
            if own:
                continue
            inner = (bb[0] + 1.2, bb[1] + 1.2, bb[2] - 1.2, bb[3] - 1.2)
            if inner[0] < inner[2] and inner[1] < inner[3] and bbox_overlap(sb, inner, 0):
                warns.append(f"wire {net_} {a_}-{b_} crosses body of {ref_}")
    for lnet, lb in label_boxes:
        for ref_, bb in bodies.items():
            inner = (bb[0] + 1.0, bb[1] + 1.0, bb[2] - 1.0, bb[3] - 1.0)
            if inner[0] < inner[2] and inner[1] < inner[3] and bbox_overlap(lb, inner, 0):
                warns.append(f"label {lnet} overlaps body of {ref_}")
        # a label's text box must not lie along ANY wire (its own included —
        # mid-wire anchors read ambiguously); the -0.6 pad tolerates the
        # unavoidable touch at the anchor point itself
        for net_, a_, b_ in wire_segments:
            if bbox_overlap(lb, seg_bbox(a_, b_, 0.05), -0.6):
                warns.append(f"label {lnet} box {tuple(round(v, 1) for v in lb)} "
                             f"lies on {net_} wire {a_}-{b_}")
    warns.extend(field_fail)

    # ---- drawn-item overlap check ------------------------------------------
    # Every drawn item as a box from the measured KiCad geometry: symbol ink,
    # pin stems with their number lanes, Reference/Value text, global labels,
    # power symbols and PWR_FLAGs with their value text. No two items may
    # overlap, and no wire may cross an item it does not connect to. Exempt:
    # a symbol's own ink and stems against each other, and a wire against
    # the pin/label/power symbol it ends at (or, for a label or power
    # symbol, passes through the anchor of on its own net). Global label
    # outlines are 2.54 mm tall, so labels stacked on the 2.54 mm pin pitch
    # share a border line: label pairs compare their outline centre lines.
    items = []  # (desc, owner, box, zone, exempt_points, net)
    for ref_, pl_ in placed.items():
        z_ = layout.PLACE[ref_][0]
        tips = {pl_.pin_pos(p_.number) for p_ in pl_.symbol.pins}
        items.append((f"{ref_} body", ref_, ink_bbox(pl_), z_, tips, None))
        for p_, b_ in stems.get(ref_, []):
            items.append((f"{ref_} pin {p_.number}", ref_, b_, z_,
                          {pl_.pin_pos(p_.number)}, None))
        c_ = by_ref[ref_]
        (rx_, ry_, rj_), (vx_, vy_, vj_) = field_layout[ref_]
        items.append((f"{ref_} reference", ref_ + "/f", bbox_text(ref_, rx_, ry_, rj_), z_, set(), None))
        if c_["lib_id"] != "Connector:TestPoint":
            items.append((f"{ref_} value", ref_ + "/v",
                          bbox_text(c_["value"], vx_, vy_, vj_), z_, set(), None))
    axis_of = {}  # label/power owner -> 0 (extends along x) or 1 (along y)
    for i_, (net_, pos_, b_, z_) in enumerate(label_items):
        items.append((f"label {net_} at {pos_}", f"lbl{i_}", b_, z_, {pos_}, net_))
        axis_of[f"lbl{i_}"] = 0 if pos_[0] in (b_[0], b_[2]) else 1
    for i_, (lib_id_, net_, pos_, rot_, z_, b_) in enumerate(power_items):
        items.append((f"{lib_id_} {net_} at {pos_}", f"pwr{i_}", b_, z_, {pos_}, net_))
        axis_of[f"pwr{i_}"] = 1 if rot_ in (0, 180) else 0

    def _symbol_part(owner):
        return owner in placed

    def _centre_line(b):
        d = LABEL_HALF - 1.27 + 1e-3  # float slack: shared lines compare equal
        return (b[0] + d, b[1] + d, b[2] - d, b[3] - d)

    for i_, (d1, o1, b1, z1, _, _) in enumerate(items):
        for d2, o2, b2, z2, _, _ in items[i_ + 1:]:
            if o1 == o2 and _symbol_part(o1):
                continue
            if o1.startswith("lbl") and o2.startswith("lbl"):
                b1_, b2_ = _centre_line(b1), _centre_line(b2)
            else:
                b1_, b2_ = b1, b2
            if bbox_overlap(b1_, b2_, 0):
                warns.append(f"{d1} overlaps {d2}")
    for net_, a_, b_ in wire_segments:
        wb = seg_bbox(a_, b_, 0.1)
        for d1, o1, b1, z1, pts1, n1 in items:
            if not bbox_overlap(b1, wb, 0):
                continue
            if n1 is None and (a_ in pts1 or b_ in pts1):
                continue  # wire ends at this symbol's own pin
            if n1 == net_ and any(_on_seg(p_, a_, b_) for p_ in pts1):
                # anchored on its own wire: fine while the wire only meets
                # the item at the anchor, not along the item's length
                k = axis_of[o1]
                anchor = next(iter(pts1))[k]
                lo, hi = max(b1[k], wb[k]), min(b1[k + 2], wb[k + 2])
                if anchor - 0.3 <= lo and hi <= anchor + 0.3:
                    continue
            warns.append(f"{net_} wire {a_}-{b_} crosses {d1}")

    # ---- zone frames auto-fit around their content -------------------------
    # The title heads the zone in a band above its content, left-aligned
    # with it; the frame hugs content and title.
    zone_ext = {}

    def grow(zone, b):
        cur = zone_ext.get(zone, b)
        zone_ext[zone] = (min(cur[0], b[0]), min(cur[1], b[1]),
                          max(cur[2], b[2]), max(cur[3], b[3]))

    for zone, route in layout.WIRES:
        pts = [resolve(node, zone)[0] for node in route]
        for a, b in zip(pts, pts[1:]):
            grow(zone, seg_bbox(a, b, 0.1))
    for net, tip, end, d in fallback:
        grow(zone_of_pin[(net, tip)], seg_bbox(tip, end, 0.1))
    for _, _, b_, z_, _, _ in items:
        grow(z_, b_)
    titles, frames = {}, {}
    for z_, e_ in zone_ext.items():
        titles[z_], tb_ = title_place(z_, e_[0], e_[1])
        grow(z_, tb_)
        e_ = zone_ext[z_]
        frames[z_] = (e_[0] - FRAME_MARGIN, e_[1] - FRAME_MARGIN,
                      e_[2] + FRAME_MARGIN, e_[3] + FRAME_MARGIN)
    if warns:
        print(f"LAYOUT ERRORS ({len(set(warns))}):")
        for w in sorted(set(warns)):
            print("  " + w)
        raise SystemExit("clean-by-design layout check failed")

    # ---- crossing report (informational) ------------------------------------
    crossings = []
    for i, (n1, a1, b1) in enumerate(wire_segments):
        for n2, a2, b2 in wire_segments[i + 1:]:
            if n1 == n2:
                continue
            # perpendicular mid-mid intersections only (touching cases are
            # already fatal in the collision check)
            if a1[0] == b1[0] and a2[1] == b2[1]:
                v, h = (a1, b1), (a2, b2)
            elif a1[1] == b1[1] and a2[0] == b2[0]:
                v, h = (a2, b2), (a1, b1)
            else:
                continue
            vx = v[0][0]
            hy = h[0][1]
            if min(h[0][0], h[1][0]) < vx < max(h[0][0], h[1][0]) and \
               min(v[0][1], v[1][1]) < hy < max(v[0][1], v[1][1]):
                crossings.append(f"{n1} x {n2} at ({vx}, {hy})")
    if crossings:
        print(f"wire crossings (no connection, informational): {len(crossings)}")
        for c_ in sorted(set(crossings)):
            print("  " + c_)


    # ---- emit --------------------------------------------------------------
    sch = ["kicad_sch",
           ["version", 20231120],
           ["generator", Q("thermometer-c6-generate")],
           ["uuid", Q(ROOT_UUID)],
           ["paper", Q(layout.PAPER)],
           ["title_block",
            ["title", Q("ESP32-C6 Ultra-Low-Power E-Paper Thermometer")],
            ["rev", Q(circuit.REV)],
            ["comment", 1, Q("Universal 24-pin Good Display EPD, gated booster, RESE 0.47/2.2/3 solder-select")],
            ["comment", 2, Q("LDO power tree (buck-cliff avoidance), load-sharing USB-C, high-side switched battery divider")],
            ["comment", 3, Q("Generated by generator/generate.py from circuit.py + layout.py - do not edit by hand")]]]

    lib_block = ["lib_symbols"]
    for lib_id in sorted(symbols):
        lib_block.append(symbols[lib_id].node)
    sch.append(lib_block)

    body = []
    seg_seen = {}
    for net, a, b in wire_segments:
        k = f"{net}/{a}/{b}"
        seg_seen[k] = seg_seen.get(k, 0) + 1
        if seg_seen[k] > 1:
            k += f"/{seg_seen[k]}"
        body.append(["wire", ["pts", ["xy", a[0], a[1]], ["xy", b[0], b[1]]],
                     ["stroke", ["width", 0], ["type", "default"]],
                     ["uuid", Q(uid("wire/" + k))]])
    for p in sorted(junctions):
        body.append(["junction", ["at", p[0], p[1]], ["diameter", 0],
                     ["color", 0, 0, 0, 0], ["uuid", Q(uid(f"junc/{p}"))]])
    for ref, pin in sorted(nc):
        pos = placed[ref].pin_pos(pin)
        body.append(["no_connect", ["at", pos[0], pos[1]],
                     ["uuid", Q(uid(f"nc/{ref}.{pin}"))]])

    just_of = {0: "left", 90: "left", 180: "right", 270: "right"}
    for net, tip, end, d in fallback:
        if net not in power_syms:
            body.append(["global_label", Q(net), ["shape", "input"],
                         ["at", end[0], end[1], d],
                         effects(justify=just_of[d]),
                         ["uuid", Q(uid(f"label/{net}/{tip}"))]])
    for net, pos, angle in label_placements:
        body.append(["global_label", Q(net), ["shape", "input"],
                     ["at", pos[0], pos[1], angle],
                     effects(justify=just_of[angle]),
                     ["uuid", Q(uid(f"albl/{net}/{pos}"))]])

    pwr_seq = [0]
    for lib_id, net, pos, rot, zone_ in power_placements + fallback_power:
        ppin = symbols[lib_id].pins[0]
        (px, py), vpos, _ = power_geom(lib_id, net, pos, rot)
        pwr_seq[0] += 1
        pref = ("#FLG%03d" if lib_id == "power:PWR_FLAG" else "#PWR%03d") % pwr_seq[0]
        key = f"{net}/{pos}"
        body.append(["symbol", ["lib_id", Q(lib_id)], ["at", px, py, rot], ["unit", 1],
                     ["exclude_from_sim", "no"], ["in_bom", "no"], ["on_board", "yes"],
                     ["dnp", "no"], ["uuid", Q(uid("pwr/" + key))],
                     ["property", Q("Reference"), Q(pref), ["at", px, py, 0], effects(hide=True)],
                     ["property", Q("Value"), Q(net), ["at", vpos[0], vpos[1], 0], effects()],
                     ["property", Q("Footprint"), Q(""), ["at", px, py, 0], effects(hide=True)],
                     ["property", Q("Datasheet"), Q(""), ["at", px, py, 0], effects(hide=True)],
                     ["pin", Q(ppin.number), ["uuid", Q(uid("pwrpin/" + key))]],
                     ["instances", ["project", Q(PROJECT_NAME),
                                    ["path", Q("/" + ROOT_UUID),
                                     ["reference", Q(pref)], ["unit", 1]]]]])

    for net, pos, _ in flag_places:
        ppin = symbols["power:PWR_FLAG"].pins[0]
        (px, py), _, _ = power_geom("power:PWR_FLAG", net, pos, 0)
        pwr_seq[0] += 1
        pref = "#FLG%03d" % pwr_seq[0]
        body.append(["symbol", ["lib_id", Q("power:PWR_FLAG")], ["at", px, py, 0], ["unit", 1],
                     ["exclude_from_sim", "no"], ["in_bom", "no"], ["on_board", "yes"],
                     ["dnp", "no"], ["uuid", Q(uid("flag/" + net))],
                     ["property", Q("Reference"), Q(pref), ["at", px, py, 0], effects(hide=True)],
                     ["property", Q("Value"), Q("PWR_FLAG"), ["at", px, py - 2, 0], effects(hide=True)],
                     ["property", Q("Footprint"), Q(""), ["at", px, py, 0], effects(hide=True)],
                     ["property", Q("Datasheet"), Q(""), ["at", px, py, 0], effects(hide=True)],
                     ["pin", Q(ppin.number), ["uuid", Q(uid("flagpin/" + net))]],
                     ["instances", ["project", Q(PROJECT_NAME),
                                    ["path", Q("/" + ROOT_UUID),
                                     ["reference", Q(pref)], ["unit", 1]]]]])

    # component instances
    for c in comps:
        pl = placed[c["ref"]]
        s = symbols[c["lib_id"]]
        x, y, rot = pl.x, pl.y, pl.rot
        (rx, ry, rj), (vx_, vy_, vj) = field_layout[c["ref"]]
        # property text renders at symbol_rotation + property_angle, so
        # counter-rotate 90/270 instances to keep fields horizontal (180 is
        # already normalized to readable by KiCad — counter-rotating it
        # would double-flip the text upside down). At effective 180 KiCad
        # mirrors the justification while normalizing, so swap it to get the
        # placement the autoplacer scored.
        pa = (360 - rot) % 360 if rot in (90, 270) else 0
        swap = {"left": "right", "right": "left", None: None}
        hide_value = c["lib_id"] == "Connector:TestPoint"
        node = ["symbol", ["lib_id", Q(c["lib_id"])], ["at", x, y, rot], ["unit", 1],
                ["exclude_from_sim", "no"],
                # not-in-BOM: DNP parts and copper-only/mechanical parts with
                # no orderable LCSC number (TPs, solder jumpers, holes)
                ["in_bom", "no" if (c.get("dnp") or not c.get("lcsc")) else "yes"],
                ["on_board", "yes"],
                ["dnp", "yes" if c.get("dnp") else "no"],
                ["uuid", Q(uid("sym/" + c["ref"]))],
                ["property", Q("Reference"), Q(c["ref"]),
                 ["at", round(rx, 4), round(ry, 4), pa],
                 effects(justify=swap[rj] if rot == 180 else rj)],
                ["property", Q("Value"), Q(c["value"]),
                 ["at", round(vx_, 4), round(vy_, 4), pa],
                 effects(justify=swap[vj] if rot == 180 else vj,
                         hide=hide_value)],
                ["property", Q("Footprint"), Q(c.get("footprint", "")),
                 ["at", x, y, 0], effects(hide=True)],
                ["property", Q("Datasheet"), Q(c.get("datasheet", "~")),
                 ["at", x, y, 0], effects(hide=True)],
                ["property", Q("LCSC"), Q(c.get("lcsc", "")),
                 ["at", x, y, 0], effects(hide=True)]]
        for p in s.pins:
            node.append(["pin", Q(p.number), ["uuid", Q(uid(f"pin/{c['ref']}.{p.number}"))]])
        node.append(["instances", ["project", Q(PROJECT_NAME),
                                   ["path", Q("/" + ROOT_UUID),
                                    ["reference", Q(c["ref"])], ["unit", 1]]]])
        body.append(node)

    # zone titles + frames sized to proven content extents
    for z in layout.ZONES:
        x1, y1, x2, y2 = frames[z]
        body.append(["text", Q(z), ["exclude_from_sim", "no"],
                     ["at", titles[z][0], titles[z][1], 0],
                     effects(size=TITLE_SIZE, justify="left"),
                     ["uuid", Q(uid("ztext/" + z))]])
        body.append(["rectangle", ["start", round(x1, 4), round(y1, 4)],
                     ["end", round(x2, 4), round(y2, 4)],
                     ["stroke", ["width", 0.1], ["type", "dash"]],
                     ["fill", ["type", "none"]],
                     ["uuid", Q(uid("zbox/" + z))]])

    sch.extend(body)
    sch.append(["sheet_instances", ["path", Q("/"), ["page", Q("1")]]])
    rel = {z: (f[0] - origins[z][0], f[1] - origins[z][1],
               f[2] - origins[z][0], f[3] - origins[z][1]) for z, f in frames.items()}
    return sch, rel


def _top_of(symbol, rot):
    ys = []
    for p in symbol.pins:
        _, dy = xform(p.x, p.y, rot)
        ys.append(-dy)
    return max(ys, default=0)


def write_project():
    pro_path = os.path.join(PROJECT_DIR, PROJECT_NAME + ".kicad_pro")
    if not os.path.exists(pro_path):
        with open(pro_path, "w") as f:
            f.write('{\n  "meta": { "filename": "%s.kicad_pro", "version": 3 },\n'
                    '  "schematic": { "legacy_lib_dir": "", "legacy_lib_list": [] }\n}\n'
                    % PROJECT_NAME)


def write_bom(circuit):
    path = os.path.join(PROJECT_DIR, "bom", PROJECT_NAME + "-bom.csv")
    rows = {}
    for c in circuit.COMPONENTS:
        # skip DNP and copper-only parts (test points, solder jumpers)
        if c.get("dnp") or not c.get("footprint") or not c.get("lcsc"):
            continue
        key = (c["value"], c["footprint"], c.get("lcsc", ""))
        rows.setdefault(key, []).append(c["ref"])
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
        for (value, footprint, lcsc), refs in sorted(rows.items(), key=lambda kv: kv[1][0]):
            w.writerow([value, ",".join(sorted(refs)), footprint, lcsc])


def pack_zones(layout, rel):
    """Zone origins from layout.SHEET: rows top to bottom, columns left to
    right, zones stacked top to bottom within a column (a tuple). Frames sit
    ZONE_GAP apart, starting at the drawable corner; origins snap up to the
    grid."""
    import math

    def snap(v):
        return round(math.ceil(round(v / GRID, 6)) * GRID, 4)

    origins = {}
    y = SHEET_CORNER[1]
    for row in layout.SHEET:
        x = SHEET_CORNER[0]
        row_bottom = y
        for col in row:
            cy, col_right = y, x
            for z in (col if isinstance(col, tuple) else (col,)):
                f = rel[z]
                ox, oy = snap(x - f[0]), snap(cy - f[1])
                origins[z] = (ox, oy)
                cy = oy + f[3] + ZONE_GAP
                col_right = max(col_right, ox + f[2])
            row_bottom = max(row_bottom, cy - ZONE_GAP)
            x = col_right + ZONE_GAP
        y = row_bottom + ZONE_GAP
    return origins


def sheet_errors(layout, origins, rel):
    """Frames must be ZONE_GAP apart, inside the drawable area and clear of
    the title block."""
    w, h = PAPER_MM[layout.PAPER]
    frames = {z: (origins[z][0] + f[0], origins[z][1] + f[1],
                  origins[z][0] + f[2], origins[z][1] + f[3]) for z, f in rel.items()}
    errs = []
    names = sorted(frames)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if bbox_overlap(frames[a], frames[b], ZONE_GAP - 1e-6):
                errs.append(f"zone frames {a!r} and {b!r} are closer than {ZONE_GAP} mm")
    tb = (w - SHEET_CORNER[0] - TITLE_BLOCK[0], h - SHEET_CORNER[1] - TITLE_BLOCK[1],
          w - SHEET_CORNER[0], h - SHEET_CORNER[1])
    for z, f in frames.items():
        if f[0] < SHEET_CORNER[0] or f[1] < SHEET_CORNER[1] or \
           f[2] > w - SHEET_CORNER[0] or f[3] > h - SHEET_CORNER[1]:
            errs.append(f"zone {z!r} frame {tuple(round(v, 1) for v in f)} leaves "
                        f"the {layout.PAPER} drawable area")
        if bbox_overlap(f, tb, 0):
            errs.append(f"zone {z!r} frame overlaps the title block")
    return errs


def main():
    sys.path.insert(0, HERE)
    import circuit
    import layout
    # pass 1 measures each zone's frame with the zones far apart; pass 2
    # builds the packed sheet. Field placement only sees obstacles inside a
    # zone's own frame, so the frames must come out identical.
    far = {z: (round(i * 635 * GRID, 4), round(100 * GRID, 4)) for i, z in enumerate(layout.ZONES)}
    _, rel = build_schematic(circuit, layout, far)
    origins = pack_zones(layout, rel)
    sch, rel2 = build_schematic(circuit, layout, origins)
    errs = sheet_errors(layout, origins, rel2)
    if any(abs(a - b) > 1e-6 for z in rel for a, b in zip(rel[z], rel2[z])):
        errs.append("zone frames changed between the measuring and packed passes")
    if errs:
        print(f"LAYOUT ERRORS ({len(errs)}):")
        for e in errs:
            print("  " + e)
        raise SystemExit("clean-by-design layout check failed")
    out = os.path.join(PROJECT_DIR, PROJECT_NAME + ".kicad_sch")
    with open(out, "w") as f:
        f.write(sexp.dumps(sch))
    write_project()
    write_bom(circuit)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
