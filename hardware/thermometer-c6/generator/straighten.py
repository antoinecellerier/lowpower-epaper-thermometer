#!/usr/bin/env python3
"""Board-wide trace tidier for the authored copper.

Runs moves that simplify a polyline without changing what it connects, each
one gated by a render + DRC + rule-check cycle on BOTH board variants, and
repeats until no move improves the board:

  re-route   replace the vertices between two points of one polyline by the
             shortest 45-degree path between them (none or one corner). This
             collapses Z-kinks, bumps and pad-entry dog-legs. It never creates
             an off-45 segment.
  corner cut grow the chamfer of a right-angle corner as far as the
             neighbouring copper allows. Lanes nested round one bend pack
             against each other over successive passes, innermost first.
  collinear  drop vertices that sit on the line between their neighbours.
  via slide  (--vias) move a GND stitch via along its own stub towards the pad
             it grounds, as close as the pre-screen and the gate allow.

    python3 generator/straighten.py [--layout | --vias] [--dry-run] [--fast]
                                    [--sep MM] [--min-gain MM] [--span N]

Default target: pcb_routes.py's signal TRACKS. --layout: pcb_layout.py's GND
TRACKS. --vias: pcb_layout.py's STITCH vias and their stubs. --dry-run lists
candidates without rendering or writing. --fast gates on the 4-layer DRC and
check_pcb only (exploration; rerun without it before committing).

A move is a candidate when it lowers the polyline's cost:
length + BEND_W per corner + MICRO_W per segment under MICRO_LEN + ACUTE_W per
turn over 90 degrees + SKEW_W per off-45 segment. Ends never move; a vertex
that carries a via or a same-net tee stays.

Gate (a candidate/batch is rejected on any of): pcb.py failure; drc_summary
--gate not clean; an unconnected item; schematic parity; check_pcb, via_rules
or track_rules failing; and the same on the 2-layer variant with zero DRC
items. Candidates more than --sep apart are batch-tested and bisected on
failure. A cycle is slow, so candidates are pre-screened geometrically first:
clearance to other-net segments, vias and pad boxes, keep-outs and the board
edge, and every same-net tee end, via or pad the old path touched must still
touch the new one. The screen only costs missed candidates; the gate decides.

What this tool cannot do is topological: reorder lanes, move a via past
another net, re-plan a detour. That is the trace-tidy skill.
"""
import json
import math
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

ROUTES = os.path.join(HERE, "pcb_routes.py")
LAYOUT = os.path.join(HERE, "pcb_layout.py")
BOARD = os.path.join(PROJECT, "thermometer-c6.kicad_pcb")
DRC_JSON = os.path.join(PROJECT, "out", "drc.json")

# Which polyline list to straighten: "routes" = pcb_routes.py TRACKS (signal
# copper), "layout" = pcb_layout.py TRACKS (the GND lacing). The gate is
# identical either way (pcb.py renders both files); only the load/write ends
# differ. Set from --layout in main().
TARGET = "routes"


def target_file():
    return LAYOUT if TARGET == "layout" else ROUTES

# DRC violation types that never gate copper edits: M6 pours + M7 silk.
WAIVED = {"starved_thermal", "silk_edge_clearance", "silk_overlap",
          "silk_over_copper"}

SEP = 5.0          # min mm between two candidates batched together
MIN_GAIN = 0.05    # skip moves that lower the cost by less than this
MAX_SPAN = 6       # most segments one re-route may replace
FAST = False       # --fast: 4-layer DRC + check_pcb only
BEND_W = 0.5       # cost of one corner, in mm of track
MICRO_LEN = 0.15   # a segment shorter than this is a micro segment
MICRO_W = 0.3
ACUTE_W = 2.0      # a turn sharper than 90 degrees
SKEW_W = 5.0       # a segment off the 45-degree grid
CUT_MIN = 0.1      # smallest chamfer growth worth a gate cycle
CUT_STEP = 0.01    # chamfer sizes are tried on this grid
CUT_LEFT = 0.5     # a cut leaves this much straight run, or none at all
# Never re-routed one track at a time: the USB pair stays side by side, and the
# 32 kHz crystal's two tracks are laid out against verify/via_rules.py rule d.
SKIP_NETS = {"USB_D+", "USB_D-", "XTAL_32K_P", "XTAL_32K_N"}
COLLINEAR_TOL = 1e-3   # mm perpendicular offset counted as collinear
BATCH_CAP = 32     # max candidates per batch (bounds bisection depth)
INDIV_THRESH = 6   # bisect down to this size, then test members one by one


def d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def r3(p):
    return (round(p[0], 3), round(p[1], 3))


def seg_pt_dist(p, a, b):
    """Distance from point p to segment a-b."""
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    ll = dx * dx + dy * dy
    if ll == 0:
        return d(p, a)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / ll))
    return d(p, (ax + t * dx, ay + t * dy))


def seg_seg_dist(a, b, c, e):
    """Distance between segments a-b and c-e (0 if they intersect)."""
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    o1, o2 = orient(a, b, c), orient(a, b, e)
    o3, o4 = orient(c, e, a), orient(c, e, b)
    if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)):
        return 0.0
    return min(seg_pt_dist(c, a, b), seg_pt_dist(e, a, b),
               seg_pt_dist(a, c, e), seg_pt_dist(b, c, e))


def seg_rect_dist(a, b, rect):
    """Distance from segment a-b to rectangle (x1,y1,x2,y2) (0 if touching)."""
    x1, y1, x2, y2 = rect
    inside = (x1 <= a[0] <= x2 and y1 <= a[1] <= y2) or \
             (x1 <= b[0] <= x2 and y1 <= b[1] <= y2)
    if inside:
        return 0.0
    corners = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    return min(seg_seg_dist(a, b, corners[i], corners[(i + 1) % 4])
               for i in range(4))


