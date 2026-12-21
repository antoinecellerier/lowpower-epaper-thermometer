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
             against each other, innermost first.
  slide      move one segment sideways along its two neighbours when that
             shortens the polyline: a bump or a U-detour flattens as far as
             the neighbouring copper allows.
  collinear  drop vertices that sit on the line between their neighbours.
  pack       (--pack) slide a straight run sideways, either way, as far as
             clearance allows (at most PACK_REACH), when the track gets no
             longer, gains no corner and no jog. The side and the move are
             chosen by the pour score below, not by a direction.
  hug        (--pack) re-lay a span of a lane as the parallel offset of a
             neighbouring lane at the minimum pitch, round the neighbour's
             corners, joined to the lane's own path by 45-degree connectors.
             It may add corners: the score prices them. The lanes behind
             follow as a group, each hugging the one before, so the room
             collects outside the last of them.
  join       (--join) merge two polylines that meet end to end with nothing
             else there, so the other moves can work across the cut.
  widen      (--widen) widen an F.Cu GND track as far as its neighbours and
             its pads allow, up to WIDEN_MAX, where that takes WIDEN_MIN off
             the pads' summed resistance to the battery terminal
             (verify/gnd_map.py on the 2-layer variant).
  via slide  (--vias) move a GND stitch via along its own stub towards the pad
             it grounds, as close as the pre-screen and the gate allow.
  via move   (--sigvias) move a signal via that carries two to four track
             arms on both layers (a track through it counts twice) to where
             they are shortest together, and re-lay the last segment or two
             of each arm, kept only if the pour score agrees.

    python3 generator/straighten.py [--layout | --vias | --sigvias | --pack |
                                     --join | --widen] [--dry-run] [--fast]
                                    [--min-gain MM] [--span N] [--retry]

Default target: pcb_routes.py's signal TRACKS. --layout: pcb_layout.py's GND
TRACKS. --vias: pcb_layout.py's STITCH vias and their stubs. --dry-run lists
candidates without rendering or writing. --fast gates on the 4-layer DRC and
check_pcb only (exploration; rerun without it before committing).

A move is a candidate when it lowers the polyline's cost:
length + BEND_W per corner + MICRO_W per segment under MICRO_LEN + ACUTE_W per
turn over 90 degrees + SKEW_W per off-45 segment. Ends never move; a vertex
that carries a via or a same-net tee stays.

Every pass is judged by one score, so passes cannot undo each other: the
board's total cost less POUR_W times the depth of the 2-layer variant's
B.Cu GND pour (generator/pour.py: room in the pour, each point counted up to
1 mm deep, so merging two narrow gaps into one wide one scores wherever the
room ends up). Before a planned move is kept, the model measures the whole
pour with it: the move must lower the score by the pass's minimum gain, and
must not add a piece to the pour or take its largest piece POUR_TOL below the
best of the run. A pack slide lowers
no cost, so its gain is all pour depth; a hug pays for its corners out of
it. Each accepted move lowers the score,
so the tidier ends without any rule about which way copper may move.

Gate (a candidate/batch is rejected on any of): pcb.py failure; drc_summary
--gate not clean; an unconnected item; schematic parity; check_pcb, via_rules,
track_rules or silk_rules failing; and the same on the 2-layer variant with zero DRC
items. The gate also reads
KiCad's own fill of the variant: its largest piece may not fall POUR_TOL
below the best of the run, nor its piece count grow. A checker that crashes
twice stops the run: it is no verdict on the move. A cycle is slow, so a pass
plans as many moves as it can before it gates: each move is pre-screened geometrically against the board with the
moves before it applied (clearance to other-net segments, vias and pad boxes,
keep-outs and the board edge; every same-net tee end, via or pad the old path
touched must still touch the new one), and the whole plan goes through one
gate cycle. When it fails, the move is named from where the report points, or
found by bisecting the plan's order. The screen only costs missed candidates;
the gate decides.

Rejected moves are kept in verify/tidy_rejected.json with the copper around
them, and skipped on later runs while that copper stands. One whose reason
starts with "2L" passed on the 4-layer board and failed only on the variant:
it is a candidate for re-laying the variant's own links (trace-tidy skill).
--retry ignores the file.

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

REJECTED = os.path.join(PROJECT, "verify", "tidy_rejected.json")
NEAR = 1.5         # mm: copper this close to a move is its context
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
SLIDE_MIN = 0.1    # smallest slide worth a gate cycle
PACK = False       # --pack: group parallel lanes instead of shortening
PACK_EDGE = 1.0    # mm: packing brings no copper nearer the edge than this
PACK_REACH = 3.0   # mm: the longest pack slide, and the widest gap a follower closes
PACK_OVERLAP = 0.5 # mm: a follower runs alongside its leader this far
POUR_W = 1.0       # score: one mm3 of pour depth is worth one mm of cost
POUR_TOL = 5.0     # mm2: how far the pour's largest piece may fall below the
                   # best seen since the run began; the model is off by up to 4
PACK_MIN_GAIN = 0.05  # pack slides must win this much pour depth (mm3)
PACK_STEP = 0.01   # pack slides are scanned outwards on this grid
PACK_CAP = 200     # most pack moves one plan holds: they lower no cost
# A refused pack slide is recorded with this path: it refuses every slide of
# that run, since a slightly shorter one nearly always fails the same way.
PACK_KEY = (("pack",),)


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


def _put(path, text):
    """Write a source file whole or not at all."""
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)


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
    _put(path, src)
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
RULE_CHECKS = ("check_pcb.py", "via_rules.py", "track_rules.py",
               "silk_rules.py")


class ToolCrash(SystemExit):
    """A checker died: that says nothing about the copper, so the run stops
    and records no refusal."""


def _run(cmd, **extra):
    # PYTHONDONTWRITEBYTECODE: this tool rewrites pcb_routes.py many times a
    # minute; a same-second same-size rewrite makes a stale __pycache__ entry
    # look valid and pcb.py then renders copper that is not on disk (phantom
    # DRC shorts). Disable bytecode caching for every child.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **extra)
    return subprocess.run(cmd, cwd=PROJECT, capture_output=True, text=True,
                          env=env)


def _check(cmd, **env):
    """_run for a rule check, run again once when it crashes instead of
    reporting."""
    for _try in range(2):
        r = _run(cmd, **env)
        if r.returncode in (0, 1) and "Traceback (most recent" not in r.stderr:
            return r
    raise ToolCrash(f"straighten: {os.path.basename(cmd[1])} crashed twice: "
                    f"{_tail(r)}")


def _drc(board, out):
    for _try in range(2):
        if os.path.exists(out):
            os.remove(out)      # never judge an earlier run's report
        r = _run(["kicad-cli", "pcb", "drc", "--severity-all",
                  "--schematic-parity", "--refill-zones", "--format", "json",
                  "-o", out, board])
        # 5 = violations found (judged from json)
        if r.returncode in (0, 5) and os.path.exists(out):
            return json.load(open(out)), ""
    raise ToolCrash(f"straighten: kicad-cli drc crashed twice "
                    f"({r.returncode}): {r.stderr.strip()[:200]}")


def _tail(r):
    return ((r.stdout + r.stderr).strip().splitlines() or ["?"])[-1][:90]


MARKS = []         # where the last failed gate pointed: (x, y, text)


def _mark_drc(dd, waived=WAIVED):
    import pcb_layout as pl
    ox, oy = pl.BOARD["origin"]
    for k in ("violations", "unconnected_items"):
        for v in dd.get(k, []):
            if k == "violations" and v.get("type") in waived:
                continue
            text = " ".join(i.get("description", "") for i in v.get("items", []))
            pos = [v["pos"]] if "pos" in v else []
            pos += [i["pos"] for i in v.get("items", []) if "pos" in i]
            for q in pos:
                MARKS.append((q["x"] - ox, q["y"] - oy, text))


def _mark_text(r):
    for line in (r.stdout + r.stderr).splitlines():
        for x, y in re.findall(r"\((-?\d+\.?\d*), (-?\d+\.?\d*)\)", line):
            MARKS.append((float(x), float(y), line))


GATE_OK = os.path.join(PROJECT, "out", "tidy", "gate_ok.json")


def _gate_inputs():
    """Hash of everything a gate reads: the generator, the checks, the
    project files and the mode. Board files are compared separately."""
    import hashlib
    h = hashlib.sha1(repr(FAST).encode())
    for sub in ("generator", "verify", "local.pretty"):
        top = os.path.join(PROJECT, sub)
        for name in sorted(os.listdir(top)):
            f = os.path.join(top, name)
            if os.path.isfile(f) and not name.endswith(".pyc") \
                    and not name.startswith("tidy_"):
                h.update(name.encode() + open(f, "rb").read())
    for name in ("thermometer-c6.kicad_pro", "thermometer-c6.kicad_sch",
                 "fp-lib-table", "sym-lib-table", "Makefile"):
        h.update(open(os.path.join(PROJECT, name), "rb").read())
    return h.hexdigest()


def _boards():
    import hashlib
    return [hashlib.sha1(open(f, "rb").read()).hexdigest()
            if os.path.exists(f) else None for f in (BOARD, L2BOARD)]


POUR_REF = []      # the variant's fill at the last passing gate of this run
_BEST = {}         # largest pour piece seen since the run began


def _best_largest(kind, value=None):
    """The biggest `largest` seen for kind ("kicad" or "model") since the run
    began, value included when given. generator/tidy.py names a file in
    TIDY_POUR_BEST that carries it from pass to pass, so POUR_TOL is spent
    once a run and not once a move."""
    path = os.environ.get("TIDY_POUR_BEST")
    if path and not _BEST and os.path.exists(path):
        _BEST.update(json.load(open(path)))
    if value is not None and value > _BEST.get(kind, 0.0):
        _BEST[kind] = value
        if path:
            _put(path, json.dumps(_BEST))
    return _BEST.get(kind, 0.0)


def _pour_guard():
    """(fill, None or why it is refused): the largest piece fell POUR_TOL
    below the best of the run, or there are more pieces than at the last
    passing gate. The first gate of a run sets the reference."""
    import pour
    area, islands, largest = pour.kicad_fill(L2BOARD)
    now = {"area": round(area, 3), "islands": islands,
           "largest": round(largest, 3)}
    if POUR_REF and now:
        ref = POUR_REF[-1]
        best = _best_largest("kicad")
        if now["largest"] < best - POUR_TOL:
            return now, (f"2L pour: largest piece {best:.1f} -> "
                         f"{now['largest']:.1f} mm2")
        if now["islands"] > ref["islands"]:
            return now, (f"2L pour: pieces {ref['islands']} -> "
                         f"{now['islands']}")
    _best_largest("kicad", now["largest"])
    return now, None


_PASSED = {}       # the copper sources' text at the last passing gate


def _keep_passed():
    for path in (ROUTES, LAYOUT):
        _PASSED[path] = open(path).read()


def gate():
    """gate_run() plus the pour guard, skipped when the sources and both
    rendered boards are exactly those of the last gate that passed: a pass
    that changed nothing costs no render."""
    key = _gate_inputs()
    try:
        last = json.load(open(GATE_OK))
        if last["inputs"] == key and last["boards"] == _boards():
            MARKS.clear()
            _keep_passed()
            if last.get("pour") and not POUR_REF:
                POUR_REF.append(last["pour"])
                _best_largest("kicad", last["pour"]["largest"])
            return True, "ok (unchanged since the last passing gate)"
    except (FileNotFoundError, ValueError, KeyError):
        pass
    ok, reason = gate_run()
    now = None
    if ok and not FAST:
        now, why = _pour_guard()
        if why:
            return False, why
        if now:
            POUR_REF.append(now)
    if ok:
        _keep_passed()
        os.makedirs(os.path.dirname(GATE_OK), exist_ok=True)
        json.dump({"inputs": key, "boards": _boards(), "pour": now},
                  open(GATE_OK, "w"))
    return ok, reason


