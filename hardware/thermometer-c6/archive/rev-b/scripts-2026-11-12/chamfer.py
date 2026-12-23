#!/usr/bin/env python3
"""chamfer.py [--apply] [--only EXPR]: chamfer free right-angle track corners to 45 degrees.

Run from hardware/thermometer-c6 with PYTHONDONTWRITEBYTECODE=1. Reads the
polylines in generator/pcb_routes.py and the authored TRACKS in
generator/pcb_layout.py (4-layer data), static copper (pads, vias) from the
committed board. --only is a python expression over (net, layer, w) selecting
polylines for this batch, e.g. --only "layer=='F.Cu' and w<0.5".
"""
import ast, math, os, re, sys
import pcbnew
sys.path.insert(0, "generator"); sys.path.insert(0, "verify")
os.environ.pop("PCB_LAYERS", None)
import pcb_layout as pl
import pcb_routes as pr
import pcb
import via_rules as vr

APPLY = "--apply" in sys.argv
ONLY = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else "True"
MARGIN = 0.10          # a chamfer may come nearer a neighbour only if it stays rule+MARGIN away
KEEP = 0.20            # straight length kept at the far end of each leg
EPS = 1e-6
alias = pcb.build_net_maps()[2]            # authored name -> exported name
HV = set(re.findall(r"A.NetName == '([^']+)'", open("thermometer-c6.kicad_dru").read().split("(rule hv-clearance-fanout")[0]))
BOOST_NETS = {"EPD_GDR", "EPD_RESE", "EPD_SW", "EPD_PREVGH", "EPD_PREVGL", "Net-(D5-A)", "Net-(J4-Pin_4)", "Net-(J4-Pin_5)"}
BOOST_PARTS = ["L1", "Q3", "D4", "D5", "D6", "C16", "C17", "C18", "C19", "C20"]
SKIP_NETS = {"XTAL_32K_N", "XTAL_32K_P", "USB_D+", "USB_D-", "Net-(J3-D+-PadA6)", "Net-(J3-D--PadA7)"}
BRIDGE_BOX = (38.6, 0.0, 41.0, 2.0)
ISLAND_REGION = (36.0, 0.0, 45.0, 8.0)
CHARGER = (0.0, 25.0, 9.0, 32.0)

def r6(v): return round(v, 6)
def inbox(p, b): return b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]
def pt_seg(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]; n = dx*dx+dy*dy
    t = 0 if n == 0 else max(0, min(1, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/n))
    return math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy)
def seg_seg(a, b, c, d):
    def cr(o, p, q): return (p[0]-o[0])*(q[1]-o[1])-(p[1]-o[1])*(q[0]-o[0])
    if (cr(a, b, c) > 0) != (cr(a, b, d) > 0) and (cr(c, d, a) > 0) != (cr(c, d, b) > 0): return 0.0
    return min(pt_seg(a, c, d), pt_seg(b, c, d), pt_seg(c, a, b), pt_seg(d, a, b))
def seg_poly(a, b, outlines):
    best = 1e9
    for o in outlines:
        if vr._inside(a, o): return 0.0
        for i in range(len(o)): best = min(best, seg_seg(a, b, o[i-1], o[i]))
    return best

# ---- static copper from the board ------------------------------------------
board = pcbnew.LoadBoard("thermometer-c6.kicad_pcb")
LID = {"F.Cu": pcbnew.F_Cu, "In1.Cu": pcbnew.In1_Cu, "In2.Cu": pcbnew.In2_Cu, "B.Cu": pcbnew.B_Cu}
def mm(o): return [[(x/1e6-100, y/1e6-100) for x, y in ol] for ol in o]
PADS = []   # (ref.num, net, layers(set of names), outlines mm, bbox, centre)
for fp in board.GetFootprints():
    for pad in fp.Pads():
        lays = {n for n, i in LID.items() if pad.IsOnLayer(i)}
        if not lays and not pad.GetDrillSize().x: continue
        cu = pcbnew.F_Cu if pad.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
        bb = pad.GetBoundingBox()
        if not lays:   # NPTH: the hole itself, on every layer
            lays = set(LID)
        PADS.append((f"{fp.GetReference()}.{pad.GetNumber()}", pad.GetNetname(), lays, mm(vr.pad_poly(pad, cu)),
                     (bb.GetLeft()/1e6-100, bb.GetTop()/1e6-100, bb.GetRight()/1e6-100, bb.GetBottom()/1e6-100),
                     (pad.GetPosition().x/1e6-100, pad.GetPosition().y/1e6-100)))