# --- model I/O -------------------------------------------------------------

def load():
    """Fresh import of the target module -> (tracks, vias). tracks are mutable:
    [net, layer, width, [(x, y), ...]]. For the layout (GND) target the STITCH
    vias stand in for `vias` so GND vertices sitting on a stitch via are treated
    as load-bearing junctions."""
    import importlib
    if TARGET == "layout":
        # pcb_layout appends pcb_routes.TRACKS unless PCB_NO_ROUTES is set, so
        # reload with it set to get the GND-only list, then restore the env so
        # the subprocess renders (which own connectivity) still see full copper.
        prev = os.environ.get("PCB_NO_ROUTES")
        os.environ["PCB_NO_ROUTES"] = "1"
        try:
            import pcb_layout
            importlib.reload(pcb_layout)
            tracks = [[n, l, w, [tuple(p) for p in pts]]
                      for n, l, w, pts in pcb_layout.TRACKS]
            vias = [("GND", e[0], e[1]) for e in pcb_layout.STITCH]
        finally:
            if prev is None:
                del os.environ["PCB_NO_ROUTES"]
            else:
                os.environ["PCB_NO_ROUTES"] = prev
        _remember(tracks)
        return tracks, vias
    import pcb_routes
    importlib.reload(pcb_routes)
    tracks = [[n, l, w, [tuple(p) for p in pts]]
              for n, l, w, pts in pcb_routes.TRACKS]
    _remember(tracks)
    return tracks, list(pcb_routes.VIAS)


_ON_DISK = []      # the target's polylines as its file holds them now


def _fmt(pts):
    return "[" + ", ".join(f"({x}, {y})" for x, y in pts) + "]"


def write(tracks, vias):
    """Replace only the changed polylines in the target file, as text, so
    comments, order and every untouched row stay byte-identical. `tracks` is
    index-aligned with what load() returned. Vias never move here."""
    path = target_file()
    src = open(path).read()
    for (_net, _layer, _width, pts), old in zip(tracks, _ON_DISK):
        if list(pts) == old:
            continue
        if src.count(_fmt(old)) != 1:
            raise SystemExit(f"straighten: {_fmt(old)[:70]}... is not unique "
                             f"in {os.path.basename(path)}")
        src = src.replace(_fmt(old), _fmt(pts))
    tmp = path + ".tmp"
    open(tmp, "w").write(src)
    os.replace(tmp, path)
    _ON_DISK[:] = [list(t[3]) for t in tracks]


def _remember(tracks):
    """Record the file's polylines and refuse a file this writer cannot edit
    text-exactly."""
    src = open(target_file()).read()
    bad = [t for t in tracks if src.count(_fmt(t[3])) != 1]
    if bad:
        raise SystemExit(
            f"straighten: {len(bad)} polylines are not written in "
            f"{os.path.basename(target_file())} the way this tool formats "
            f"them, or occur twice; first: {bad[0][0]} {_fmt(bad[0][3])[:60]}")
    _ON_DISK[:] = [list(t[3]) for t in tracks]


def nverts(tracks):
    return sum(len(t[3]) for t in tracks)


def length(tracks):
    return sum(d(pts[i], pts[i + 1])
               for _, _, _, pts in tracks for i in range(len(pts) - 1))


# --- gate ------------------------------------------------------------------

L2DIR = os.path.join(PROJECT, "out", "2layer")
L2BOARD = os.path.join(L2DIR, "thermometer-c6.kicad_pcb")
DRC2_JSON = os.path.join(PROJECT, "out", "drc2.json")
RULE_CHECKS = ("check_pcb.py", "via_rules.py", "track_rules.py")


def _run(cmd, **extra):
    # PYTHONDONTWRITEBYTECODE: this tool rewrites pcb_routes.py many times a
    # minute; a same-second same-size rewrite makes a stale __pycache__ entry
    # look valid and pcb.py then renders copper that is not on disk (phantom
    # DRC shorts). Disable bytecode caching for every child.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **extra)
    return subprocess.run(cmd, cwd=PROJECT, capture_output=True, text=True,
                          env=env)


def _drc(board, out):
    r = _run(["kicad-cli", "pcb", "drc", "--severity-all",
              "--schematic-parity", "--refill-zones", "--format", "json",
              "-o", out, board])
    if r.returncode not in (0, 5):   # 5 = violations found (judged from json)
        return None, "drc-cli:" + r.stderr.strip()[:80]
    return json.load(open(out)), ""


def _tail(r):
    return ((r.stdout + r.stderr).strip().splitlines() or ["?"])[-1][:90]