def _chain(env, board, drc_json, check_args):
    """Render one variant, then run its DRC and rule checks side by side.
    Returns {"pcb": r} on a failed render, else the render, the DRC report
    and each check's result."""
    from concurrent.futures import ThreadPoolExecutor
    r = _run([sys.executable, os.path.join(HERE, "pcb.py")], **env)
    if r.returncode != 0:
        return {"pcb": r}
    checks = RULE_CHECKS[:1] if FAST else RULE_CHECKS
    with ThreadPoolExecutor(len(checks) + 1) as ex:
        drc = ex.submit(_drc, board, drc_json)
        res = {c: ex.submit(_check, [sys.executable,
                                   os.path.join(PROJECT, "verify", c),
                                   *check_args], **env) for c in checks}
        out = {"pcb": r, "drc": drc.result()}
        out.update({c: f.result() for c, f in res.items()})
    return out


def gate_run():
    """Render + DRC + rule checks on the 4-layer board and on the 2-layer
    variant, the two variants and each one's DRC and checks in parallel.
    Returns (ok, reason) for the first failure in the fixed order (4-layer
    render, DRC, checks, then the same on the variant), so the verdict and
    its reason do not depend on which process finished first; a failure
    leaves its positions in MARKS."""
    from concurrent.futures import ThreadPoolExecutor
    MARKS.clear()
    if not FAST:
        # the variant reads these; copy them before either render starts
        os.makedirs(L2DIR, exist_ok=True)
        for name in ("thermometer-c6.kicad_pro", "thermometer-c6.kicad_sch"):
            with open(os.path.join(PROJECT, name), "rb") as f:
                open(os.path.join(L2DIR, name), "wb").write(f.read())
    with ThreadPoolExecutor(2) as ex:
        four = ex.submit(_chain, {}, BOARD, DRC_JSON, [])
        two = None if FAST else ex.submit(
            _chain, {"PCB_LAYERS": "2", "PCB_OUT_DIR": L2DIR}, L2BOARD,
            DRC2_JSON, [L2BOARD])
        four = four.result()
        two = two.result() if two else None

    r = four["pcb"]
    if r.returncode != 0:
        return False, "pcb.py:" + _tail(r)
    dd, why = four["drc"]
    if dd is None:
        return False, why
    r = _run([sys.executable, os.path.join(PROJECT, "verify", "drc_summary.py"),
              "--gate"])
    if r.returncode != 0:
        h = {}
        for v in dd.get("violations", []):
            if v.get("type") not in WAIVED:
                h[v["type"]] = h.get(v["type"], 0) + 1
        _mark_drc(dd)
        return False, "viol:" + ",".join(f"{k}x{n}" for k, n in h.items())
    # A finished board has no unconnected item, so any is a regression,
    # GND included: a pad under a no-fill keep-out has no pour to fall back on.
    nunc = len(dd.get("unconnected_items", []))
    if nunc:
        _mark_drc(dd)
        return False, f"unconnected:{nunc}"
    if dd.get("schematic_parity"):
        return False, f"parity:{len(dd['schematic_parity'])}"
    for chk in (RULE_CHECKS[:1] if FAST else RULE_CHECKS):
        r = four[chk]
        if r.returncode != 0:
            _mark_text(r)
            return False, f"{chk[:-3]}:" + _tail(r)
    if FAST:
        return True, "ok (fast: 4-layer DRC and check_pcb only)"
    r = two["pcb"]
    if r.returncode != 0:
        return False, "2L pcb.py:" + _tail(r)
    dd, why = two["drc"]
    if dd is None:
        return False, "2L " + why
    n = sum(len(dd.get(k, [])) for k in
            ("violations", "unconnected_items", "schematic_parity"))
    if n:
        first = next(v for k in ("violations", "unconnected_items",
                                 "schematic_parity") for v in dd.get(k, []))
        _mark_drc(dd, waived=())
        return False, f"2L drc:{n} ({first.get('type')})"
    for chk in RULE_CHECKS:
        r = two[chk]
        if r.returncode != 0:
            _mark_text(r)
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
    pads, circ = [], {}
    for fp in board.Footprints():
        for pad in fp.Pads():
            on_f = pad.IsOnLayer(pcbnew.F_Cu)
            on_b = pad.IsOnLayer(pcbnew.B_Cu)
            if not (on_f or on_b):
                continue
            bb = pad.GetBoundingBox()
            rect = (bb.GetLeft() / 1e6 - ox, bb.GetTop() / 1e6 - oy,
                    bb.GetRight() / 1e6 - ox, bb.GetBottom() / 1e6 - oy)
            pads.append((rev.get(pad.GetNetname(), pad.GetNetname()),
                         on_f, on_b, rect))
            # a round pad is screened as a circle: its bounding box would
            # refuse a diagonal that passes the box's empty corner
            lay = pcbnew.F_Cu if on_f else pcbnew.B_Cu
            sz = pad.GetSize(lay)
            if pad.GetShape(lay) == pcbnew.PAD_SHAPE_CIRCLE or (
                    pad.GetShape(lay) == pcbnew.PAD_SHAPE_OVAL
                    and sz.x == sz.y):
                c = pad.GetPosition()
                circ[rect] = (c.x / 1e6 - ox, c.y / 1e6 - oy, sz.x / 2e6)
    sys.path.insert(0, os.path.join(PROJECT, "verify"))
    import via_rules
    global silk_rules
    import silk_rules
    bodies = []
    for ref in via_rules.METAL_BODIES:
        fp = board.FindFootprintByReference(ref)
        if fp is not None:
            x1, y1, x2, y2 = via_rules.body_rect(fp)[0]
            bodies.append((x1 / 1e6 - ox, y1 / 1e6 - oy,
                           x2 / 1e6 - ox, y2 / 1e6 - oy))
    return dict(
        pads=pads, circ=circ, hv=set(pcbgen.HV_NETS), bodies=bodies,
        silk=silk_rules.texts(board),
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
        # crossing an own-net via without ending on it: DRC's
        # track_not_centered_on_via
        if n2 == net and not _touch((x, y), old) and \
                min(seg_pt_dist((x, y), a, b) for a, b in new) < VIA_R:
            return False, "via-cross"
        # a corner on an own-net via sits on its centre: an end near the
        # centre but off it is track_not_centered_on_via too
        if n2 == net and any(EPS < d(m, (x, y)) < VIA_R for m in mid):
            return False, "via-offcentre"
    for n2, on_f, on_b, rect in obst["pads"]:
        if n2 != net or not (on_f if layer == "F.Cu" else on_b):
            continue
        if min(seg_rect_dist(a, b, rect) for a, b in old) == 0.0 \
                and min(seg_rect_dist(a, b, rect) for a, b in new) > 0.0:
            return False, "own-pad"
        # a round pad (a bench pad) keeps its track through the centre: the
        # corners of its box are bare board
        c = obst["circ"].get(rect)
        if c and _touch(c[:2], old) and not _touch(c[:2], new):
            return False, "own-pad"
    return clear(tracks, vias, obst, net, layer, w, new)


def clear(tracks, vias, obst, net, layer, w, new):
    """Clearance of new segments of `net` on `layer` to other-net tracks,
    vias and pads, the keep-outs, the board edge and the island slot."""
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
            c = obst["circ"].get(rect)
            gap = seg_rect_dist(a, b, rect) if c is None else \
                seg_pt_dist(c[:2], a, b) - c[2]
            if gap < half + _clr(net, n2, obst, a, b) - SLACK:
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
    whichever file the target is, and the 2-layer variant's own stitch vias,
    which the gate checks too."""
    import pcb_layout as pl
    import pcb_routes as pr
    out, seen = [], set()
    for n, x, y in list(vias) + [(e[0], e[1], e[2]) for e in pr.VIAS] \
            + [("GND", e[0], e[1]) for e in pl.STITCH] \
            + [("GND", e[0], e[1]) for e in getattr(pl, "STITCH_2L", [])]:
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
    since moved would stand in the screen as a phantom obstacle. The
    2-layer variant's own links are in the rest: the gate checks the variant
    too, and a move that only collides there would cost a gate cycle."""
    global _REST
    if _REST is None:
        import pcb_layout as pl
        import pcb_routes as pr
        seen = {(t[0], t[1], tuple(t[3])) for t in tracks}
        _REST = []
        for n, l, w, pts in list(pl.TRACKS) + list(pr.TRACKS) \
                + list(getattr(pl, "TRACKS_2L", [])):
            key = (n, l, tuple(tuple(p) for p in pts))
            if key not in seen:
                seen.add(key)
                _REST.append([n, l, w, [tuple(p) for p in pts]])
    return list(tracks) + _REST


def _line_x(p, u, q, v):
    """Intersection of the line through p along u with the one through q
    along v, or None when they are parallel."""
    den = u[0] * v[1] - u[1] * v[0]
    if abs(den) < 1e-9:
        return None
    t = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den
    return (round(p[0] + t * u[0], 4), round(p[1] + t * u[1], 4))


def slides(pts):
    """Segments that can move sideways: (k, stops_neg, stops_pos, mid_at).
    pts[k]..pts[k+1] slides along its normal; mid_at(s) gives the interior
    vertices replacing pts[k]..pts[k+1] for a signed slide s. The stops are
    the slides at which a neighbouring segment, or the segment itself, is
    used up."""
    out = []
    for k in range(1, len(pts) - 2):
        a, b = pts[k], pts[k + 1]
        ln = d(a, b)
        if ln < 1e-6:
            continue
        u = ((b[0] - a[0]) / ln, (b[1] - a[1]) / ln)
        n = (-u[1], u[0])
        up = (a[0] - pts[k - 1][0], a[1] - pts[k - 1][1])
        un = (pts[k + 2][0] - b[0], pts[k + 2][1] - b[1])
        lp, lnx = math.hypot(*up), math.hypot(*un)
        if lp < 1e-6 or lnx < 1e-6:
            continue
        up, un = (up[0] / lp, up[1] / lp), (un[0] / lnx, un[1] / lnx)
        cp = up[0] * n[0] + up[1] * n[1]     # how fast each neighbour is
        cn = un[0] * n[0] + un[1] * n[1]     # consumed per mm of slide
        if abs(cp) < 1e-6 or abs(cn) < 1e-6:
            continue                         # a neighbour runs parallel

        def mid_at(s, k=k, a=a, b=b, u=u, n=n, up=up, un=un):
            q = (a[0] + s * n[0], a[1] + s * n[1])
            A = _line_x(pts[k - 1], up, q, u)
            B = _line_x(pts[k + 2], un, q, u)
            return tuple(p for p, end in ((A, pts[k - 1]), (B, pts[k + 2]))
                         if d(p, end) > 1e-6) if d(A, B) > 1e-6 else (A,)

        # sliding by s moves a back along the previous segment when s*cp < 0
        lim = {+1: [], -1: []}
        for sign in (+1, -1):
            if sign * cp < 0:
                lim[sign].append(lp * abs(cp))
            if sign * cn > 0:
                lim[sign].append(lnx * abs(cn))
            # the segment itself shrinks to nothing where its ends meet
            shrink = sign * (1 / cn * (un[0] * u[0] + un[1] * u[1])
                             - 1 / cp * (up[0] * u[0] + up[1] * u[1]))
            if shrink < -1e-9:
                lim[sign].append(ln / -shrink)
        out.append((k, tuple(lim[-1]), tuple(lim[+1]), mid_at))
    return out


JOG = 0.45   # verify/tidy_survey.py: a sideways step this small is a jog


def _jogs(pts):
    """Jogs in one polyline, by tidy_survey's test: a segment under 1.2 mm
    between two runs of 0.8 mm or more that are parallel and offset
    sideways by JOG or less."""
    n = 0
    for q in range(1, len(pts) - 2):
        pa, a, c, pc = pts[q - 1], pts[q], pts[q + 1], pts[q + 2]
        if not 0.05 < d(a, c) < 1.2 or d(pa, a) < 0.8 or d(c, pc) < 0.8:
            continue
        u = ((a[0] - pa[0]) / d(pa, a), (a[1] - pa[1]) / d(pa, a))
        v = ((pc[0] - c[0]) / d(c, pc), (pc[1] - c[1]) / d(c, pc))
        if abs(u[0] * v[1] - u[1] * v[0]) > 0.02 or u[0] * v[0] + u[1] * v[1] < 0:
            continue
        off = abs((c[0] - a[0]) * -u[1] + (c[1] - a[1]) * u[0])
        if 0.01 < off <= JOG:
            n += 1
    return n


def _edge_gap(segs, half, size):
    """Copper-to-edge distance of the nearest segment end."""
    return min(min(p[0], p[1], size[0] - p[0], size[1] - p[1])
               for s in segs for p in s) - half


def _pack_scan(ti, world, wvias, obst, k, mid_at, top, sign):
    """Slide segment k of world[ti] by sign * t, scanning t up from zero to
    top and stopping at the first size the screen refuses, so a run never
    hops over a via or a pad to a clear spot beyond it. Returns the farthest
    (t, mid) that keeps the track's cost and jog count and leaves no stub,
    or (0, None)."""
    net, layer, w, pts = world[ti]
    size = obst["size"]
    base, jogs0 = cost(pts), _jogs(pts)
    floor = min(PACK_EDGE, _edge_gap([(pts[k], pts[k + 1])], w / 2, size))
    t, mid, nt = 0.0, None, 0.0
    while nt + PACK_STEP <= top + 1e-9:
        nt = round(nt + PACK_STEP, 4)
        m = mid_at(sign * nt)
        if cost(pts[:k] + list(m) + pts[k + 2:]) > base + 2e-4:
            break
        if _edge_gap([(p, p) for p in m], w / 2, size) < floor - 1e-6:
            break
        if not prescreen(world, wvias, obst, ti, k - 1, k + 2, m)[0]:
            break
        # the neighbours it shortens keep CUT_LEFT or vanish: a stub
        # between two corners is a jog
        new = [pts[k - 1], *m, pts[k + 2]]
        if all(d(new[q], new[q + 1]) >= CUT_LEFT - 1e-6
               for q in (0, len(new) - 2)) and \
                _jogs(pts[:k] + list(m) + pts[k + 2:]) <= jogs0:
            t, mid = nt, m
    return (t, mid) if mid is not None and t >= SLIDE_MIN else (0.0, None)


def _movable(world, ti, k, per_net, vset, blacklist):
    net, layer, _w, pts = world[ti]
    return not any(per_net[net][r3(p)] >= 2 or r3(p) in vset
                   for p in pts[k:k + 2]) and \
        (net, layer, r3(pts[k - 1]), r3(pts[k + 2]), PACK_KEY) not in blacklist


def _followers(ti, ntarget, world, k, sign):
    """Runs behind segment k of world[ti] (on the side it slides away from):
    (offset behind, tj, kj) for each slidable segment of another target
    track on its layer that runs parallel to it, alongside it for
    PACK_OVERLAP or more, nearest first, each within PACK_REACH of the one
    before."""
    net, layer, _w, pts = world[ti]
    a, b = pts[k], pts[k + 1]
    ln = d(a, b)
    u = ((b[0] - a[0]) / ln, (b[1] - a[1]) / ln)
    v = (-u[1] * sign, u[0] * sign)
    found = []
    for tj in range(ntarget):
        n2, l2, _w2, p2 = world[tj]
        if tj == ti or l2 != layer or n2 in SKIP_NETS:
            continue
        for kj in range(1, len(p2) - 2):
            q1, q2 = p2[kj], p2[kj + 1]
            lq = d(q1, q2)
            if lq < PACK_OVERLAP or abs(u[0] * (q2[1] - q1[1])
                                        - u[1] * (q2[0] - q1[0])) > 1e-6 * lq:
                continue
            off = -((q1[0] - a[0]) * v[0] + (q1[1] - a[1]) * v[1])
            if off <= 1e-6:
                continue
            t1 = (q1[0] - a[0]) * u[0] + (q1[1] - a[1]) * u[1]
            t2 = (q2[0] - a[0]) * u[0] + (q2[1] - a[1]) * u[1]
            if min(max(t1, t2), ln) - max(min(t1, t2), 0.0) >= PACK_OVERLAP:
                found.append((off, tj, kj))
    found.sort()
    chain, last = [], 0.0
    for off, tj, kj in found:
        if off - last > PACK_REACH:
            break
        if any(c[1] == tj for c in chain):
            continue
        chain.append((off, tj, kj))
        last = off
    return chain


# --- hug: re-lay a lane as the parallel offset of its neighbour -------------

HUG_REACH = 5.0    # mm: the longest connector, and how far a hug runs on past a leader's corner
HUG_GRID = 0.01    # mm: hugged lines are rounded outwards to this grid
HUG_AREA = 0.25    # mm2: a hug moves at least this much room towards its leader
HUG_CHAIN = 12     # most lanes one group hug moves
HUG_NEXT = 1.0     # mm: the next lane of a group has copper this near the last one's span
_D8 = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))