VIAS = [((t.GetPosition().x/1e6-100, t.GetPosition().y/1e6-100), t.GetWidth(pcbnew.F_Cu)/2e6, t.GetNetname())
        for t in board.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
boost_pads = [p for p in PADS if p[0].split(".")[0] in BOOST_PARTS]

# ---- polylines ----------------------------------------------------------------
# entries: dict(src, idx, net (exported), layer, w, pts)
os.environ["PCB_NO_ROUTES"] = "1"
import importlib; pl0 = importlib.reload(pl)      # authored tracks only
AUTH = [list(t) for t in pl0.TRACKS]
POLY = []
for i, (net, layer, w, pts) in enumerate(AUTH):
    POLY.append(dict(src="layout", idx=i, name=net, net=alias[net], layer=layer, w=w, pts=[tuple(p) for p in pts], orig=[tuple(p) for p in pts]))
for i, (net, layer, w, pts) in enumerate(pr.TRACKS):
    POLY.append(dict(src="routes", idx=i, name=net, net=alias[net], layer=layer, w=w, pts=[tuple(p) for p in pts], orig=[tuple(p) for p in pts]))

def segs_of(layer, skip_net):
    for q in POLY:
        if q["layer"] != layer or q["net"] == skip_net: continue
        for i in range(len(q["pts"])-1):
            yield q, q["pts"][i], q["pts"][i+1]

def req(net_a, net_b):
    return 0.3 if (net_a in HV or net_b in HV) else 0.2

def clearance_ok(q, P, a, c, A, B):
    """every other-net neighbour: new clearance >= old, or >= rule + MARGIN"""
    net, layer, hw = q["net"], q["layer"], q["w"]/2
    worst = None
    def test(kind, old, new, need):
        nonlocal worst
        if new + EPS >= old or new + EPS >= need + MARGIN: return True
        worst = (kind, round(old, 3), round(new, 3)); return False
    near = lambda pt: math.hypot(pt[0]-P[0], pt[1]-P[1])
    for o, s, e in segs_of(layer, net):
        if min(near(s), near(e)) > 6 and pt_seg(P, s, e) > 3: continue
        ohw = o["w"]/2
        old = min(seg_seg(a, P, s, e), seg_seg(P, c, s, e)) - hw - ohw
        new = seg_seg(A, B, s, e) - hw - ohw
        if not test(f"track {o['net']}", old, new, req(net, o["net"])): return False, worst
    for vp, vrad, vnet in VIAS:
        if vnet == net or near(vp) > 4: continue
        old = min(pt_seg(vp, a, P), pt_seg(vp, P, c)) - hw - vrad
        new = pt_seg(vp, A, B) - hw - vrad
        if not test(f"via {vnet}", old, new, req(net, vnet)): return False, worst
    for name, pnet, lays, outl, bb, ctr in PADS:
        if pnet == net and pnet != "": continue
        if layer not in lays: continue
        if near(ctr) > 6: continue
        old = min(seg_poly(a, P, outl), seg_poly(P, c, outl)) - hw
        new = seg_poly(A, B, outl) - hw
        if not test(f"pad {name}", old, new, max(req(net, pnet), 0.25 if pnet == "" else 0)): return False, worst
    # board edge (outer rectangle) -- 0.3 rule
    W, H = pl.BOARD["size"]
    for pt_old, pt_new in ((P, A), (P, B)):
        old = min(pt_old[0], pt_old[1], W-pt_old[0], H-pt_old[1]) - hw
        new = min(pt_new[0], pt_new[1], W-pt_new[0], H-pt_new[1]) - hw
        if not test("edge", old, new, 0.3): return False, worst
    return True, None

def degree_info():
    deg = {}
    for q in POLY:
        for i in range(len(q["pts"])-1):
            for p in (q["pts"][i], q["pts"][i+1]):
                k = (q["net"], q["layer"], r6(p[0]), r6(p[1])); deg[k] = deg.get(k, 0) + 1
    return deg

def classify(q, i, deg):
    """return (status, detail, (A,B)) for interior node i of polyline q"""
    a, P, c = q["pts"][i-1], q["pts"][i], q["pts"][i+1]
    net, layer, w = q["net"], q["layer"], q["w"]
    if net in BOOST_NETS: return "excluded: booster loop", None, None
    if net in SKIP_NETS: return "excluded: crystal/USB pair", None, None
    if any(inbox(p, BRIDGE_BOX) for p in q["pts"]) or inbox(P, ISLAND_REGION): return "excluded: bridge tracks/island", None, None
    if inbox(P, CHARGER): return "excluded: charger corner", None, None
    if any(seg_poly(P, P, bp[3]) < 1.5 for bp in boost_pads): return "excluded: booster loop", None, None
    if deg[(net, layer, r6(P[0]), r6(P[1]))] != 2: return "skip: junction at the corner", None, None
    if any(math.hypot(v[0][0]-P[0], v[0][1]-P[1]) < 1e-4 for v in VIAS): return "skip: via at the corner", None, None
    for name, pnet, lays, outl, bb, ctr in PADS:
        if pnet == net and layer in lays and inbox(P, bb): return "skip: corner inside a pad", None, None
    la, lc = math.dist(a, P), math.dist(c, P)
    ua, uc = ((a[0]-P[0])/la, (a[1]-P[1])/la), ((c[0]-P[0])/lc, (c[1]-P[1])/lc)
    diag = abs(abs(ua[0]) - abs(ua[1])) < 1e-6
    target, lmin = (0.4, 0.2) if w <= 0.25 else (0.5, 0.25) if w < 0.5 else (0.7, 0.3)
    def far_is_corner(j_far, j_far2):
        # is the far end of this leg another bend in the same polyline?
        return 0 <= j_far2 < len(q["pts"])
    avail = []
    for ln, jf, jf2 in ((la, i-1, i-2), (lc, i+1, i+2)):
        far = q["pts"][jf]
        k = (net, layer, r6(far[0]), r6(far[1]))
        if 0 <= jf2 < len(q["pts"]) and deg[k] == 2:
            # far end is another bend: share the segment if that bend is a right angle too
            f2 = q["pts"][jf2]
            v1 = (P[0]-far[0], P[1]-far[1]); v2 = (f2[0]-far[0], f2[1]-far[1])
            right = abs(v1[0]*v2[0]+v1[1]*v2[1]) < 1e-9
            avail.append(ln/2 if right else ln - KEEP)
        else:
            avail.append(ln - KEEP)
    lmax = min(avail)
    # no other node of this net/layer, and no via, on the cut portions
    def blocked(L):
        A = (P[0]+ua[0]*L, P[1]+ua[1]*L); B = (P[0]+uc[0]*L, P[1]+uc[1]*L)
        for o in POLY:
            if o["net"] != net or o["layer"] != layer: continue
            for pt in o["pts"]:
                if math.dist(pt, P) < 1e-6: continue
                if (pt_seg(pt, P, A) < 1e-6 and math.dist(pt, A) > 1e-6) or (pt_seg(pt, P, B) < 1e-6 and math.dist(pt, B) > 1e-6): return True
        for vp, vrad, vnet in VIAS:
            if vnet == net and (pt_seg(vp, P, A) < vrad or pt_seg(vp, P, B) < vrad): return True
        for name, pnet, lays, outl, bb, ctr in PADS:
            if pnet == net and layer in lays and (inbox(A, bb) != inbox(P, bb) or inbox(B, bb) != inbox(P, bb)):
                pass   # leaving/entering a same-net pad is fine: ends stay on the centre
        return False
    step = 0.05
    cands = []
    if diag:
        d = round(target/math.sqrt(2)/step)*step
        while d > 0.01:
            cands.append(d*math.sqrt(2)); d = round(d-step, 6)
    else:
        L = target
        while L > 0.01:
            cands.append(L); L = round(L-step, 6)
    why = "skip: legs too short"
    for L in cands:
        if L > lmax + EPS or L < lmin - EPS: continue
        if blocked(L): why = "skip: junction or via on the cut leg"; continue
        A = (r6(P[0]+ua[0]*L), r6(P[1]+ua[1]*L)); B = (r6(P[0]+uc[0]*L), r6(P[1]+uc[1]*L))
        if inbox(A, CHARGER) or inbox(B, CHARGER): why = "excluded: charger corner"; continue
        ok, worst = clearance_ok(q, P, a, c, A, B)
        if ok: return "chamfer", L, (A, B)
        why = f"skip: would move nearer a neighbour inside rule+{MARGIN}"
    return why, None, None

def corners(q):
    for i in range(1, len(q["pts"])-1):
        a, P, c = q["pts"][i-1], q["pts"][i], q["pts"][i+1]
        v1 = (a[0]-P[0], a[1]-P[1]); v2 = (c[0]-P[0], c[1]-P[1])
        if abs(v1[0]*v2[0]+v1[1]*v2[1]) < 1e-9 and math.dist(a, P) > 0 and math.dist(c, P) > 0:
            yield i

def selected(q):
    return eval(ONLY, {}, dict(net=q["net"], name=q["name"], layer=q["layer"], w=q["w"]))

done = []
total0 = sum(1 for q in POLY for _ in corners(q))
changed = True
while changed:
    changed = False
    deg = degree_info()
    for q in POLY:
        if not selected(q): continue
        for i in list(corners(q)):
            st, L, ab = classify(q, i, deg)
            if st == "chamfer":
                P = q["pts"][i]
                q["pts"][i:i+1] = [ab[0], ab[1]]
                done.append((q["net"], q["layer"], q["w"], P, round(L, 3)))
                changed = True
                break
        if changed: break
deg = degree_info()
left = {}
for q in POLY:
    for i in corners(q):
        st, L, ab = classify(q, i, deg)
        if not selected(q) and st == "chamfer": st = "not in this batch"
        left.setdefault(st, []).append((q["net"], q["layer"], q["pts"][i]))
print(f"right-angle corners before: {total0}; chamfered this run: {len(done)}; left: {sum(len(v) for v in left.values())}")
bynet = {}
for d in done: bynet[d[0]] = bynet.get(d[0], 0) + 1
print("  chamfered by net:", dict(sorted(bynet.items(), key=lambda kv: -kv[1])))
for k, v in sorted(left.items(), key=lambda kv: -len(kv[1])):
    print(f"  {len(v):3d} {k}")
    if "-v" in sys.argv:
        for it in v: print("        ", it)

if APPLY and done:
    fmt = lambda pts: ", ".join(f"({x}, {y})" for x, y in pts)
    # pcb_routes.py: same text form extract_tracks.py writes, lines edited in place
    path = "generator/pcb_routes.py"; text = open(path).read()
    for q in POLY:
        if q["src"] != "routes" or q["pts"] == q["orig"]: continue
        old = f"    ({q['name']!r}, {q['layer']!r}, {q['w']}, [{fmt(q['orig'])}]),\n"
        new = f"    ({q['name']!r}, {q['layer']!r}, {q['w']}, [{fmt(q['pts'])}]),\n"
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    open(path + ".tmp", "w").write(text); os.replace(path + ".tmp", path)
    path = "generator/pcb_layout.py"; text = open(path).read()
    for q in POLY:
        if q["src"] != "layout" or q["pts"] == q["orig"]: continue
        old = f"    ({q['name']!r}, {q['layer']!r}, {q['w']}, [{fmt(q['orig'])}])"
        new = f"    ({q['name']!r}, {q['layer']!r}, {q['w']}, [{fmt(q['pts'])}])"
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    open(path + ".tmp", "w").write(text); os.replace(path + ".tmp", path)
    print("applied")