def gate():
    """Render + DRC + rule checks on the 4-layer board, then on the 2-layer
    variant. Returns (ok, reason)."""
    r = _run([sys.executable, os.path.join(HERE, "pcb.py")])
    if r.returncode != 0:
        return False, "pcb.py:" + _tail(r)
    dd, why = _drc(BOARD, DRC_JSON)
    if dd is None:
        return False, why
    r = _run([sys.executable, os.path.join(PROJECT, "verify", "drc_summary.py"),
              "--gate"])
    if r.returncode != 0:
        h = {}
        for v in dd.get("violations", []):
            if v.get("type") not in WAIVED:
                h[v["type"]] = h.get(v["type"], 0) + 1
        return False, "viol:" + ",".join(f"{k}x{n}" for k, n in h.items())
    # A finished board has no unconnected item, so any is a regression,
    # GND included: a pad under a no-fill keep-out has no pour to fall back on.
    nunc = len(dd.get("unconnected_items", []))
    if nunc:
        return False, f"unconnected:{nunc}"
    if dd.get("schematic_parity"):
        return False, f"parity:{len(dd['schematic_parity'])}"
    for chk in (RULE_CHECKS[:1] if FAST else RULE_CHECKS):
        r = _run([sys.executable, os.path.join(PROJECT, "verify", chk)])
        if r.returncode != 0:
            return False, f"{chk[:-3]}:" + _tail(r)
    if FAST:
        return True, "ok (fast: 4-layer DRC and check_pcb only)"
    # 2-layer variant: same sources, rendered beside the board (make pcb2)
    os.makedirs(L2DIR, exist_ok=True)
    for name in ("thermometer-c6.kicad_pro", "thermometer-c6.kicad_sch"):
        with open(os.path.join(PROJECT, name), "rb") as f:
            open(os.path.join(L2DIR, name), "wb").write(f.read())
    r = _run([sys.executable, os.path.join(HERE, "pcb.py")],
             PCB_LAYERS="2", PCB_OUT_DIR=L2DIR)
    if r.returncode != 0:
        return False, "2L pcb.py:" + _tail(r)
    dd, why = _drc(L2BOARD, DRC2_JSON)
    if dd is None:
        return False, "2L " + why
    n = sum(len(dd.get(k, [])) for k in
            ("violations", "unconnected_items", "schematic_parity"))
    if n:
        first = next(v for k in ("violations", "unconnected_items",
                                 "schematic_parity") for v in dd.get(k, []))
        return False, f"2L drc:{n} ({first.get('type')})"
    for chk in RULE_CHECKS:
        r = _run([sys.executable, os.path.join(PROJECT, "verify", chk), L2BOARD],
                 PCB_LAYERS="2")
        if r.returncode != 0:
            return False, f"2L {chk[:-3]}:" + _tail(r)
    return True, "ok"


# --- passes ----------------------------------------------------------------

def collinear_pass(tracks, vias):
    """Remove interior vertices that lie on the straight line between their
    neighbours (or duplicate a neighbour). Copper is unchanged to within
    COLLINEAR_TOL, so this needs no per-step gate. Vertices that coincide with a
    via or a same-net junction (a tee/vertex shared by >=2 same-net vertices) are
    load-bearing and left alone -- COLLINEAR_TOL slack can nudge a tee endpoint
    off the merged chord and dangle it, so they are skipped exactly like the
    shortcut pass does."""
    per_net, vset = protected_coords(tracks, vias)
    removed = 0
    for t in tracks:
        net = t[0]
        pts = t[3]
        i = 1
        while i < len(pts) - 1:
            a, c, b = pts[i - 1], pts[i], pts[i + 1]
            cc = r3(c)
            if per_net[net][cc] >= 2 or cc in vset:
                i += 1
                continue
            drop = False
            if a == c or c == b:
                drop = True
            else:
                ab = d(a, b)
                if ab > 0:
                    cross = abs((b[0] - a[0]) * (c[1] - a[1])
                                - (b[1] - a[1]) * (c[0] - a[0]))
                    proj = ((c[0] - a[0]) * (b[0] - a[0])
                            + (c[1] - a[1]) * (b[1] - a[1])) / (ab * ab)
                    if cross / ab < COLLINEAR_TOL and 0 < proj < 1:
                        drop = True
            if drop:
                del pts[i]
                removed += 1
            else:
                i += 1
    return removed


def protected_coords(tracks, vias):
    """coord -> True for vertices that must not be deleted: a via, or a
    coordinate shared by >=2 same-net vertices (a junction/tee)."""
    from collections import Counter
    per_net = {}
    for net, _, _, pts in tracks:
        c = per_net.setdefault(net, Counter())
        for p in pts:
            c[r3(p)] += 1
    vset = {r3((x, y)) for _, x, y in vias}
    return per_net, vset


VIA_R = 0.3   # DEFAULT_VIA diameter 0.6 / 2
EPS = 1e-3    # geometric contact tolerance
SLACK = 1e-4  # do not reject chords sitting exactly at the DRC limit


def load_obstacles():
    """Static pre-screen context: pad bboxes from the rendered board (net
    names mapped back to circuit.py names), HV nets, fanout + keep-out rects.
    Pads/keep-outs never move during the sweep, so this loads once."""
    import pcbnew
    import pcb as pcbgen        # HV_NETS + exported-name alias map
    import pcb_layout as pl
    if not os.path.exists(BOARD):
        r = _run([sys.executable, os.path.join(HERE, "pcb.py")])
        if r.returncode != 0:
            raise SystemExit("straighten: cannot render board for pad extraction")
    rev = {e: c for c, e in pcbgen.build_net_maps()[2].items()}
    ox, oy = pl.BOARD["origin"]
    board = pcbnew.LoadBoard(BOARD)
    pads = []
    for fp in board.Footprints():
        for pad in fp.Pads():
            on_f = pad.IsOnLayer(pcbnew.F_Cu)
            on_b = pad.IsOnLayer(pcbnew.B_Cu)
            if not (on_f or on_b):
                continue
            bb = pad.GetBoundingBox()
            pads.append((rev.get(pad.GetNetname(), pad.GetNetname()),
                         on_f, on_b,
                         (bb.GetLeft() / 1e6 - ox, bb.GetTop() / 1e6 - oy,
                          bb.GetRight() / 1e6 - ox, bb.GetBottom() / 1e6 - oy)))
    return dict(
        pads=pads, hv=set(pcbgen.HV_NETS),
        fanout=next(k["rect"] for k in pl.KEEPOUTS if k["name"] == "fpc-fanout"),
        keepouts=[(k["layers"], k["rect"]) for k in pl.KEEPOUTS
                  if k.get("tracks", True)],
        size=pl.BOARD["size"], slot=_slot(pl))