def _dir8(a, b):
    """Grid direction of a-b as a pair from _D8, or None off the grid."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    m = max(abs(dx), abs(dy))
    if m < 1e-6:
        return None
    ang = math.degrees(math.atan2(dy, dx)) % 45
    if min(ang, 45 - ang) > 0.6:
        return None
    return (round(dx / m), round(dy / m))


def _tidy(path):
    """path without repeated points and without vertices on the straight
    line between their neighbours."""
    out = []
    for p in path:
        if out and d(out[-1], p) < 1e-6:
            continue
        while len(out) >= 2:
            a, b = out[-2], out[-1]
            cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
            dot = (b[0] - a[0]) * (p[0] - b[0]) + (b[1] - a[1]) * (p[1] - b[1])
            if abs(cross) < COLLINEAR_TOL * d(a, p) and dot > 0:
                out.pop()
            else:
                break
        out.append(p)
    return out


def _sharp(pts, free=()):
    """Turns of more than 45 degrees, but for those on a vertex of free:
    a track leaves a via or a tee any way."""
    return sum(1 for q in range(1, len(pts) - 1)
               if r3(pts[q]) not in free
               and _turn(pts[q - 1], pts[q], pts[q + 1]) > 46)


def _hug_lines(lead, side, pitch):
    """The centre line of a lane hugging polyline `lead` on `side` (+1 left
    of its direction, -1 right), one line per leader segment at
    pitch(a, b), rounded outwards to HUG_GRID:
    [(m, c, u, start, length, g)] with the line m.x = c, its direction as
    a unit vector u and a grid pair g, and the run between its corners with
    the lines before and after.
    None when a leader segment is off the grid or two lines never meet."""
    raw = []
    for a, b in _segs(lead):
        g = _dir8(a, b)
        if g is None:
            if d(a, b) < 1e-6:
                continue
            return None
        m = (-g[1] * side, g[0] * side)
        nm = math.hypot(*m)
        c = m[0] * a[0] + m[1] * a[1] + pitch(a, b) * nm
        c = math.ceil(c / HUG_GRID - 1e-6) * HUG_GRID
        if raw and raw[-1][0] == m:
            if abs(raw[-1][1] - c) > 1e-9:
                return None
            continue
        raw.append((m, c, (g[0] / nm, g[1] / nm), g))
    if not raw:
        return None

    def foot(p, m, c):
        k = (c - m[0] * p[0] - m[1] * p[1]) / (m[0] ** 2 + m[1] ** 2)
        return (round(p[0] + k * m[0], 4), round(p[1] + k * m[1], 4))

    vs = [foot(lead[0], *raw[0][:2])]
    for (m1, c1, *_), (m2, c2, *_) in zip(raw, raw[1:]):
        det = m1[0] * m2[1] - m1[1] * m2[0]
        if abs(det) < 1e-9:
            return None
        vs.append((round((c1 * m2[1] - c2 * m1[1]) / det, 4),
                   round((m1[0] * c2 - m2[0] * c1) / det, 4)))
    vs.append(foot(lead[-1], *raw[-1][:2]))
    return [(m, c, u, vs[k],
             (vs[k + 1][0] - vs[k][0]) * u[0] + (vs[k + 1][1] - vs[k][1]) * u[1],
             g) for k, (m, c, u, g) in enumerate(raw)]


def _hug_rays(p, run, prev, free):
    """Connectors that may leave p: (start, direction, corner before it,
    longest). `run` is the direction and length of the track's own segment
    from p, kept as far as it goes and HUG_REACH on; prev the direction the
    track arrives by. An ordinary vertex may also turn 45 degrees off prev;
    a free one (a track end, a via, a tee) may leave any way, by one leg or
    by a first leg of CUT_LEFT and a second 45 degrees off it."""
    rays = [(p, run[0], (), run[1] + HUG_REACH)]
    if free:
        dirs = [e for e in _D8 if prev is None
                or e[0] * prev[0] + e[1] * prev[1] >= 0]
    else:
        k8 = _D8.index(prev)
        dirs = [_D8[(k8 + 1) % 8], _D8[k8 - 1]]
    for e in dirs:
        if e != run[0]:
            rays.append((p, e, (), HUG_REACH))
        if free:
            # a diagonal first leg is rounded up to the grid
            n = CUT_LEFT if 0 in e else \
                math.ceil(CUT_LEFT / math.sqrt(2) / HUG_GRID) * HUG_GRID
            q = (round(p[0] + n * e[0], 4), round(p[1] + n * e[1], 4))
            k8 = _D8.index(e)
            rays += [(q, _D8[(k8 + 1) % 8], (q,), HUG_REACH),
                     (q, _D8[k8 - 1], (q,), HUG_REACH)]
    return rays


def _hug_hits(rays, lines):
    """Where each connector meets a hugged line: (k, s, x, pre) with x the
    point, on line k at s mm past its start, pre the connector's corner."""
    out = []
    for start, e, pre, top in rays:
        ne = math.hypot(*e)
        for k, (m, c, u, v0, ln, _g) in enumerate(lines):
            den = (m[0] * e[0] + m[1] * e[1]) / ne
            if abs(den) < 1e-9 or ln < CUT_LEFT:
                continue
            t = (c - m[0] * start[0] - m[1] * start[1]) / den
            if not (CUT_LEFT if pre else -1e-6) <= t <= top:
                continue
            x = (round(start[0] + t * e[0] / ne, 4),
                 round(start[1] + t * e[1] / ne, 4))
            s = (x[0] - v0[0]) * u[0] + (x[1] - v0[1]) * u[1]
            if -HUG_REACH <= s <= ln + HUG_REACH:
                out.append((k, s, x, pre))
    return out


def _hug_local(ti, zone, world, wvias, obst):
    """The screen's inputs cut down to what lies in zone, world[ti] first:
    the many connectors of one lane are screened against these."""
    layer = world[ti][1]
    return ([world[ti]] + [t for k, t in enumerate(world) if k != ti
                           and t[1] == layer and _hit(_box(t[3]), zone)],
            [v for v in wvias if _hit(_box([v[1:]]), zone)],
            dict(obst, pads=[p for p in obst["pads"] if _hit(p[3], zone)]))


