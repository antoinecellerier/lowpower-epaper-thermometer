import sys, copy
sys.path.insert(0, "verify")
import numpy as np
import thermal as th
S = sys.argv[1]
SRC = dict(th.DEFAULT_SOURCES)
BR = (38.0, 0.3, 39.9, 1.7)            # north bridge copper window (0.3 edge clearance)
ISL = (39.9, 0.3, 44.7, 5.7)           # island pour window
REFBOX = (37.2, 0.4, 38.2, 1.6)        # board just west of the bridge

def tracks(m, spec):
    """spec: list of (layer, y_centre, width, x_drop). Horizontal from x=38.0 to x_drop, then down to U5 (y 2.3)."""
    for layer, y, w, xd in spec:
        m.add(layer, (38.0, y - w/2, xd + w/2, y + w/2))
        m.add(layer, (xd - w/2, y - w/2, xd + w/2, 2.3))
T4 = [("F.Cu", 0.4, 0.2, 42.1), ("F.Cu", 0.8, 0.2, 41.7), ("F.Cu", 1.2, 0.2, 41.3), ("F.Cu", 1.6, 0.2, 40.9)]
def opt_a(m): pass
def opt_b(m): m.add("all", BR); m.add("all", ISL)
def opt_b2(m): m.add("all", (38.0, 0.3, 42.5, 1.7)); m.add("all", (40.7, 1.7, 42.5, 2.3))
def opt_c(m): tracks(m, T4)
def opt_d(m): tracks(m, [(("B.Cu" if i % 2 else "F.Cu"),) + t[1:] for i, t in enumerate(T4)])
def opt_e(m): tracks(m, T4[:3]); tracks(m, [("B.Cu", 1.0, 0.5, 40.9)])
def opt_f(m): tracks(m, T4[:3]); m.add("In1.Cu", BR); m.add("In1.Cu", ISL)
def opt_f2(m): tracks(m, T4[:3]); m.add("In1.Cu", (38.0, 0.3, 40.4, 1.7)); tracks(m, [("F.Cu", 1.6, 0.2, 40.9)]); m.cut("F.Cu", (38.0, 1.45, 39.9, 1.75))
SLOT = (38.5, 1.9, 43.1, 7.1)
def slot_filled(f):
    def g(m): m.fill(SLOT); f(m)
    return g
def no_isolation(m):
    m.fill(SLOT); tracks(m, T4)
    for l in ("In1.Cu", "In2.Cu", "B.Cu"): m.add(l, (38.0, 0.3, 44.7, 7.5))
def c_no_east(m): tracks(m, T4); m.void((42.9, 5.9, 45.1, 7.1))
OPTS = [("a  as committed (no copper on either bridge)", opt_a),
        ("b  4 layers solid GND across bridge + island poured", opt_b),
        ("b' 4 layers solid strip bridge->U5, island unpoured", opt_b2),
        ("c  planes cut, 4x0.2 tracks F.Cu", opt_c),
        ("d  planes cut, 2x0.2 F.Cu + 2x0.2 B.Cu", opt_d),
        ("e  planes cut, 3x0.2 F.Cu + GND 0.5 (on B.Cu)", opt_e),
        ("f  In1 continuous (bridge+island) + 3x0.2 F.Cu", opt_f),
        ("f' In1 bridge strip only + 3x0.2 F.Cu + GND stub", opt_f2),
        ("a  + slot filled with bare FR4", slot_filled(opt_a)),
        ("c  + slot filled with bare FR4", slot_filled(opt_c)),
        ("c  + east bridge milled away", c_no_east),
        ("c  + no slot, no keep-out (In1/In2/B.Cu poured through)", no_isolation)]

def run(base, f, h):
    m = copy.copy(base); m.cov = {k: v.copy() for k, v in base.cov.items()}; m.board = base.board.copy()
    f(m)
    t, bal = m.solve(h, SRC)
    return m, t, m.rise(t, "U5"), float(np.nanmean(t[m.cells(REFBOX)])), bal

def fit_a(grid=0.15, kfr4=0.8):
    ma = th.Model(S + "/reva.kicad_pcb", grid, kfr4)
    return ma, ma.fit(6.5, SRC, "U5")