def _slot(pl):
    """The island slot as (centreline segments, half width). The corner is
    taken square, outside the real arc, which only costs candidates."""
    sl = pl.SLOT
    corner = (sl["leg_x"], sl["leg_y"])
    return ([((sl["leg_x"], pl.SLOT_N_END), corner),
             (corner, (pl.SLOT_E_END, sl["leg_y"]))], sl["width"] / 2)


def _clr(net1, net2, obst, a, b):
    """DRC clearance between nets for a chord a-b: 0.3 for HV pairs, except
    inside the fpc-fanout area (actual rule 0.18; 0.2 used = conservative)."""
    if net1 in obst["hv"] or net2 in obst["hv"]:
        x1, y1, x2, y2 = obst["fanout"]
        if not (x1 <= min(a[0], b[0]) and max(a[0], b[0]) <= x2
                and y1 <= min(a[1], b[1]) and max(a[1], b[1]) <= y2):
            return 0.30
    return 0.20


# --- cost ------------------------------------------------------------------

def _turn(a, b, c):
    """Unsigned direction change at b, degrees."""
    t = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0])
                     - math.atan2(b[1] - a[1], b[0] - a[0]))
    return abs((t + 180) % 360 - 180)


def cost(pts):
    """What a move must lower: length plus a price for each corner, micro
    segment, acute turn and off-45 segment."""
    c = 0.0
    for i in range(len(pts) - 1):
        ln = d(pts[i], pts[i + 1])
        c += ln
        if ln < MICRO_LEN:
            c += MICRO_W
        else:
            ang = math.degrees(math.atan2(pts[i + 1][1] - pts[i][1],
                                          pts[i + 1][0] - pts[i][0])) % 45
            if min(ang, 45 - ang) > 0.6:
                c += SKEW_W
    for i in range(1, len(pts) - 1):
        t = _turn(pts[i - 1], pts[i], pts[i + 1])
        if t > 1:
            c += BEND_W
        if t > 91:
            c += ACUTE_W
    return c


def one_bend(a, b):
    """The shortest 45-degree paths from a to b, as lists of interior
    vertices: [[]] when a-b is already on the grid, else the two one-corner
    paths (diagonal first, straight first)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    ax, ay = abs(dx), abs(dy)
    if ax < 1e-6 or ay < 1e-6 or abs(ax - ay) < 1e-6:
        return [[]]
    m = min(ax, ay)
    sx, sy = math.copysign(m, dx), math.copysign(m, dy)
    # four decimals: pad centres sit on quarter-micron values, and a corner
    # rounded coarser than its end leaves the diagonal a hair off 45 degrees
    return [[(round(a[0] + sx, 4), round(a[1] + sy, 4))],
            [(round(b[0] - sx, 4), round(b[1] - sy, 4))]]


def _axis(a, b):
    """Unit direction of a-b when it is axis-aligned, else None."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dx) > 1e-6 and abs(dy) > 1e-6:
        return None
    ln = abs(dx) + abs(dy)
    return None if ln < 1e-6 else (dx / ln, dy / ln)


def _fit(t, stops):
    """Largest cut <= t that leaves each straight run CUT_LEFT long or
    uses it up exactly. `stops` are the run lengths on the two sides."""
    for _ in range(4):
        short = [s for s in stops if 1e-6 < s - t < CUT_LEFT]
        if not short:
            return t
        t = math.floor((min(short) - CUT_LEFT) / CUT_STEP) * CUT_STEP
    return 0.0


def corners(pts):
    """Corners a chamfer could grow on: (i, j, a, b, u_in, u_out, t_max).
    pts[i]..a is the straight run in, b..pts[j] the perpendicular run out; a
    and b are the chamfer's ends, or both the corner vertex of a square
    corner. A cut of size t replaces a..b by a diagonal from a - t*u_in to
    b + t*u_out."""
    out = []
    for i in range(len(pts) - 2):
        for n_mid in (1, 2):          # square corner, or an existing chamfer
            j = i + n_mid + 1
            if j >= len(pts):
                continue
            a, b = pts[i + 1], pts[j - 1]
            u_in, u_out = _axis(pts[i], a), _axis(b, pts[j])
            if not u_in or not u_out:
                continue
            if abs(u_in[0] * u_out[0] + u_in[1] * u_out[1]) > 1e-6:
                continue              # not perpendicular
            if n_mid == 2:
                # the chamfer must turn the way the two runs do
                want = (u_in[0] + u_out[0], u_in[1] + u_out[1])
                got = (b[0] - a[0], b[1] - a[1])
                if abs(want[0] * got[1] - want[1] * got[0]) > 1e-6 \
                        or want[0] * got[0] + want[1] * got[1] <= 0:
                    continue
            stops = (d(pts[i], a), d(b, pts[j]))
            if min(stops) >= CUT_MIN:
                out.append((i, j, a, b, u_in, u_out, stops))
    return out


def cut_mid(pts, i, j, a, b, u_in, u_out, t):
    """Interior vertices for a cut of size t at that corner."""
    A = (round(a[0] - t * u_in[0], 4), round(a[1] - t * u_in[1], 4))
    B = (round(b[0] + t * u_out[0], 4), round(b[1] + t * u_out[1], 4))
    return tuple(p for p, end in ((A, pts[i]), (B, pts[j])) if d(p, end) > 1e-6)