def _hugs(ti, leader, side, world, wvias, per_net, vset, obst, blacklist):
    """Ways to re-lay a span of world[ti] alongside the polyline `leader`
    (net, layer, width, points) on `side` of it:
    [(rank, i, j, mid, forward)], best first, screened only against the
    copper near the leader. The new span leaves pts[i], meets the hugged
    line, follows it (round the leader's corners) and returns to pts[j].
    Ends and the vertices of tees and vias stay; no turn over 45 degrees
    that was not there, no stub under CUT_LEFT between corners, no new jog,
    nothing nearer the edge than PACK_EDGE or than the span was. rank is the
    area the span moves towards the leader less the cost it adds: it orders
    candidates for the screen and the pour score, which decide.
    A leader segment that ends on a via is hugged twice: at the track's
    pitch, for a lane that stops short of the via, and at the via's, for one
    that passes it; a step between the two would be a jog."""
    net, layer, w, pts = world[ti]
    n2, _l2, w2, lead = leader
    zone = _box(lead, HUG_REACH + 1.0)
    if not any(_hit(_box([p]), zone) for p in pts):
        return []
    local = _hug_local(ti, _box(lead, HUG_REACH + 3.5), world, wvias, obst)
    on_via = {r3((x, y)) for n, x, y in wvias if n == n2}
    found = {}
    for via in ((False, True) if any(r3(p) in on_via for p in lead)
                else (False,)):
        lines = _hug_lines(lead, side, lambda a, b: w / 2 + _clr(
            net, n2, obst, a, b) + (VIA_R if via and (
                r3(a) in on_via or r3(b) in on_via) else w2 / 2))
        if lines:
            _hugs_on(lines, side, zone, leader, local, per_net, vset,
                     blacklist, found)
    return sorted((v for v in found.values() if v), reverse=True)


def _hugs_on(lines, side, zone, leader, local, per_net, vset, blacklist,
             found):
    """_hugs for one set of hugged lines, into found."""
    ltracks, lvias, lobst = local
    net, layer, w, pts = ltracks[0]
    size = lobst["size"]
    last = len(pts) - 1
    base = _tidy(pts)
    old_segs = {(r3(a), r3(b)) for a, b in _segs(base)}
    fixed = [per_net[net][r3(p)] >= 2 or r3(p) in vset for p in pts]
    held = {r3(p) for p, f in zip(pts, fixed) if f}
    cost0, jogs0, sharp0 = cost(pts), _jogs(base), _sharp(base, held)
    near = [q for q, p in enumerate(pts) if _hit(_box([p]), zone)]

    passed = {}
    bare = dict(lobst, pads=[], keepouts=[])

    def off(p, hits):
        """hits whose connector is clear of the leader, the first test of
        many: most connectors cross it."""
        return [h for h in hits if clear([leader], [], bare, net, layer, w,
                                         _segs([p, *h[3], h[2]]))[0]]

    def ok(p, h):
        """Whether the screen passes the connector from p of hit h."""
        key = (p, h[2], h[3])
        if key not in passed:
            passed[key] = clear(ltracks, lvias, lobst, net, layer, w,
                                _segs([p, *h[3], h[2]]))[0]
        return passed[key]

    ins, outs = {}, {}
    for q in near:
        p = pts[q]
        prev = _dir8(pts[q - 1], p) if q else None
        nxt = _dir8(p, pts[q + 1]) if q < last else None
        back = prev and (-prev[0], -prev[1])
        ahead = nxt and (-nxt[0], -nxt[1])
        free = fixed[q] or q in (0, last)
        if nxt and (prev or not q):
            ins[q] = off(p, _hug_hits(_hug_rays(
                p, (nxt, d(p, pts[q + 1])), prev, free), lines))
        if back and (ahead or q == last):
            outs[q] = off(p, _hug_hits(_hug_rays(
                p, (back, d(p, pts[q - 1])), ahead, free), lines))
    # connectors that leave the hugged line at one of its corners, 45
    # degrees outwards, and meet the track where they cross it
    for k, (m, _c, u, v0, ln, g) in enumerate(lines):
        if ln < CUT_LEFT:
            continue
        v1 = (round(v0[0] + ln * u[0], 4), round(v0[1] + ln * u[1], 4))
        for v, s, e in ((v0, 0.0, (m[0] - g[0], m[1] - g[1])),
                        (v1, ln, (m[0] + g[0], m[1] + g[1]))):
            ne = math.hypot(*e)
            e = (e[0] / ne, e[1] / ne)
            for q in near:
                for a, b, hits, at in ((pts[q], pts[q + 1], ins, q),
                                       (pts[q - 1], pts[q], outs, q)) \
                        if 0 < q < last else \
                        ((pts[0], pts[1], ins, 0),) if not q else \
                        ((pts[q - 1], pts[q], outs, q),):
                    r = _line_x(v, e, a, (b[0] - a[0], b[1] - a[1]))
                    if r is None or seg_pt_dist(r, a, b) > 1e-4 or not \
                            CUT_LEFT <= (r[0] - v[0]) * e[0] \
                            + (r[1] - v[1]) * e[1] <= HUG_REACH:
                        continue
                    h = (k, s, v, () if d(r, pts[at]) < 1e-4 else (r,))
                    hits.setdefault(at, []).extend(off(pts[at], [h]))
    for i in sorted(ins):
        for j in range(i + 1, last + 1):
            if j > i + 1 and fixed[j - 1]:
                break
            floor = min(PACK_EDGE, _edge_gap(_segs(pts[i:j + 1]), w / 2, size))
            for k1, s1, x1, pre1 in ins[i]:
                for k2, s2, x2, pre2 in outs.get(j, ()):
                    if k1 == k2:
                        mid, fwd = [x1, x2], s2 > s1
                    elif k1 < k2:
                        if s1 > lines[k1][4] + 1e-6 or s2 < -1e-6 or any(
                                ln[4] < CUT_LEFT for ln in lines[k1 + 1:k2]):
                            continue
                        mid = [x1] + [ln[3] for ln in lines[k1 + 1:k2 + 1]] + [x2]
                        fwd = True
                    else:
                        if s1 < -1e-6 or s2 > lines[k2][4] + 1e-6 or any(
                                ln[4] < CUT_LEFT for ln in lines[k2 + 1:k1]):
                            continue
                        mid = [x1] + [ln[3] for ln in
                                      lines[k1:k2:-1]] + [x2]
                        fwd = False
                    span = _tidy([pts[i], *pre1, *mid, *pre2[::-1], pts[j]])
                    mid = tuple(span[1:-1])
                    if d(span[0], pts[i]) > 1e-6 or d(span[-1], pts[j]) > 1e-6 \
                            or list(mid) == pts[i + 1:j]:
                        continue
                    key = (i, j, mid)
                    if key in found or (net, layer, r3(pts[i]), r3(pts[j]),
                                        mid) in blacklist:
                        continue
                    found[key] = None
                    full = _tidy(pts[:i + 1] + list(mid) + pts[j:])
                    news = [(a, b) for a, b in _segs(full)
                            if (r3(a), r3(b)) not in old_segs]
                    if not news or any(_dir8(a, b) is None
                                       or d(a, b) < CUT_LEFT - 1e-6
                                       for a, b in news):
                        continue
                    if _sharp(full, held) > sharp0 or _jogs(full) > jogs0:
                        continue
                    if _edge_gap(news, w / 2, size) < floor - 1e-6:
                        continue
                    loop = [pts[i]] + list(mid) + pts[j:i:-1]
                    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in
                               zip(loop, loop[1:] + loop[:1])) / 2
                    toward = area * side * (1 if fwd else -1)
                    if toward < HUG_AREA:
                        continue
                    # the new copper does not cross the rest of its track
                    if any(seg_seg_dist(a, b, c, e) < EPS
                           for a, b in news for c, e in _segs(full)
                           if d(a, c) > EPS and d(a, e) > EPS
                           and d(b, c) > EPS and d(b, e) > EPS):
                        continue
                    if not (ok(pts[i], (k1, s1, x1, pre1))
                            and ok(pts[j], (k2, s2, x2, pre2))
                            and prescreen(ltracks, lvias, lobst, 0, i, j,
                                          mid)[0]):
                        continue
                    found[key] = (toward + cost0 - cost(pts[:i + 1] + list(mid)
                                                        + pts[j:]),
                                  i, j, mid, fwd)


def _hug_near(segs, pad, world, pool, skip):
    """Tracks of `pool` on B.Cu, not in skip, with copper within pad of
    one of segs."""
    boxes = [_box(sg, pad) for sg in segs]
    return [tj for tj in pool if tj not in skip and world[tj][1] == "B.Cu"
            and any(_hit(_box(s2), bx) and seg_seg_dist(*sg, *s2) <= pad
                    for s2 in _segs(world[tj][3])
                    for sg, bx in zip(segs, boxes))]


def _hug_pick(ti, lead, side, world, wvias, obst, per_net, vset, blacklist):
    """The best hug of world[ti] on polyline `lead` that the screen passes
    against the whole board: (rank, i, j, mid, forward), or None."""
    for got in _hugs(ti, lead, side, world, wvias, per_net, vset, obst,
                     blacklist):
        if prescreen(world, wvias, obst, ti, *got[1:4])[0]:
            return got
    return None


def hug_options(ti, ntarget, world, wvias, obst, per_net, vset, blacklist):
    """Hug moves that start with track ti: chains of (tj, i, j, mid), the
    first on ti. Alone, a lane re-laid against its neighbour leaves its old
    room behind it as a strip the pour drops; so the lane behind it hugs the
    span it moved, and the next that one, and the room collects behind the
    last. A chain's prefixes are moves too."""
    net, layer, _w, pts = world[ti]
    chains, seen = [], set()
    for tl in _hug_near(_segs(pts), PACK_REACH, world, range(len(world)),
                        {ti}):
        if world[tl][0] in ("GND", net):
            continue
        for side in (1, -1):
            got = _hug_pick(ti, world[tl], side, world, wvias, obst, per_net,
                            vset, blacklist)
            if not got or got[1:4] in seen:
                continue
            seen.add(got[1:4])
            trial = list(world)
            moves, used = [(ti,) + got[1:4]], {ti, tl}
            s = side if got[4] else -side
            while True:
                tk, i, j, mid = moves[-1]
                n2, l2, w2, p2 = trial[tk]
                span = p2[max(i - 1, 0):i + 1] + list(mid) + p2[j:j + 2]
                around = _segs(p2[i:j + 1]) + _segs([p2[i], *mid, p2[j]])
                trial[tk] = [n2, l2, w2, p2[:i + 1] + list(mid) + p2[j:]]
                if len(moves) >= HUG_CHAIN:
                    break
                best = None
                for tj in _hug_near(around, HUG_NEXT, trial, range(ntarget),
                                    used):
                    if trial[tj][0] in SKIP_NETS or trial[tj][0] == n2:
                        continue
                    got = _hug_pick(tj, [n2, l2, w2, span], s, trial, wvias,
                                    obst, per_net, vset, blacklist)
                    if got and not (best and got[0] <= best[0]):
                        best = got + (tj,)
                if best is None:
                    break
                moves.append((best[5],) + best[1:4])
                used.add(best[5])
                s = s if best[4] else -s
            chains.append(moves)
    return chains