mode = sys.argv[2]
if mode == "main":
    ma, h = fit_a()
    print("fitted h", round(h, 3))
    mb = th.Model(S + "/revb.kicad_pcb", 0.15)
    r0 = None
    for name, f in OPTS:
        m, t, r, ref, bal = run(mb, f, h)
        if r0 is None: r0 = r
        sec = m.section((39.1, 0, 39.1, 2))[0]
        print(f"{name:58s} U5 {r:5.2f} K  d {r-r0:+5.2f}  west-of-bridge {ref:5.2f}  mean {np.nanmean(t):5.2f}  bridge Cu mm " + "/".join(f"{w:.2f}" for w in sec.values()) + f"  bal {bal[1]/bal[0]-1:+.0e}")
        if name.startswith("c  planes"):
            m.png(t, S + "/revb_heatmap_option_c.png", SRC, "U5", f"rev B option c (4x0.2 F.Cu tracks), h={h:.2f}, U5 +{r:.2f} K")
        if name.startswith("a  as"):
            m.png(t, S + "/revb_heatmap_as_committed.png", SRC, "U5", f"rev B as committed, h={h:.2f}, U5 +{r:.2f} K")
elif mode == "sens":
    ma, h = fit_a(); mb = th.Model(S + "/revb.kicad_pcb", 0.15)
    sel = [OPTS[0], OPTS[3], OPTS[1]]
    print("-- h +/-30% (not refitted)")
    for k in (0.7, 1.0, 1.3):
        ra = ma.rise(ma.solve(h*k, SRC)[0], "U5")
        print(f" h={h*k:5.2f}: revA U5 {ra:.2f} | revB " + "  ".join(f"{n[:2]} {run(mb, f, h*k)[2]:.2f}" for n, f in sel))
    print("-- charger power, h refitted to 6.5 K on rev A")
    for p in (0.065, 0.130, 0.200):
        SRC["U4"] = p; hh = ma.fit(6.5, SRC, "U5")
        print(f" U4={p*1e3:.0f} mW total {sum(SRC.values())*1e3:.0f}: h={hh:5.2f} | revB " + "  ".join(f"{n[:2]} {run(mb, f, hh)[2]:.2f}" for n, f in sel))
    SRC["U4"] = 0.130
    print("-- charger power, h fixed")
    for p in (0.065, 0.200):
        SRC["U4"] = p
        print(f" U4={p*1e3:.0f} mW: revA U5 {ma.rise(ma.solve(h, SRC)[0], 'U5'):.2f} | revB " + "  ".join(f"{n[:2]} {run(mb, f, h)[2]:.2f}" for n, f in sel))
    SRC["U4"] = 0.130
    print("-- I_sys 16 -> 30 mA (U1/U2/D2 scaled), h refitted")
    for k in ("U1", "U2", "D2"): SRC[k] *= 30/16
    hh = ma.fit(6.5, SRC, "U5")
    print(f" total {sum(SRC.values())*1e3:.0f} mW: h={hh:5.2f} | revB " + "  ".join(f"{n[:2]} {run(mb, f, hh)[2]:.2f}" for n, f in sel))
    for k in ("U1", "U2", "D2"): SRC[k] *= 16/30
    print("-- no edge loss, refitted")
    hh = ma.fit(6.5, SRC, "U5", edge=False); print(f" h={hh:.2f}")
elif mode == "kfr4":
    for k in (0.3, 0.8, 1.2):
        ma, h = fit_a(0.15, k); mb = th.Model(S + "/revb.kicad_pcb", 0.15, k)
        print(f" k_fr4={k}: h={h:5.2f} | revB " + "  ".join(f"{n[:2]} {run(mb, f, h)[2]:.2f}" for n, f in OPTS[:8]) + f" | c slot-filled {run(mb, OPTS[9][1], h)[2]:.2f}")
elif mode == "grid":
    h = 8.14
    for g in (0.3, 0.15, 0.075):
        ma = th.Model(S + "/reva.kicad_pcb", g); ra = ma.rise(ma.solve(h, SRC)[0], "U5")
        mb = th.Model(S + "/revb.kicad_pcb", g)
        print(f" grid {g}: revA U5 {ra:.3f} | revB " + "  ".join(f"{n[:2]} {run(mb, f, h)[2]:.3f}" for n, f in (OPTS[0], OPTS[3], OPTS[1], OPTS[6])))