# --- pre-screen ------------------------------------------------------------

def _segs(path):
    return [(path[k], path[k + 1]) for k in range(len(path) - 1)]


def _touch(p, segs):
    return min(seg_pt_dist(p, a, b) for a, b in segs) < EPS


def prescreen(tracks, vias, obst, ti, i, j, mid):
    """Cheap geometric screen for replacing pts[i..j] of track ti by
    [pts[i]] + mid + [pts[j]]. Returns (ok, why)."""
    net, layer, w, pts = tracks[ti]
    old = _segs(pts[i:j + 1])
    new = _segs([pts[i]] + list(mid) + [pts[j]])
    # whatever same-net copper met the old path must meet the new one
    for tj, (n2, _l2, _w2, p2) in enumerate(tracks):
        if n2 != net or tj == ti:
            continue
        for p in (p2[0], p2[-1]):
            if _touch(p, old) and not _touch(p, new):
                return False, "tee"
    for n2, x, y in vias:
        if n2 == net and _touch((x, y), old) and not _touch((x, y), new):
            return False, "via-tee"
    for n2, on_f, on_b, rect in obst["pads"]:
        if n2 != net or not (on_f if layer == "F.Cu" else on_b):
            continue
        if min(seg_rect_dist(a, b, rect) for a, b in old) == 0.0 \
                and min(seg_rect_dist(a, b, rect) for a, b in new) > 0.0:
            return False, "own-pad"
    half = w / 2
    bw, bh = obst["size"]
    for a, b in new:
        bx1, by1 = min(a[0], b[0]) - 2.0, min(a[1], b[1]) - 2.0
        bx2, by2 = max(a[0], b[0]) + 2.0, max(a[1], b[1]) + 2.0
        for n2, l2, w2, p2 in tracks:
            if n2 == net or l2 != layer:
                continue
            need = half + w2 / 2 + _clr(net, n2, obst, a, b) - SLACK
            for k in range(len(p2) - 1):
                q1, q2 = p2[k], p2[k + 1]
                if max(q1[0], q2[0]) < bx1 or min(q1[0], q2[0]) > bx2 \
                        or max(q1[1], q2[1]) < by1 or min(q1[1], q2[1]) > by2:
                    continue
                if seg_seg_dist(a, b, q1, q2) < need:
                    return False, f"trk:{n2}"
        for n2, x, y in vias:
            if n2 == net or not (bx1 <= x <= bx2 and by1 <= y <= by2):
                continue
            if seg_pt_dist((x, y), a, b) < half + VIA_R \
                    + _clr(net, n2, obst, a, b) - SLACK:
                return False, f"via:{n2}"
        for n2, on_f, on_b, rect in obst["pads"]:
            if n2 == net or not (on_f if layer == "F.Cu" else on_b):
                continue
            if rect[2] < bx1 or rect[0] > bx2 or rect[3] < by1 or rect[1] > by2:
                continue
            if seg_rect_dist(a, b, rect) < half + _clr(net, n2, obst, a, b) - SLACK:
                return False, f"pad:{n2}"
        for layers, rect in obst["keepouts"]:
            if layer in layers and seg_rect_dist(a, b, rect) < half - SLACK:
                return False, "keepout"
        edge = min(a[0], b[0], a[1], b[1], bw - a[0], bw - b[0],
                   bh - a[1], bh - b[1])
        if edge < half + 0.3 - SLACK:
            return False, "edge"
        cuts, sw = obst["slot"]
        if min(seg_seg_dist(a, b, c, e) for c, e in cuts) < sw + half + 0.3 - SLACK:
            return False, "edge"
    return True, ""


def all_vias(vias):
    """Every via on the board as (net, x, y): signal vias and stitch vias,
    whichever file the target is."""
    import pcb_layout as pl
    import pcb_routes as pr
    out, seen = [], set()
    for n, x, y in list(vias) + [(e[0], e[1], e[2]) for e in pr.VIAS] \
            + [("GND", e[0], e[1]) for e in pl.STITCH]:
        if (n, r3((x, y))) not in seen:
            seen.add((n, r3((x, y))))
            out.append((n, x, y))
    return out


_REST = None       # the other file's polylines, read once: they never move


def all_tracks(tracks):
    """Target tracks first (index-aligned), then the rest of the board's
    copper, so the screen sees every polyline. The rest is fixed on the first
    call, while the target still matches its file: pcb_layout.TRACKS carries
    a copy of the routes as imported, and a stale copy of a lane that has
    since moved would stand in the screen as a phantom obstacle."""
    global _REST
    if _REST is None:
        import pcb_layout as pl
        import pcb_routes as pr
        seen = {(t[0], t[1], tuple(t[3])) for t in tracks}
        _REST = []
        for n, l, w, pts in list(pl.TRACKS) + list(pr.TRACKS):
            key = (n, l, tuple(tuple(p) for p in pts))
            if key not in seen:
                seen.add(key)
                _REST.append([n, l, w, [tuple(p) for p in pts]])
    return list(tracks) + _REST