def pack_for(ti, tracks, world, wvias, obst, per_net, vset, blacklist,
             min_gain):
    """The pack move on track ti that wins most score: (gain, ti, i, j,
    mid, centre, more), or None; more holds the followers' moves as
    (tj, i, j, mid). Each run is slid both ways as far as _pack_scan
    allows. Alone, it leaves its old room behind it as a strip, often an
    island the pour drops; so the lanes behind it follow, nearest first, each
    as far towards it as the screen allows, and the room collects behind the
    last of them. The run alone and the run with its followers are both
    candidates; the pour score picks. So are the hugs of hug_options,
    which come back with "hug" as an eighth field."""
    net, layer, _w, pts = tracks[ti]
    if net in SKIP_NETS or layer != "B.Cu" or not _pour_ready():
        return None
    best = None
    floor = max(min_gain, PACK_MIN_GAIN)
    for k, stops_neg, stops_pos, mid_at in slides(pts):
        if not _movable(world, ti, k, per_net, vset, blacklist):
            continue
        a, b = pts[k], pts[k + 1]
        for sign in (-1, 1):
            top = min(min(stops_pos if sign > 0 else stops_neg, default=0.0),
                      PACK_REACH)
            t, mid = _pack_scan(ti, world, wvias, obst, k, mid_at, top, sign)
            if mid is None:
                continue
            moves = [(ti, k, mid)]
            trial = list(world)
            trial[ti] = [net, layer, _w, pts[:k] + list(mid) + pts[k + 2:]]
            options = [list(moves)]
            for _off, tj, kj in _followers(ti, len(tracks), world, k, sign):
                if not _movable(trial, tj, kj, per_net, vset, blacklist):
                    break
                entry = next((e for e in slides(trial[tj][3]) if e[0] == kj),
                             None)
                if entry is None:
                    break
                _k, sn, sp, mat = entry
                tt = min(min(sp if sign > 0 else sn, default=0.0), PACK_REACH)
                tf, midf = _pack_scan(tj, trial, wvias, obst, kj, mat, tt, sign)
                if midf is None:
                    break
                n2, l2, w2, p2 = trial[tj]
                trial[tj] = [n2, l2, w2, p2[:kj] + list(midf) + p2[kj + 2:]]
                moves.append((tj, kj, midf))
            if len(moves) > 1:
                options.append(moves)
            for opt in options:
                after = list(world)
                olds, news, dcost, wmax = [], [], 0.0, 0.0
                for tj, kj, m in opt:
                    p2 = world[tj][3]
                    q2 = p2[:kj] + list(m) + p2[kj + 2:]
                    after[tj] = [world[tj][0], world[tj][1], world[tj][2], q2]
                    dcost += cost(p2) - cost(q2)
                    olds += p2[kj - 1:kj + 3]
                    news += [p2[kj - 1], *m, p2[kj + 2]]
                    wmax = max(wmax, world[tj][2])
                import pour
                box = _box(olds + news, pour.DEPTH_CAP + 1.0 + wmax)
                gain = dcost + POUR_W * (pour.depth_window(after, wvias, box)
                                         - pour.depth_window(world, wvias, box))
                if gain >= floor and not (best and gain <= best[0]):
                    best = (gain, ti, k - 1, k + 2, tuple(mid),
                            ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2),
                            tuple((tj, kj - 1, kj + 2, tuple(m))
                                  for tj, kj, m in opt[1:]))
    import pour

    def score(opt):
        after = list(world)
        seen, dcost, wmax = [], 0.0, 0.0
        for tj, i, j, m in opt:
            n2, l2, w2, p2 = world[tj]
            q2 = p2[:i + 1] + list(m) + p2[j:]
            after[tj] = [n2, l2, w2, q2]
            dcost += cost(p2) - cost(q2)
            seen += p2[i:j + 1] + list(m)
            wmax = max(wmax, w2)
        box = _box(seen, pour.DEPTH_CAP + 1.0 + wmax)
        return dcost + POUR_W * (pour.depth_window(after, wvias, box)
                                 - pour.depth_window(world, wvias, box))

    for chain in hug_options(ti, len(tracks), world, wvias, obst, per_net,
                             vset, blacklist):
        # the whole chain, then shorter ones while dropping its last lane
        # scores more, and the lane alone
        n, top = len(chain), None
        while n:
            gain = score(chain[:n])
            if top and gain <= top[0]:
                break
            top = (gain, n)
            n -= 1
        if n > 1:
            top = max(top, (score(chain[:1]), 1))
        gain, n = top
        if gain >= floor and not (best and gain <= best[0]):
            _tj, i, j, m = chain[0]
            bx = _box(pts[i:j + 1])
            best = (gain, ti, i, j, tuple(m),
                    ((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2),
                    tuple(chain[1:n]), "hug")
    return best


def best_for(ti, tracks, world, wvias, obst, per_net, vset, blacklist,
             min_gain, screened=None):
    """The move on track ti that lowers its cost most and survives the
    pre-screen: (gain, ti, i, j, mid, centre), or None."""
    if PACK:
        return pack_for(ti, tracks, world, wvias, obst, per_net, vset,
                        blacklist, min_gain)
    net, layer, _w, pts = tracks[ti]
    if net in SKIP_NETS:
        return None
    base = cost(pts)
    best = None

    def fixed(inner):
        return any(per_net[net][r3(p)] >= 2 or r3(p) in vset for p in inner)

    def black(i, j, mid):
        return (net, layer, r3(pts[i]), r3(pts[j]), tuple(mid)) in blacklist

    for i in range(len(pts) - 2):
        for j in range(i + 2, min(len(pts), i + MAX_SPAN + 1)):
            inner = pts[i + 1:j]
            if fixed(inner):
                break   # a load-bearing vertex ends every longer span too
            for mid in one_bend(pts[i], pts[j]):
                if list(mid) == list(inner) or black(i, j, mid):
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

    def largest(i, j, mid_at, top, fit):
        """Largest size <= top the screen passes, found by bisection (a
        larger one is assumed no easier); halved while the gate has refused
        it. Returns (mid, gain) or None."""
        def fits(t):
            return prescreen(world, wvias, obst, ti, i, j, mid_at(t))[0]

        def ok(t):
            mid = mid_at(t)
            return mid if fits(t) and not black(i, j, mid) else None

        # the largest size the screen passes, by bisection
        t = fit(top)
        if t < CUT_MIN or not fits(t):
            lo, hi = 0.0, top
            while hi - lo > CUT_STEP:
                m = (lo + hi) / 2
                if fits(m):
                    lo = m
                else:
                    hi = m
            t = fit(math.floor(lo / CUT_STEP) * CUT_STEP)
        mid = ok(t) if t >= CUT_MIN else None
        # halved while the screen or the gate refuses it; a refused size is
        # never retried a hair smaller
        while mid is None and t >= 2 * CUT_MIN:
            t = fit(math.floor(t / 2 / CUT_STEP) * CUT_STEP)
            mid = ok(t) if t >= CUT_MIN else None
        if mid is None:
            return None
        return mid, base - cost(pts[:i + 1] + list(mid) + pts[j:])

    for i, j, a, b, u_in, u_out, stops in corners(pts):
        if fixed(pts[i + 1:j]):
            continue
        got = largest(i, j,
                      lambda t: cut_mid(pts, i, j, a, b, u_in, u_out, t),
                      min(stops), lambda t: _fit(t, stops))
        if got and got[1] >= min_gain and not (best and got[1] <= best[0]):
            best = (got[1], ti, i, j, got[0],
                    ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))

    for k, stops_neg, stops_pos, mid_at in slides(pts):
        if fixed(pts[k:k + 2]):
            continue
        for sign, stops in ((+1, stops_pos), (-1, stops_neg)):
            top = min(stops, default=0.0)
            if top < SLIDE_MIN:
                continue
            # a slide is worth trying only in the direction that shortens
            probe = mid_at(sign * SLIDE_MIN)
            if base - cost(pts[:k] + list(probe) + pts[k + 2:]) <= 0:
                continue
            got = largest(k - 1, k + 2, lambda t: mid_at(sign * t), top,
                          lambda t: _fit(t, stops))
            if got and got[1] >= min_gain and not (best and got[1] <= best[0]):
                best = (got[1], ti, k - 1, k + 2, got[0],
                        ((pts[k][0] + pts[k + 1][0]) / 2,
                         (pts[k][1] + pts[k + 1][1]) / 2))
    return best


def _box(pts, pad=0.0):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def _hit(b1, b2):
    return b1[0] <= b2[2] and b2[0] <= b1[2] and b1[1] <= b2[3] and b2[1] <= b1[3]


_POUR = []        # [ready?], decided once a run


def _pour_ready():
    """Whether the pour model can run: it reads pads and outline from the
    rendered 2-layer board."""
    if not _POUR:
        ok = not FAST and os.path.exists(L2BOARD)
        if ok:
            try:
                import pour
                pour.fixed()
            except Exception as e:          # noqa: BLE001 - report, go on
                print(f"pour model unavailable ({e}): moves are scored "
                      f"by cost alone", flush=True)
                ok = False
        _POUR.append(ok)
    return _POUR[0]


def _pour_measure(work, vias):
    import pour
    return pour.measure(all_tracks(work), all_vias(vias))


def _pour_verdict(m0, m1, dcost, min_gain):
    """None when the move is worth keeping by the score, else why not."""
    best = _best_largest("model", m0["largest"])
    if m1["largest"] < best - POUR_TOL:
        return f"pour largest {best:.1f}->{m1['largest']:.1f}"
    if m1["islands"] > m0["islands"]:
        return f"pour pieces {m0['islands']}->{m1['islands']}"
    if dcost + POUR_W * (m1["depth"] - m0["depth"]) < min_gain:
        return "score"
    return None


JOBS = min(16, os.cpu_count() or 1)   # processes that look for pack moves
_FORK = []         # best_for's arguments, for the forked workers


def _best_forked(ti):
    return best_for(ti, *_FORK[0])


def plan(tracks, vias, blacklist, min_gain, obst, screened=None, cap=None,
         refused=None):
    """Greedy plan: the best move on the board, applied to a working copy,
    then the best move on that, until none is left. Each move is screened
    against the copy, so lanes nested round a bend close up in one plan, and
    a move on B.Cu is kept only if the pour model scores it (_pour_verdict);
    one it refuses is skipped for the rest of the plan, and counted in
    refused by reason.
    Returns the moves in order as (gain, ti, i, j, mid, centre, key,
    (old, new), kind), kind "hug" for a hug and its followers."""
    work = [[n, l, w, list(pts)] for n, l, w, pts in tracks]
    wvias = all_vias(vias)
    picks, best = [], {}
    blacklist = set(blacklist)
    pm = _pour_measure(work, vias) if _pour_ready() else None
    floor = max(min_gain, PACK_MIN_GAIN) if PACK else min_gain
    stale = set(range(len(work)))
    while cap is None or len(picks) < cap:
        per_net, vset = protected_coords(work, vias)
        world = all_tracks(work)
        if PACK and len(stale) > 1 and JOBS > 1 and _pour_ready():
            # hug candidates are slow to find and independent per track
            import multiprocessing
            _FORK[:] = [(work, world, wvias, obst, per_net, vset, blacklist,
                         min_gain)]
            order = sorted(stale)
            with multiprocessing.get_context("fork").Pool(JOBS) as pool:
                best.update(zip(order, pool.map(_best_forked, order,
                                                chunksize=1)))
        else:
            for ti in stale:
                best[ti] = best_for(ti, work, world, wvias, obst, per_net,
                                    vset, blacklist, min_gain,
                                    screened if not picks else None)
        stale = set()
        top = max((c for c in best.values() if c), default=None)
        if top is None:
            break
        gain, ti, i, j, mid, ctr, *more = top
        kind = more[1] if len(more) > 1 else None
        more = more[0] if more else ()
        moves = [(ti, i, j, tuple(mid))] + list(more)
        net, layer, _w, pts = work[ti]
        lead = (net, layer, r3(pts[i]), r3(pts[j]), tuple(mid))
        trial = [list(t) for t in work]
        for tj, i2, j2, m2 in moves:
            p2 = trial[tj][3]
            trial[tj] = trial[tj][:3] + [p2[:i2 + 1] + list(m2) + p2[j2:]]
        if pm is not None and layer == "B.Cu":
            m1 = _pour_measure(trial, vias)
            dcost = sum(cost(work[tj][3]) - cost(trial[tj][3])
                        for tj in {mv[0] for mv in moves})
            why = _pour_verdict(pm, m1, dcost, floor)
            if why:
                blacklist.add(lead[:4] + (PACK_KEY,)
                              if PACK and kind != "hug" else lead)
                if refused is not None:
                    tag = why.rsplit(" ", 1)[0]
                    refused[tag] = refused.get(tag, 0) + 1
                stale = {ti}
                continue
            pm = m1
        zone = None
        for n, (tj, i2, j2, m2) in enumerate(moves):
            p2 = work[tj][3]
            key = (work[tj][0], work[tj][1], r3(p2[i2]), r3(p2[j2]), tuple(m2))
            old = list(p2[i2:j2 + 1])
            new = [p2[i2]] + list(m2) + [p2[j2]]
            picks.append((gain if n == 0 else 0.0, tj, i2, j2, tuple(m2),
                          ctr, key, (old, new), kind))
            work[tj][3] = p2[:i2 + 1] + list(m2) + p2[j2:]
            b2 = _box(old + new, 3.0)
            zone = b2 if zone is None else (min(zone[0], b2[0]),
                                            min(zone[1], b2[1]),
                                            max(zone[2], b2[2]),
                                            max(zone[3], b2[3]))
        # every track with copper near the moves, before or after, may now
        # have a different best move
        stale = {t for t, (_n, lay, _w2, p) in enumerate(work)
                 if lay == layer and _hit(_box(p), zone)}
        stale |= {mv[0] for mv in moves}
        # a cached group move holds vertex indices into its followers too
        stale |= {t for t, c in best.items() if c and len(c) > 6
                  and any(mv[0] in stale for mv in c[6])}
    return picks, work