def candidates(tracks, vias, blacklist, min_gain, obst, screened=None):
    """[(gain, ti, i, j, mid, centre)] for every span whose one-corner
    replacement lowers the polyline's cost and survives the pre-screen. Best
    gain first, at most one per track."""
    per_net, vset = protected_coords(tracks, vias)
    world = all_tracks(tracks)
    wvias = all_vias(vias)
    out = []
    for ti, (net, layer, _w, pts) in enumerate(tracks):
        if net in SKIP_NETS:
            continue
        base = cost(pts)
        best = None
        for i in range(len(pts) - 2):
            for j in range(i + 2, min(len(pts), i + MAX_SPAN + 1)):
                inner = pts[i + 1:j]
                if any(per_net[net][r3(p)] >= 2 or r3(p) in vset for p in inner):
                    break   # a load-bearing vertex ends every longer span too
                for mid in one_bend(pts[i], pts[j]):
                    if list(mid) == list(inner):
                        continue
                    key = (net, layer, r3(pts[i]), r3(pts[j]), tuple(mid))
                    if key in blacklist:
                        continue
                    gain = base - cost(pts[:i + 1] + list(mid) + pts[j:])
                    if gain < min_gain or (best and gain <= best[0]):
                        continue
                    ok, why = prescreen(world, wvias, obst, ti, i, j, mid)
                    if not ok:
                        if screened is not None:
                            k = why.split(":")[0]
                            screened[k] = screened.get(k, 0) + 1
                        continue
                    ctr = ((pts[i][0] + pts[j][0]) / 2, (pts[i][1] + pts[j][1]) / 2)
                    best = (gain, ti, i, j, tuple(mid), ctr)
        # grow a chamfer as far as the neighbours allow: the largest cut the
        # screen passes, found by bisection (a larger cut is assumed no easier)
        for i, j, a, b, u_in, u_out, stops in corners(pts):
            if any(per_net[net][r3(p)] >= 2 or r3(p) in vset
                   for p in pts[i + 1:j]):
                continue

            def ok(t):
                mid = cut_mid(pts, i, j, a, b, u_in, u_out, t)
                if (net, layer, r3(pts[i]), r3(pts[j]), mid) in blacklist:
                    return None
                return mid if prescreen(world, wvias, obst, ti, i, j, mid)[0] \
                    else None

            t = _fit(min(stops), stops)
            mid = ok(t) if t >= CUT_MIN else None
            if mid is None:
                lo, hi = 0.0, min(stops)
                while hi - lo > CUT_STEP:
                    m = (lo + hi) / 2
                    if ok(m) is not None:
                        lo = m
                    else:
                        hi = m
                t = _fit(math.floor(lo / CUT_STEP) * CUT_STEP, stops)
                mid = ok(t) if t >= CUT_MIN else None
                while mid is None and t >= 2 * CUT_MIN:   # gate said no: halve
                    t = _fit(math.floor(t / 2 / CUT_STEP) * CUT_STEP, stops)
                    mid = ok(t) if t >= CUT_MIN else None
            if mid is None:
                continue
            gain = base - cost(pts[:i + 1] + list(mid) + pts[j:])
            if gain < min_gain or (best and gain <= best[0]):
                continue
            ctr = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            best = (gain, ti, i, j, mid, ctr)
        if best:
            out.append(best)
    out.sort(reverse=True)
    return out


def apply_moves(tracks, picks):
    """Copy of tracks with each picked span replaced (one pick per track)."""
    by = {ti: (i, j, mid) for _, ti, i, j, mid, _ in picks}
    new = []
    for ti, (net, layer, width, pts) in enumerate(tracks):
        if ti in by:
            i, j, mid = by[ti]
            pts = pts[:i + 1] + list(mid) + pts[j:]
        new.append([net, layer, width, list(pts)])
    return new


def commit_and_gate(base, picks, vias):
    """Write base+picks, render, gate. Returns (ok, reason)."""
    write(apply_moves(base, picks), vias)
    return gate()


def _key(base, cand):
    _, ti, i, j, mid, _ = cand
    net, layer, _w, pts = base[ti]
    return (net, layer, r3(pts[i]), r3(pts[j]), tuple(mid))


def _reject(base, cand, reason, stats):
    stats["rejected"].append((base[cand[1]][0], cand[5], cand[0], reason))


def _sift(base, batch, vias, stats):
    """Bisect to isolate offenders; below INDIV_THRESH test members one by
    one. Returns candidates that each passed in a gated group. No cross-group
    guarantee: resolve() adds the single top-level union confirm."""
    ok, reason = commit_and_gate(base, batch, vias)
    stats["gates"] += 1
    if ok:
        return list(batch)
    if len(batch) == 1:
        _reject(base, batch[0], reason, stats)
        return []
    if len(batch) <= INDIV_THRESH:
        keep = []
        for c in batch:
            ok, reason = commit_and_gate(base, [c], vias)
            stats["gates"] += 1
            if ok:
                keep.append(c)
            else:
                _reject(base, c, reason, stats)
        return keep
    mid = len(batch) // 2
    return (_sift(base, batch[:mid], vias, stats)
            + _sift(base, batch[mid:], vias, stats))


def resolve(base, batch, vias, stats):
    """Subset of `batch` guaranteed to pass the gate as a whole."""
    keep = _sift(base, batch, vias, stats)
    if len(keep) == len(batch) or len(keep) < 2:
        return keep
    ok, _ = commit_and_gate(base, keep, vias)
    stats["gates"] += 1
    if ok:
        return keep
    acc = []   # rare cross-candidate interaction: rebuild greedily
    for c in keep:
        ok, _ = commit_and_gate(base, acc + [c], vias)
        stats["gates"] += 1
        if ok:
            acc.append(c)
    return acc


def build_batch(cands):
    """Greedy batch of candidates more than SEP apart (one per track by
    construction)."""
    batch = []
    for cand in cands:
        if all(d(cand[5], o[5]) > SEP for o in batch):
            batch.append(cand)
            if len(batch) >= BATCH_CAP:
                break
    return batch