def apply_moves(tracks, picks):
    """Copy of tracks with the planned moves applied in order."""
    new = [[n, l, w, list(pts)] for n, l, w, pts in tracks]
    for _g, ti, i, j, mid, *_ in picks:
        pts = new[ti][3]
        new[ti][3] = pts[:i + 1] + list(mid) + pts[j:]
    return new


def commit_and_gate(base, picks, vias, stats):
    """Write base+picks, render, gate. Returns (ok, reason)."""
    write(apply_moves(base, picks), vias)
    stats["gates"] += 1
    return gate()


def blame(picks):
    """Index of the planned move the failed gate points at, or None when the
    report names no single one. A mark counts for a move when it lies within
    NEAR of the move's new copper; several moves of one track near the same
    marks are one corner worked twice, and the last of them is blamed."""
    hit = set()
    for x, y, text in MARKS:
        near = [k for k, p in enumerate(picks)
                if min(seg_pt_dist((x, y), a, b) for a, b in _segs(p[7][1]))
                <= NEAR]
        named = [k for k in near if f"[{picks[k][6][0]}]" in text
                 or f" {picks[k][6][0]} " in text]
        hit.update(named or near)
    if not hit:
        return None
    if len({picks[k][1] for k in hit}) == 1:
        return max(hit)
    return None


def culprit(base, picks, vias, stats):
    """(index of the move to refuse, reason, longest prefix known to pass).
    Bisects the plan's order: a prefix of a plan is itself a plan."""
    lo, hi, why = 0, len(picks), ""     # prefix(lo) passes, prefix(hi) fails
    while hi - lo > 1:
        m = (lo + hi) // 2
        ok, reason = commit_and_gate(base, picks[:m], vias, stats)
        if ok:
            lo = m
        else:
            hi, why = m, reason
    return hi - 1, why, lo


# --- rejections kept between runs -------------------------------------------

def _context(key, world, wvias):
    """Hash of the other copper within NEAR of a move's new path: the move
    is worth another try once this changes."""
    import hashlib
    net, layer, a, b, mid = key
    if mid == PACK_KEY:      # a refused pack slide: the run between a and b
        mid = ()
    box = _box([a, *mid, b], NEAR)
    near = sorted((n, tuple(map(r3, (p, q))))
                  for n, lay, _w, pts in world if lay == layer and n != net
                  for p, q in _segs(pts) if _hit(_box([p, q]), box))
    nv = sorted((n, r3((x, y))) for n, x, y in wvias
                if n != net and _hit(_box([(x, y)]), box))
    import pcb_layout as pl
    two = repr((pl.TRACKS_2L, pl.STITCH_2L, pl.STITCH_DROP_2L))
    return hashlib.sha1(repr((near, nv, two)).encode()).hexdigest()[:12]


def _via_context(v, world, wvias):
    """Hash of the other copper within NEAR of via v, on every layer: a
    refused via is worth another try once this changes."""
    import hashlib
    import pcb_layout as pl
    box = _box([v], NEAR)
    near = sorted((n, lay, tuple(map(r3, (p, q))))
                  for n, lay, _w, pts in world
                  for p, q in _segs(pts) if _hit(_box([p, q]), box)
                  and r3(p) != v and r3(q) != v)
    nv = sorted((n, r3((x, y))) for n, x, y in wvias
                if r3((x, y)) != v and _hit(_box([(x, y)]), box))
    two = repr((pl.TRACKS_2L, pl.STITCH_2L, pl.STITCH_DROP_2L))
    return hashlib.sha1(repr((near, nv, two)).encode()).hexdigest()[:12]


def _via_refusals(target, world, wvias):
    """(the vias whose recorded refusal still stands, the other rows)."""
    try:
        rows = json.load(open(REJECTED))
    except FileNotFoundError:
        return set(), []
    live, other = set(), []
    for row in rows:
        if row["target"] != target:
            other.append(row)
        elif row["context"] == _via_context(tuple(row["from"]), world, wvias):
            live.add(tuple(row["from"]))
    return live, other


def _save_via_refusals(target, other, refused, world, wvias):
    """Record each refused via with the copper around it as left."""
    save_rejected(other + [
        {"target": target, "net": net, "layer": "", "from": list(v),
         "to": list(x), "path": [], "gain": round(g, 2), "reason": why,
         "context": _via_context(v, world, wvias)}
        for v, (net, x, g, why) in sorted(refused.items())])


def load_rejected(world, wvias):
    """Keys of the recorded rejections whose surroundings still stand."""
    try:
        rows = json.load(open(REJECTED))
    except FileNotFoundError:
        return set(), []
    live, keep = set(), []
    for r in rows:
        key = (r["net"], r["layer"], tuple(r["from"]), tuple(r["to"]),
               tuple(tuple(p) for p in r["path"]))
        if r["target"] != TARGET or r["target"] in ("sigvias", "vias"):
            keep.append(r)
        elif _context(key, world, wvias) == r["context"]:
            live.add(key)
            keep.append(r)
    return live, keep


def save_rejected(rows):
    rows = sorted(rows, key=lambda r: (r["target"], r["net"], r["from"]))
    with open(REJECTED, "w") as f:
        f.write("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")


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


def via_ok(p, world, wvias, obst, self_xy, net="GND"):
    """Pre-screen a via of `net` at p: clear of other-net tracks on both
    layers, 0.8 mm from other vias, the mask dam from every pad, keep-outs,
    metal part bodies (via_rules rule b), and no nearer the board edge than
    1.0 mm of copper, and clear of silkscreen text (silk_rules)."""
    bw, bh = obst["size"]
    if min(p[0], p[1], bw - p[0], bh - p[1]) < VIA_R + 1.0:
        return False
    for _n2, _f, _b, (x1, y1, x2, y2) in obst["pads"]:
        if math.hypot(max(x1 - p[0], 0, p[0] - x2),
                      max(y1 - p[1], 0, p[1] - y2)) < VIA_R + VIA_DAM - SLACK:
            return False
    if silk_rules.gap(obst["silk"], p) < silk_rules.MIN_GAP:
        return False
    for n2, _l2, w2, p2 in world:
        if n2 == net:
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
    for _layers, rect in obst["keepouts"]:
        if seg_rect_dist(p, p, rect) < VIA_R - SLACK:
            return False
    for rect in obst.get("bodies", ()):
        if seg_rect_dist(p, p, rect) < VIA_R:
            return False
    cuts, sw = obst["slot"]
    if min(seg_pt_dist(p, c, e) for c, e in cuts) < sw + VIA_R + 0.3:
        return False
    return True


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
        if v in blacklist:
            continue    # refused once: a step further along fails alike
        total = sum(d(run[q], run[q + 1]) for q in range(len(run) - 1))
        s = VIA_STEP
        while s < total - VIA_MIN_GAIN:
            p, head = _along(run, s)
            if via_ok(p, world, wvias, obst, v):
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
    _put(LAYOUT, src)
    return True


def _stitch_world(tracks):
    import pcb_layout as pl
    stitch = [r3((e[0], e[1])) for e in pl.STITCH]
    return all_tracks(tracks), all_vias([("GND", x, y) for x, y in stitch])


def vias_main(dry):
    tracks, _ = load()
    obst = load_obstacles()
    blacklist, other = _via_refusals("vias", *_stitch_world(tracks))
    refused = {}
    moved = gates = 0
    if dry:
        cands = via_candidates(tracks, obst, blacklist)
        print(f"straighten --vias --dry-run: {len(cands)} stitch vias could sit "
              f"nearer their pad")
        for gain, ti, v, p, _new in cands:
            print(f"  GND via {v} -> {p}  stub -{gain:.2f} mm")
        return
    ok, reason = gate()     # also the reference the moves are held to
    if not ok:
        sys.exit(f"straighten: the board does not pass the gate as it stands "
                 f"({reason}); nothing changed")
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
            _put(LAYOUT, before)
            blacklist.add(v)
            refused[v] = ("GND", p, gain, reason)
            print(f"GND via {v} -> {p}  rejected: {reason}", flush=True)
    ok, reason = gate()
    _save_via_refusals("vias", other, refused, *_stitch_world(tracks))
    print(f"\n=== straighten --vias summary ===\nmoved {moved} vias, "
          f"{gates} gate cycles; final gate: {reason}")
    if not ok:
        sys.exit(1)


# --- signal via move (--sigvias) ---------------------------------------------

GRID = ((1, 0), (0, 1), (1, 1), (1, -1))


def _sigvia_sites(anchors, v):
    """Places worth trying for a via whose arms start at the given anchor
    vertices: where 45-degree lines through two anchors meet (both of those
    arms stay single segments), and steps along each arm's present last
    segment."""
    out = set()
    for ia, a in enumerate(anchors):
        for b in anchors[ia + 1:]:
            for da in GRID:
                for db in GRID:
                    x = _line_x(a, da, b, db)
                    if x and d(x, a) > 0.2 and d(x, b) > 0.2:
                        out.add((round(x[0], 4), round(x[1], 4)))
    for end in anchors:
        # steps of 0.05 mm on the longer axis keep the via on round numbers
        dx, dy = end[0] - v[0], end[1] - v[1]
        m = max(abs(dx), abs(dy))
        k = 1
        while k * VIA_STEP < m - 0.2:
            out.add((round(v[0] + k * VIA_STEP * dx / m, 4),
                     round(v[1] + k * VIA_STEP * dy / m, 4)))
            k += 1
    out = {(round(x, 2), round(y, 2)) for x, y in out}
    return sorted(x for x in out if d(x, v) > 0.02)


SIGVIA_ARMS = 4    # most track arms a moved signal via may carry


def _arms(tracks, world, net, v):
    """The track arms meeting via v: (ti, run) with run a target polyline's
    stretch oriented to end on the via; a track through the via gives two.
    None when copper outside the target meets it."""
    arms = []
    for ti, (n, _l, _w, pts) in enumerate(world):
        if n != net:
            continue
        for k, p in enumerate(pts):
            if r3(p) != v:
                continue
            if ti >= len(tracks):
                return None
            if k > 0:
                arms.append((ti, list(pts[:k + 1])))
            if k < len(pts) - 1:
                arms.append((ti, list(reversed(pts[k:]))))
    return arms


def _rejoin(pts, v, runs):
    """Polyline pts with its arms at via v replaced by runs (each ending on
    the new via site), in the order _arms gave them."""
    k = next(k for k, p in enumerate(pts) if r3(p) == v)
    if 0 < k < len(pts) - 1:
        head, tail = runs
        return head + list(reversed(tail))[1:]
    return runs[0] if k > 0 else list(reversed(runs[0]))


def sigvia_candidates(tracks, vias, obst, blacklist):
    """[(gain, net, v, x, [(ti, new_pts), ...])], best first: for each signal
    via that sits in no pad and carries two to SIGVIA_ARMS track arms of the
    target, on both layers, the cheapest screened place for it. Each arm is
    laid again from its last corner or the one before, straight or with one
    45-degree bend, independently of the others: the cost is a sum."""
    world = all_tracks(tracks)
    wvias = all_vias(vias)
    per_net, vset = protected_coords(world, wvias)
    out = []
    for net, vx, vy in vias:
        v = r3((vx, vy))
        if net in SKIP_NETS or v in blacklist:
            continue
        arms = _arms(tracks, world, net, v)
        if not arms or not 2 <= len(arms) <= SIGVIA_ARMS \
                or len({tracks[ti][1] for ti, _r in arms}) < 2:
            continue
        if any(n == net and r[0] <= v[0] <= r[2] and r[1] <= v[1] <= r[3]
               for n, _f, _b, r in obst["pads"]):
            continue
        tis = {ti for ti, _r in arms}
        # per arm, the ways it may be laid again: drop 1 or 2 segments
        starts = []
        for ti, R in arms:
            opts = []
            for ka in (1, 2):
                if ka >= len(R):
                    continue
                if any(per_net[net][r3(q)] >= 2 or r3(q) in vset
                       for q in R[-ka:-1]):
                    continue    # a dropped corner carries a tee or a via
                a = R[-1 - ka]
                # whatever of the same net meets the old segments away from
                # their far ends would be left behind
                old = _segs(R[-1 - ka:])
                if any(n == net and t not in tis
                       and any(_touch(q, old) and d(q, a) > EPS
                               for q in (pts[0], pts[-1]))
                       for t, (n, _l, _w, pts) in enumerate(world)):
                    continue
                opts.append(ka)
            if not opts:
                break
            starts.append(opts)
        if len(starts) != len(arms):
            continue
        base = sum(cost(tracks[ti][3]) for ti in tis)
        anchors = sorted({r3(R[-1 - ka]) for (_ti, R), opts in
                          zip(arms, starts) for ka in opts})
        best = None
        for x in _sigvia_sites(anchors, v):
            if not via_ok(x, world, wvias, obst, v, net):
                continue
            runs, bad = [], False
            for (ti, R), opts in zip(arms, starts):
                layer, w = tracks[ti][1], tracks[ti][2]
                f = layer == "F.Cu"
                choice = None
                for ka in opts:
                    for m in one_bend(R[-1 - ka], x):
                        R2 = R[:-ka] + list(m) + [x]
                        c = cost(R2)
                        if choice and c >= choice[0]:
                            continue
                        if not clear(world, wvias, obst, net, layer, w,
                                     _segs(R2[-2 - len(m):]))[0]:
                            continue
                        # an own-net pad under an old segment stays met
                        if any(n == net and (on_f if f else on_b)
                               and min(seg_rect_dist(p, q, r) for p, q
                                       in _segs(R[-1 - ka:])) == 0.0
                               and min(seg_rect_dist(p, q, r) for p, q
                                       in _segs(R2[len(R) - 1 - ka:])) > 0.0
                               for n, on_f, on_b, r in obst["pads"]):
                            continue
                        choice = (c, R2)
                if choice is None:
                    bad = True
                    break
                runs.append((ti, choice[1]))
            if bad:
                continue
            new = []
            for ti in tis:
                new.append((ti, _rejoin(tracks[ti][3], v,
                                        [R2 for t, R2 in runs if t == ti])))
            gain = base - sum(cost(p) for _t, p in new)
            if gain >= VIA_MIN_GAIN and not (best and gain <= best[0]):
                best = (gain, net, v, x, new)
        if best:
            out.append(best)
    out.sort(key=lambda c: -c[0])
    return out


def write_sigvia(tracks, vias, cand):
    """Move one signal via and the two tracks that end on it, text-exact.
    Returns the new (tracks, vias), or None when the VIAS row is not unique."""
    _gain, net, v, x, new = cand
    src = open(ROUTES).read()
    # the row as the file writes it: v is rounded, a harvested via is not
    a, b = next((a, b) for n, a, b in vias if (n, r3((a, b))) == (net, v))
    row, row2 = f"('{net}', {a}, {b})", f"('{net}', {x[0]}, {x[1]})"
    if src.count(row) != 1:
        return None
    _put(ROUTES, src.replace(row, row2))
    tracks = [[n, l, w, list(p)] for n, l, w, p in tracks]
    for ti, pts in new:
        tracks[ti][3] = pts
    write(tracks, vias)
    return tracks, [(n, x[0], x[1]) if (n, r3((a, b))) == (net, v) else (n, a, b)
                    for n, a, b in vias]


def _sigvia_pour(tracks, vias, cand):
    """None when the pour score keeps the via move cand, else why not."""
    if not _pour_ready():
        return None
    gain, net, v, x, new = cand
    after = [list(t) for t in tracks]
    for ti, pts in new:
        after[ti] = after[ti][:3] + [pts]
    vias2 = [(n, x[0], x[1]) if (n, r3((a, b))) == (net, v) else (n, a, b)
             for n, a, b in vias]
    m0 = _pour_measure(tracks, vias)
    m1 = _pour_measure(after, vias2)
    return _pour_verdict(m0, m1, gain, VIA_MIN_GAIN)


def sigvias_main(dry):
    tracks, vias = load()
    obst = load_obstacles()
    blacklist, other = _via_refusals("sigvias", all_tracks(tracks),
                                     all_vias(vias))
    refused = {}
    l0 = length(tracks)
    if dry:
        cands = sigvia_candidates(tracks, vias, obst, blacklist)
        print(f"straighten --sigvias --dry-run: {len(cands)} signal vias "
              f"have a cheaper place, cost gain ~{sum(c[0] for c in cands):.1f}")
        for gain, net, v, x, _new in cands:
            print(f"  {net:14} via {v} -> {x}  gain {gain:.2f}")
        return
    ok, reason = gate()     # also the reference the moves are held to
    if not ok:
        sys.exit(f"straighten: the board does not pass the gate as it stands "
                 f"({reason}); nothing changed")
    moved = gates = 0
    soft = set()       # refused by the pour score this run
    while True:
        cands = sigvia_candidates(tracks, vias, obst, blacklist | soft)
        cand = None
        for c in cands:
            why = _sigvia_pour(tracks, vias, c)
            if why is None:
                cand = c
                break
            soft.add(c[2])
            print(f"{c[1]} via {c[2]} -> {c[3]}  refused by the pour score: "
                  f"{why}", flush=True)
        if cand is None:
            break
        gain, net, v, x, _new = cand
        before = open(ROUTES).read()
        disk = list(_ON_DISK)
        got = write_sigvia(tracks, vias, cand)
        ok, reason = (False, "VIAS row not unique") if got is None else gate()
        gates += got is not None
        if ok:
            tracks, vias = got
            moved += 1
            print(f"{net} via {v} -> {x}  gain {gain:.2f}", flush=True)
        else:
            _put(ROUTES, before)
            _ON_DISK[:] = disk
            blacklist.add(v)
            refused[v] = (net, x, gain, reason)
            print(f"{net} via {v} -> {x}  rejected: {reason}", flush=True)
    ok, reason = gate()
    _save_via_refusals("sigvias", other, refused, all_tracks(tracks),
                       all_vias(vias))
    print(f"\n=== straighten --sigvias summary ===\nmoved {moved} vias, "
          f"track length {l0:.2f} -> {length(tracks):.2f} mm, "
          f"{gates} gate cycles; final gate: {reason}")
    if not ok:
        sys.exit(1)


# --- widen (--widen) ---------------------------------------------------------

WIDEN_MAX = 0.6    # mm
WIDEN_STEP = 0.05
WIDEN_PAD = 0.75   # of the pad's narrow side: a track as wide as a small pad
                   # draws solder and heat from that end only
WIDEN_MIN = 5.0    # mohm a wider track must take off the pads' summed
                   # resistance to the battery terminal (verify/gnd_map.py)


def _widen_groups(rows, both, obst):
    """Rows that must share a width: track_rules refuses a width change where
    just two segments meet outside a pad, on either board."""
    lead = list(range(len(rows)))

    def find(k):
        while lead[k] != k:
            k = lead[k]
        return k
    for count in (both, len(rows)):         # the 4-layer board, the variant
        at = {}
        for k, (_w, pts) in enumerate(rows[:count]):
            for a, b in _segs(pts):
                at.setdefault(r3(a), []).append(k)
                at.setdefault(r3(b), []).append(k)
        for p, ks in at.items():
            if len(ks) == 2 and not any(
                    n == "GND" and f and r[0] <= p[0] <= r[2]
                    and r[1] <= p[1] <= r[3] for n, f, _b, r in obst["pads"]):
                lead[find(ks[0])] = find(ks[1])
    out = {}
    for k in range(len(rows)):
        out.setdefault(find(k), []).append(k)
    return list(out.values())


def widen_plan(obst):
    """[(mohm saved, [(width, points)], new width)], best first."""
    tracks, _ = load()
    import pcb_layout as pl
    import pcb_routes as pr
    both = [(w, pts) for n, l, w, pts in tracks if l == "F.Cu"]
    rows = both + [(w, [tuple(p) for p in pts])
                   for _n, l, w, pts in pl.TRACKS_2L if l == "F.Cu"]
    world = all_tracks(tracks)
    vias = [tuple(v) for v in pr.VIAS]
    r = _check([sys.executable, os.path.join(PROJECT, "verify", "gnd_map.py"),
                L2BOARD, "--json"])
    share = [0.0] * len(rows)
    for x1, y1, x2, y2, mohm in json.loads(r.stdout.strip().splitlines()[-1]):
        mid = ((x1 + x2) / 2, (y1 + y2) / 2)
        for k, (_w, pts) in enumerate(rows):
            if min(seg_pt_dist(mid, a, b) for a, b in _segs(pts)) < 0.005:
                share[k] += mohm
                break
    out = []
    for ks in _widen_groups(rows, len(both), obst):
        w0 = rows[ks[0]][0]
        segs = [s for k in ks for s in _segs(rows[k][1])]
        cap = min([WIDEN_MAX] + [
            WIDEN_PAD * min(r[2] - r[0], r[3] - r[1])
            for n, f, _b, r in obst["pads"]
            if n == "GND" and f and any(seg_rect_dist(a, b, r) == 0
                                        for a, b in segs)])
        w = w0
        while w + WIDEN_STEP <= cap + 1e-6 and clear(
                world, vias, obst, "GND", "F.Cu", w + WIDEN_STEP, segs)[0]:
            w = round(w + WIDEN_STEP, 3)
        saved = sum(share[k] for k in ks) * (1 - w0 / w)
        if saved >= WIDEN_MIN:
            out.append((saved, [rows[k] for k in ks], w))
    return sorted(out, key=lambda c: -c[0])