# --- via slide (--vias) ----------------------------------------------------

VIA_DAM = 0.35 + 0.05   # mask dam to a pad's opening, plus the pad's own mask expansion
VIA_STEP = 0.05
VIA_MIN_GAIN = 0.3


def _along(pts, s):
    """Point at arc length s from pts[0], and the polyline cut there."""
    acc = 0.0
    for k in range(len(pts) - 1):
        ln = d(pts[k], pts[k + 1])
        if acc + ln >= s - 1e-9:
            t = (s - acc) / ln if ln else 0.0
            p = r3((pts[k][0] + t * (pts[k + 1][0] - pts[k][0]),
                    pts[k][1] + t * (pts[k + 1][1] - pts[k][1])))
            head = list(pts[:k + 1])
            if head[-1] != p:
                head.append(p)
            return p, head
        acc += ln
    return pts[-1], list(pts)


def via_ok(p, world, wvias, obst, self_xy):
    """Pre-screen a GND via at p: clear of other-net tracks on both layers,
    0.8 mm from other vias, the mask dam from every pad, keep-outs, and no
    nearer the board edge than 1.0 mm of copper."""
    for n2, _l2, w2, p2 in world:
        if n2 == "GND":
            continue
        need = VIA_R + w2 / 2 + (0.3 if n2 in obst["hv"] else 0.2) - SLACK
        for k in range(len(p2) - 1):
            if seg_pt_dist(p, p2[k], p2[k + 1]) < need:
                return False
    for n2, x, y in wvias:
        if r3((x, y)) == self_xy:
            continue
        if d(p, (x, y)) < 0.8 - SLACK:
            return False
    for _n2, _f, _b, rect in obst["pads"]:
        if seg_rect_dist(p, p, rect) < VIA_R + VIA_DAM - SLACK:
            return False
    for _layers, rect in obst["keepouts"]:
        if seg_rect_dist(p, p, rect) < VIA_R - SLACK:
            return False
    cuts, sw = obst["slot"]
    if min(seg_pt_dist(p, c, e) for c, e in cuts) < sw + VIA_R + 0.3:
        return False
    bw, bh = obst["size"]
    return min(p[0], p[1], bw - p[0], bh - p[1]) >= VIA_R + 1.0


def via_candidates(tracks, obst, blacklist):
    """[(gain, ti, old_xy, new_xy, new_pts)] for stitch vias that end exactly
    one authored GND stub whose other end sits in a GND pad, and that can sit
    nearer that pad."""
    import pcb_layout as pl
    import pcb_routes as pr
    stitch = [r3((e[0], e[1])) for e in pl.STITCH]
    world = all_tracks(tracks)
    wvias = all_vias([("GND", x, y) for x, y in stitch])
    variant = [r3(p) for t in getattr(pl, "TRACKS_2L", []) for p in t[3]] \
        + [r3(p) for t in pr.TRACKS if t[0] == "GND" for p in t[3]]
    out = []
    for v in stitch:
        if v in variant:
            continue    # variant-only or harvested copper also lands on it
        hits = [(ti, k) for ti, t in enumerate(tracks)
                for k, p in enumerate(t[3]) if r3(p) == v]
        if len(hits) != 1:
            continue
        ti, k = hits[0]
        pts = tracks[ti][3]
        if k not in (0, len(pts) - 1):
            continue
        run = list(pts) if k == len(pts) - 1 else list(reversed(pts))
        pad = [rect for n2, on_f, on_b, rect in obst["pads"] if n2 == "GND"
               and (on_f if tracks[ti][1] == "F.Cu" else on_b)
               and rect[0] <= run[0][0] <= rect[2]
               and rect[1] <= run[0][1] <= rect[3]]
        if not pad:
            continue
        total = sum(d(run[q], run[q + 1]) for q in range(len(run) - 1))
        s = VIA_STEP
        while s < total - VIA_MIN_GAIN:
            p, head = _along(run, s)
            if ("via", v, p) not in blacklist and via_ok(p, world, wvias, obst, v):
                new = head if k == len(pts) - 1 else list(reversed(head))
                out.append((total - s, ti, v, p, new))
                break
            s += VIA_STEP
    out.sort(reverse=True)
    return out


def write_via(tracks, ti, old_xy, new_xy, new_pts):
    """Move one STITCH via and its stub in pcb_layout.py, text-exact."""
    src = open(LAYOUT).read()
    old = tracks[ti][3]
    a = "[" + ", ".join(f"({x}, {y})" for x, y in old) + "]"
    b = "[" + ", ".join(f"({x}, {y})" for x, y in new_pts) + "]"
    va = f"({old_xy[0]}, {old_xy[1]}"
    vb = f"({new_xy[0]}, {new_xy[1]}"
    if src.count(a) != 1:
        return False
    # the STITCH entry and, when the 2-layer variant drops the via, its
    # STITCH_DROP_2L entry: both are the only places the bare pair opens a tuple
    spots = [m.start() for m in re.finditer(re.escape(va) + r"[,)]", src)]
    if not 1 <= len(spots) <= 2:
        return False
    src = src.replace(a, b)
    src = re.sub(re.escape(va) + r"([,)])", vb + r"\1", src)
    tmp = LAYOUT + ".tmp"
    open(tmp, "w").write(src)
    os.replace(tmp, LAYOUT)
    return True