def write_widths(cands):
    src = open(LAYOUT).read()
    for _saved, rows, new in cands:
        for w, pts in rows:
            row = f"'F.Cu', {w}, {_fmt(pts)}"
            if src.count(row) != 1:
                raise SystemExit(f"straighten: {row[:70]}... is not unique")
            src = src.replace(row, f"'F.Cu', {new}, {_fmt(pts)}")
    _put(LAYOUT, src)


def widen_main(dry):
    """Widen the F.Cu GND tracks that hold the most resistance."""
    if not dry:
        ok, reason = gate()
        if not ok:
            sys.exit(f"straighten: the board does not pass the gate as it "
                     f"stands ({reason}); nothing changed")
    cands = widen_plan(load_obstacles())

    def show(c, note=""):
        saved, rows, w = c
        a, b = rows[0][1][0], rows[0][1][-1]
        print(f"  GND {a}..{b} {rows[0][0]} -> {w} mm, "
              f"-{saved:.1f} mohm {note}", flush=True)
    if dry:
        print(f"straighten --widen --dry-run: {len(cands)} GND tracks")
        for c in cands:
            show(c)
        return
    kept, before = [], open(LAYOUT).read()
    if cands:
        write_widths(cands)
        ok, reason = gate()
        if ok:
            kept = cands
        else:
            print(f"  all together refused ({reason}); one at a time")
            _put(LAYOUT, before)
            for c in cands:
                last = open(LAYOUT).read()
                write_widths([c])
                ok, reason = gate()
                if ok:
                    kept.append(c)
                else:
                    _put(LAYOUT, last)
                    show(c, f"rejected: {reason}")
        for c in kept:
            show(c)
    ok, reason = gate()
    print(f"\n=== straighten --widen summary ===\nmoves:        widened "
          f"{len(kept)} GND tracks, -{sum(c[0] for c in kept):.0f} mohm summed "
          f"over the pads; final gate: {reason}")
    if not ok:
        sys.exit(1)


# --- main ------------------------------------------------------------------

# --- join (--join) -----------------------------------------------------------

def join_main(dry):
    """Merge polylines of the target that meet end to end with nothing else
    there: same net, layer and width, no via, no pad, no third vertex of the
    net. Such a joint is an accident of how the copper was harvested, but it
    counts as a fixed vertex for every move, so a lane cut in two cannot be
    re-laid across the cut."""
    tracks, vias = load()
    obst = load_obstacles()
    wvias = {r3((x, y)) for _n, x, y in all_vias(vias)}
    count = {}
    for net, _l, _w, pts in all_tracks(tracks):
        for p in pts:
            count[net, r3(p)] = count.get((net, r3(p)), 0) + 1

    def plain(net, layer, p):
        return count[net, r3(p)] == 2 and r3(p) not in wvias and not any(
            n2 == net and (on_f if layer == "F.Cu" else on_b)
            and seg_rect_dist(p, p, rect) == 0.0
            for n2, on_f, on_b, rect in obst["pads"])

    rows = [[n, l, w, list(pts)] for n, l, w, pts in tracks]
    base = [_fmt(t[3]) for t in rows]       # each row's text in the file
    gone, joined = set(), 0
    again = True
    while again:
        again = False
        for a in range(len(rows)):
            for b in range(len(rows)):
                if a == b or a in gone or b in gone \
                        or rows[a][:3] != rows[b][:3]:
                    continue
                pa, pb = rows[a][3], rows[b][3]
                for qa in (pa, pa[::-1]):
                    for qb in (pb, pb[::-1]):
                        if b not in gone and r3(qa[-1]) == r3(qb[0]) \
                                and r3(qa[0]) != r3(qb[-1]) \
                                and plain(rows[a][0], rows[a][1], qa[-1]):
                            rows[a][3] = qa + qb[1:]
                            gone.add(b)
                            joined += 1
                            again = True
    print(f"moves:        joined {joined} polyline pairs"
          + ("  (dry run: nothing written)" if dry else ""), flush=True)
    for t in rows:
        if _fmt(t[3]) != base[rows.index(t)] and rows.index(t) not in gone:
            print(f"  {t[0]:16} {t[1]} {t[3][0]}..{t[3][-1]}")
    if dry or not joined:
        return
    path = target_file()
    before = open(path).read()
    src = before
    for k, t in enumerate(rows):
        if k in gone:
            lines = [ln for ln in src.split("\n") if base[k] in ln]
            if len(lines) != 1 or not lines[0].rstrip().endswith("]),"):
                raise SystemExit(f"straighten: cannot drop the row {base[k][:60]}")
            src = src.replace(lines[0] + "\n", "", 1)
        elif _fmt(t[3]) != base[k]:
            src = src.replace(base[k], _fmt(t[3]))
    _put(path, src)
    ok, reason = gate()
    if not ok:
        _put(path, before)
        _run([sys.executable, os.path.join(HERE, "pcb.py")])
        print(f"straighten: joined board fails the gate ({reason}); restored")
        sys.exit(1)
    print(f"gate cycles:  1;  final gate: {reason}")


def main():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    global MIN_GAIN, MAX_SPAN, TARGET, FAST, PACK
    FAST = "--fast" in args
    PACK = "--pack" in args
    if "--min-gain" in args:
        MIN_GAIN = float(args[args.index("--min-gain") + 1])
    if "--span" in args:
        MAX_SPAN = int(args[args.index("--span") + 1])
    if "--vias" in args:
        TARGET = "layout"
        return vias_main(dry)
    if "--sigvias" in args:
        return sigvias_main(dry)
    if "--join" in args:
        return join_main(dry)
    if "--widen" in args:
        TARGET = "layout"
        return widen_main(dry)
    if "--layout" in args:
        TARGET = "layout"

    tracks, vias = load()
    v0, l0 = nverts(tracks), length(tracks)
    c0 = sum(cost(t[3]) for t in tracks)

    all_tracks(tracks)      # fixes the rest of the board's copper while the
    coll = collinear_pass(tracks, vias)         # target still matches its file
    obst = load_obstacles()
    blacklist, kept = (set(), []) if "--retry" in args else \
        load_rejected(all_tracks(tracks), all_vias(vias))
    known = len(blacklist)

    if dry:
        screened, refused = {}, {}
        picks, _ = plan(tracks, vias, blacklist, MIN_GAIN, obst, screened,
                        cap=PACK_CAP if PACK else None, refused=refused)
        print(f"straighten --dry-run  target={TARGET} "
              f"min-gain={MIN_GAIN} span={MAX_SPAN}")
        print(f"  vertices: {v0}  track length: {l0:.1f}mm  cost: {c0:.1f}")
        print(f"  collinear merges available: {coll}")
        print(f"  planned moves: {len(picks)}  cost gain "
              f"~{sum(c[0] for c in picks):.2f}  "
              f"(skipping {known} recorded rejections)")
        print(f"  pre-screened out on the first look: "
              f"{sum(screened.values())}  {screened}")
        print(f"  refused by the pour score: {sum(refused.values())}  "
              f"{refused}")
        for gain, ti, i, j, mid, ctr, key, (old, new), kind in picks[:60]:
            print(f"    {key[0]:16} {key[1]} {key[2]}..{key[3]} "
                  f"{len(old) - 2} -> {len(mid)} vertices, gain {gain:.2f}"
                  + (f"  hug {list(mid)}" if kind == "hug" else ""))
        print("  (dry run: nothing written, no DRC)")
        return

    # the collinear pass is free but still validated by the first gate
    baseline = open(target_file()).read()
    write(tracks, vias)
    ok, reason = gate()
    if not ok:
        # restore the pre-run file and re-render: never leave the tree in a
        # failed intermediate state
        _put(target_file(), baseline)
        _run([sys.executable, os.path.join(HERE, "pcb.py")])
        print(f"straighten: the board does not pass the gate as it stands "
              f"({reason}); restored, nothing changed")
        sys.exit(1)
    print(f"collinear pass: removed {coll} vertices, gate ok "
          f"({nverts(tracks)} verts, {length(tracks):.1f}mm)", flush=True)

    stats = {"gates": 1}
    refused = {}
    rejected = []
    accepted = 0
    it = 0
    while True:
        picks, _ = plan(tracks, vias, blacklist, MIN_GAIN, obst,
                        cap=PACK_CAP if PACK else None, refused=refused)
        if not picks:
            break
        it += 1
        ok, reason = commit_and_gate(tracks, picks, vias, stats)
        if ok:
            tracks = apply_moves(tracks, picks)
            accepted += len(picks)
            print(f"pass {it:3d}: {len(picks):3d} moves accepted  "
                  f"(total {accepted}, rejected {len(rejected)}, "
                  f"gates {stats['gates']}, verts {nverts(tracks)})", flush=True)
            continue
        k, good = blame(picks), 0
        how = "report"
        if k is None:
            k, why, good = culprit(tracks, picks, vias, stats)
            reason, how = why or reason, "bisection"
        bad = picks[k]
        if PACK and bad[8] != "hug":
            bad = bad[:6] + (bad[6][:4] + (PACK_KEY,),) + bad[7:]
        rejected.append({
            "target": TARGET, "net": bad[6][0], "layer": bad[6][1],
            "from": list(bad[6][2]), "to": list(bad[6][3]),
            "path": [list(p) for p in bad[6][4]], "gain": round(bad[0], 2),
            "reason": reason, "key": bad[6]})
        blacklist.add(bad[6])
        # a prefix the bisection saw pass is kept; the rest is planned again
        tracks = apply_moves(tracks, picks[:good])
        accepted += good
        print(f"pass {it:3d}: {len(picks):3d} moves planned, {bad[6][0]} at "
              f"({bad[5][0]:.1f}, {bad[5][1]:.1f}) refused by {how}: {reason}; "
              f"kept the first {good}  (gates {stats['gates']})", flush=True)

    write(tracks, vias)
    ok, reason = gate()
    if "--retry" in args:        # a retry replaces what the file held
        kept = [r for r in kept if r["target"] != TARGET]
    world = all_tracks(tracks)     # contexts are taken on the board as left
    for r in rejected:
        r["context"] = _context(r.pop("key"), world, all_vias(vias))
    save_rejected(kept + rejected)
    v1, l1 = nverts(tracks), length(tracks)
    c1 = sum(cost(t[3]) for t in tracks)
    print("\n=== straighten summary ===")
    print(f"vertices:     {v0} -> {v1}  ({coll} collinear, {accepted} moves)")
    print(f"track length: {l0:.2f} -> {l1:.2f} mm  (-{l0 - l1:.2f})")
    print(f"cost:         {c0:.2f} -> {c1:.2f}")
    print(f"moves:        accepted {accepted}, rejected {len(rejected)}, "
          f"skipped {known} recorded rejections")
    print(f"gate cycles:  {stats['gates']};  final gate: {reason}")
    if _pour_ready():
        m = _pour_measure(tracks, vias)
        print(f"pour model:   largest {m['largest']:.1f} mm2, {m['islands']} "
              f"pieces, depth {m['depth']:.1f};  refused by it (last plan "
              f"counted each time): {refused}")
    if rejected:
        print("rejections (net @ centre, gain, reason):")
        for r in sorted(rejected, key=lambda r: -r["gain"]):
            print(f"  {r['net']:14} {r['layer']} {tuple(r['from'])}.."
                  f"{tuple(r['to'])}  {r['gain']:.2f}  {r['reason']}")
    if not ok:
        print("WARNING: final gate not clean")
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except ToolCrash:
        for _path, _text in _PASSED.items():    # drop the untested move
            _put(_path, _text)
        raise