def vias_main(dry):
    tracks, _ = load()
    obst = load_obstacles()
    blacklist = set()
    moved = gates = 0
    if dry:
        cands = via_candidates(tracks, obst, blacklist)
        print(f"straighten --vias --dry-run: {len(cands)} stitch vias could sit "
              f"nearer their pad")
        for gain, ti, v, p, _new in cands:
            print(f"  GND via {v} -> {p}  stub -{gain:.2f} mm")
        return
    while True:
        cands = via_candidates(tracks, obst, blacklist)
        if not cands:
            break
        gain, ti, v, p, new = cands[0]
        before = open(LAYOUT).read()
        ok = write_via(tracks, ti, v, p, new)
        reason = "not text-unique"
        if ok:
            ok, reason = gate()
            gates += 1
        if ok:
            moved += 1
            print(f"GND via {v} -> {p}  stub -{gain:.2f} mm", flush=True)
            tracks, _ = load()
        else:
            open(LAYOUT, "w").write(before)
            blacklist.add(("via", v, p))
            print(f"GND via {v} -> {p}  rejected: {reason}", flush=True)
    ok, reason = gate()
    print(f"\n=== straighten --vias summary ===\nmoved {moved} vias, "
          f"{gates} gate cycles; final gate: {reason}")
    if not ok:
        sys.exit(1)


# --- main ------------------------------------------------------------------

def main():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    global SEP, MIN_GAIN, MAX_SPAN, TARGET, FAST
    FAST = "--fast" in args
    if "--sep" in args:
        SEP = float(args[args.index("--sep") + 1])
    if "--min-gain" in args:
        MIN_GAIN = float(args[args.index("--min-gain") + 1])
    if "--span" in args:
        MAX_SPAN = int(args[args.index("--span") + 1])
    if "--vias" in args:
        TARGET = "layout"
        return vias_main(dry)
    if "--layout" in args:
        TARGET = "layout"

    tracks, vias = load()
    v0, l0 = nverts(tracks), length(tracks)
    c0 = sum(cost(t[3]) for t in tracks)

    coll = collinear_pass(tracks, vias)
    obst = load_obstacles()
    screened = {}
    cands = candidates(tracks, vias, set(), MIN_GAIN, obst, screened)

    if dry:
        print(f"straighten --dry-run  target={TARGET} sep={SEP} "
              f"min-gain={MIN_GAIN} span={MAX_SPAN}")
        print(f"  vertices: {v0}  track length: {l0:.1f}mm  cost: {c0:.1f}")
        print(f"  collinear merges available: {coll}")
        print(f"  re-route candidates (best per track): {len(cands)}  "
              f"cost gain (single pass) ~{sum(c[0] for c in cands):.2f}")
        print(f"  pre-screened out: {sum(screened.values())}  {screened}")
        for gain, ti, i, j, mid, ctr in cands[:40]:
            net, layer, _w, pts = tracks[ti]
            print(f"    {net:16} {layer} {r3(pts[i])}..{r3(pts[j])} "
                  f"{j - i - 1} -> {len(mid)} vertices, gain {gain:.2f}")
        print("  (dry run: nothing written, no DRC)")
        return

    # the collinear pass is free but still validated by the first gate
    baseline = open(target_file()).read()
    write(tracks, vias)
    ok, reason = gate()
    if not ok:
        # restore the pre-run file and re-render: never leave the tree in a
        # failed intermediate state
        open(target_file(), "w").write(baseline)
        _run([sys.executable, os.path.join(HERE, "pcb.py")])
        print(f"straighten: the board does not pass the gate as it stands "
              f"({reason}); restored, nothing changed")
        sys.exit(1)
    print(f"collinear pass: removed {coll} vertices, gate ok "
          f"({nverts(tracks)} verts, {length(tracks):.1f}mm)", flush=True)

    stats = {"gates": 1, "rejected": []}
    blacklist = set()
    accepted = 0
    it = 0
    while True:
        cands = candidates(tracks, vias, blacklist, MIN_GAIN, obst)
        if not cands:
            break
        batch = build_batch(cands)
        it += 1
        keep = resolve(tracks, batch, vias, stats)
        for c in batch:
            if c not in keep:
                blacklist.add(_key(tracks, c))
        tracks = apply_moves(tracks, keep)
        accepted += len(keep)
        print(f"iter {it:3d}: batch {len(batch):2d}  accepted {len(keep):2d}  "
              f"(total {accepted}, rejected {len(stats['rejected'])}, "
              f"gates {stats['gates']}, verts {nverts(tracks)})", flush=True)

    write(tracks, vias)
    ok, reason = gate()
    v1, l1 = nverts(tracks), length(tracks)
    c1 = sum(cost(t[3]) for t in tracks)
    print("\n=== straighten summary ===")
    print(f"vertices:     {v0} -> {v1}  ({coll} collinear, {accepted} re-routes)")
    print(f"track length: {l0:.2f} -> {l1:.2f} mm  (-{l0 - l1:.2f})")
    print(f"cost:         {c0:.2f} -> {c1:.2f}")
    print(f"candidates:   accepted {accepted}, rejected {len(stats['rejected'])}")
    print(f"gate cycles:  {stats['gates']};  final gate: {reason}")
    if stats["rejected"]:
        print("rejections (net @ centre, gain, reason):")
        for net, ctr, g, why in sorted(stats["rejected"], key=lambda x: -x[2])[:15]:
            print(f"  {net:14} @({ctr[0]:.2f},{ctr[1]:.2f})  {g:.2f}  {why}")
        if len(stats["rejected"]) > 15:
            print(f"  ... +{len(stats['rejected']) - 15} more")
    if not ok:
        print("WARNING: final gate not clean")
        sys.exit(1)


if __name__ == "__main__":
    main()
