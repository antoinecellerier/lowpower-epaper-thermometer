#!/usr/bin/env python3
"""ngspice models of the rev B circuits that no rev A bench can show.

Usage: python3 verify/simulate.py [spi|unplug|gate|reverse|rf|buttons ...]

Part values are read from generator/circuit.py. Everything marked MODEL is an
assumption or a fit to a datasheet's typical figures, not a vendor model: use
the results to compare variants and to find gross faults, not as measurements.
"""
import math
import os
import re
import subprocess
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "generator"))
sys.dont_write_bytecode = True
import circuit  # noqa: E402

VALUE = {c["ref"]: c["value"] for c in circuit.COMPONENTS}


def val(ref):
    """Ohm, farad or henry from a value such as 4.7uF/50V, 10k or 0.47R 1%."""
    n, unit = re.match(r"([\d.]+)\s*([a-zA-Z]*)", VALUE[ref]).groups()
    return float(n) * {"p": 1e-12, "n": 1e-9, "u": 1e-6, "k": 1e3,
                       "M": 1e6}.get(unit[:1], 1.0)


# MODEL: AO3401A, fitted to 60 mOhm at -4.5 V and 85 mOhm at -2.5 V. VTO spans
# the datasheet's -0.5 to -1.3 V.
def pfet(name, vto=-0.9):
    return (f".model {name} VDMOS(pchan vto={vto} kp=13.9 rd=0.04 rs=0.001 rg=8 "
            f"cgdmax=120p cgdmin=30p cgs=590p cjo=80p is=1e-12 n=1.0 rb=0.05)")


# MODEL: SS14 (0.5 V at 1 A) and a small silicon clamp
DIODES = (".model SS14 D(is=3e-7 n=1.05 rs=0.09 cjo=110p)\n"
          ".model CLAMP D(is=1e-14 n=1.05 rs=1 cjo=3p)\n"
          ".model MBR D(is=1e-6 n=1.05 rs=0.25 cjo=100p)")
DERATE = 0.7  # MODEL: ceramic capacitance left at the working voltage


def spice(deck, signals, tran):
    """Run a transient; return time and one array per signal."""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "o.txt")
        with open(os.path.join(d, "x.cir"), "w") as fh:
            fh.write("* sim\n" + deck + "\n.options reltol=1e-3 method=gear\n"
                     f".control\ntran {tran}\nset wr_singlescale\n"
                     f"wrdata {out} {' '.join(signals)}\nquit\n.endc\n.end\n")
        r = subprocess.run(["ngspice", "-b", os.path.join(d, "x.cir")],
                           capture_output=True, text=True, timeout=60)
        if not os.path.exists(out):
            sys.exit(r.stdout[-2000:] + r.stderr[-2000:])
        a = np.loadtxt(out)
    return a[:, 0], [a[:, i + 1] for i in range(len(signals))]


def spi():
    """SCK and MOSI at 13.3 MHz: SSD2677 wants 30 ns of setup and of hold."""
    print("Panel SPI, 13.33 MHz, radio on the bus. SSD2677 minimum: 30 ns / 30 ns")
    print(f"{'driver':>7} {'edge':>5} {'panel':>6} {'skew':>5} | {'setup':>6} {'hold':>6} ns | "
          f"{'peak':>5} {'low':>5} V at panel | radio peak, low")
    # MODEL: 0.2 mm microstrip, 67 ohm and 6 ps/mm; 12 mm to the branch, 8 mm to
    # U7, 38 mm to J4 and 60 mm of panel tail; pins 5 pF (U7) and the panel's
    T = 75e-9
    # MODEL: the chip's default drive is 20 mA, under 33 ohm; the next step down is
    # 10 mA, under 66 ohm. Skew is MOSI late against SCK.
    for rout, edge, cp, skew in ((20, 1, 10, 0), (20, 2, 10, 0), (20, 3, 10, 0),
                                 (33, 1, 10, 0), (33, 2, 10, 0), (33, 2, 30, 0),
                                 (66, 1, 10, 0), (66, 2, 30, 0), (66, 2, 30, 5)):
        def track(a, b, length):  # LC sections of at most 10 mm
            k = max(1, round(length / 10))
            nodes = [a] + [f"{a}{b}{i}" for i in range(1, k)] + [b]
            c = length / k * 0.09
            return "\n".join(f"L{x}{y} {x} {y} {length / k * 0.4}n\nC{x}{y} {y} 0 {c}p"
                             for x, y in zip(nodes, nodes[1:]))

        def line(n, src):
            return "\n".join((f"R{n} {src} {n}0 {rout}", track(f"{n}0", f"{n}1", 12),
                              track(f"{n}1", f"{n}r", 8), f"C{n}r {n}r 0 5p",
                              track(f"{n}1", f"{n}p", 98), f"C{n}p {n}p 0 {cp}p",
                              f"R{n}d {n}1 0 100k"))
        deck = (f"Vck ck 0 pulse(0 3.3 {T/2} {edge}n {edge}n {T/2-edge*1e-9} {T})\n"
                f"Vda da 0 pulse(0 3.3 {skew*1e-9} {edge}n {edge}n {T-edge*1e-9} {2*T})\n"
                + line("k", "ck") + "\n" + line("d", "da"))
        t, (k, d, kr) = spice(deck, ["v(kp)", "v(dp)", "v(kr)"], "100p 1000n 0 200p")

        def cross(y, lv, up):
            s = (y[:-1] < lv) & (y[1:] >= lv) if up else (y[:-1] > lv) & (y[1:] <= lv)
            return t[1:][s]
        # datasheet reference levels: 20 % and 80 % of the supply
        lo, hi = 0.66, 2.64
        ck = cross(k, lo, True)
        ch = np.sort(np.r_[cross(d, hi, True), cross(d, lo, False)])
        st = np.sort(np.r_[cross(d, lo, True), cross(d, hi, False)])
        ck = ck[(ck > 300e-9) & (ck < 850e-9)]
        setup = min(c - ch[ch < c].max() for c in ck) * 1e9
        ckh = cross(k, hi, True)
        ckh = ckh[(ckh > 300e-9) & (ckh < 850e-9)]
        hold = min(st[st > c].min() - c for c in ckh) * 1e9
        print(f"{rout:5d} R {edge:2d} ns {cp:3d} pF {skew:3d} ns | {setup:6.1f} {hold:6.1f}    | "
              f"{k.max():5.2f} {k.min():5.2f}            | {kr.max():.2f}, {kr.min():.2f}")


def unplug():
    """USB pulled out: how low VSYS and 3V3 go until Q1 conducts."""
    cb = (val("C5") + val("C30")) * DERATE
    cs = (val("C1") + val("C2")) * DERATE
    print("USB unplug, cell with 0.2 ohm in series. Brown-out reset at 2.51 V")
    print(f"{'R5':>5} {'cell':>5} {'load':>5} {'Vth':>5} | {'lowest VSYS':>11} "
          f"{'lowest 3V3':>10} | below cell - 0.3 V for")
    for r5 in (100e3, val("R5")):
        for cell, load, vto in ((3.7, 0.03, -0.9), (3.7, 0.1, -0.9), (3.7, 0.33, -0.9),
                                (3.5, 0.1, -0.9), (3.5, 0.33, -0.9), (3.7, 0.1, -1.3), (3.7, 0.1, -0.5)):
            deck = (pfet("PF", vto) + "\n" + DIODES + f"""
Vusb u 0 5
Sw u vbus ctl 0 sw
Vctl ctl 0 pwl(0 1 5m 1 5.001m 0)
.model sw sw(vt=0.5 ron=0.05 roff=100meg)
Cb vbus 0 {cb}
R5 vbus 0 {r5}
R22 vbus 0 {val('R22') + val('R23')}
D2 vbus vsys SS14
Vcell c 0 {cell}
Rc c vbat 0.2
Cv vbat 0 {val('C6')*DERATE}
M1 vbat vbus vsys PF
Cs vsys 0 {cs}
B1 vsys 0 i=({load}*(v(vsys)>1 ? 1 : v(vsys)))
""")
            t, (v,) = spice(deck, ["v(vsys)"], "20u 700m 0 50u")
            on = t > 5e-3
            low = v[on].min()
            under = np.sum(np.diff(t[on]) * (v[on][1:] < cell - 0.3))
            # MODEL: RT9080 dropout 0.5 ohm
            print(f"{r5/1e3:4.0f}k {cell:5.1f} {load*1e3:4.0f}mA {vto:5.1f} | "
                  f"{low:9.2f} V {min(3.3, low - 0.5*load):8.2f} V | {under*1e3:6.0f} ms")


def gate():
    """EPD_VCC switch-on: inrush and the dip on 3V3."""
    bank = sum(val(r) for r in ("C3", "C4", "C7", "C8", "C32", "C12", "C13",
                                "C31", "C33")) * DERATE
    print("Panel supply switch-on")
    print(f"{'R12':>5} {'Vth':>5} {'regulator':>10} | {'peak current':>12} "
          f"{'3V3 dip':>8} {'final gate drive':>17}")
    for r12 in (val("R12"), 100e3):
        for vto in (-0.5, -0.9, -1.3):
            for name, reg in (("slow", "L1 r v33 2u\nRr s r 0.3"),
                              ("absent", "Rr s v33 1k")):
                deck = (pfet("PF", vto) + "\n" + DIODES + f"""
Vs s 0 3.3
{reg}
Cb v33 b {bank}
Rb b 0 5m
Ven en 0 pwl(0 3.3 200u 3.3 200.1u 0)
R24 en g {val('R24')}
R12 v33 g {r12}
C28 v33 g {val('C28')}
Vm v33 a 0
M2 e g a PF
C14 e x {(val('C14') + val('C15'))*DERATE}
Rx x 0 5m
L1x e sw {val('L1')}
D4 sw p MBR
C17 p 0 {val('C17')*DERATE}
Re e 0 20k
Rp p 0 20k
""")
                t, (i, v, g) = spice(deck, ["i(Vm)", "v(v33)", "v(g)"],
                                     "0.2u 3m 0 0.5u")
                m = t > 190e-6
                print(f"{r12/1e3:4.0f}k {vto:5.1f} {name:>10} | {i[m].max():10.2f} A "
                      f"{(v[m][0]-v[m].min())*1e3:5.0f} mV {g[-1]-v[-1]:14.2f} V")


def reverse():
    """A cell plugged in backwards, with USB out and in."""
    print("Reversed cell at J1, 0.2 ohm in series")
    for name, usb in (("USB out", False), ("USB in", True)):
        for cell in (3.0, 3.7, 4.2):
            # MODEL: charger as 10 mA (precharge), then 100 mA above 2.9 V, to 4.2 V
            chg = ("Bc 0 vbat i=(v(vbat)>4.2 ? 0 : (v(vbat)>2.9 ? 0.1 : 0.01))"
                   if usb else "")
            deck = (pfet("PF") + "\n" + DIODES + f"""
Vcell 0 cn pwl(0 0 1m 0 1.1m {cell})
Rc cn bat 0.2
M6 bat 0 vbat PF
C6 vbat 0 {val('C6')*DERATE}
Rl vbat 0 1meg
{chg}
""")
            t, (vb, ic) = spice(deck, ["v(vbat)", "i(Vcell)"], "10u 60m 0 50u")
            print(f"  {name:7s} cell {cell:.1f} V: VBAT settles at {vb[-1]:6.2f} V "
                  f"(lowest {vb.min():6.2f}), cell current {abs(ic[-1])*1e3:6.2f} mA")


def _rf(f, p, ant=50.0, cx=0.0, ql=30.0, qc=200.0):
    """ABCD chain RFIO -> antenna; returns input impedance and |V_ant/V_in|."""
    w = 2 * np.pi * f
    w0 = 2 * np.pi * 868.35e6

    def zl(L):  # series loss grows with the root of the frequency
        return 1j * w * L + w0 * L / ql * np.sqrt(w / w0)

    def zc(C):
        return 1 / (1j * w * C) + 1 / (w0 * C * qc)

    def ser(z):
        return np.array([[1, z], [0, 1]])

    def sh(z):
        return np.array([[1, 0], [1 / z, 1]])
    m = (ser(zl(p["L3"])) @ sh(zl(p["L4"]) + zc(p["C36"])) @ sh(zc(p["C39"]))
         @ ser(zc(p["C40"])) @ ser(zl(p["L5"])) @ sh(zc(p["C41"])) @ ser(zl(p["L6"]))
         @ sh(zc(p["C42"] + cx)))
    a, b, c, d = m.ravel()
    return (a * ant + b) / (c * ant + d), ant / (a * ant + b)


def rf():
    """Antenna network: loss, harmonics, tolerance, plane capacitance at AE1."""
    refs = ("L3", "L4", "L5", "L6", "C36", "C39", "C40", "C41", "C42")
    nom = {r: val(r) for r in refs}
    f0 = 868.35e6
    z0, _ = _rf(f0, nom)

    def power(f, p, **k):
        """Power into the antenna, relative to all the source can give.
        MODEL: the source is matched to the nominal network at f0, and stays
        the same resistance at the harmonics."""
        zin, g = _rf(f, p, **k)
        zs = np.conj(z0) if abs(f - f0) < 5e7 else z0.real
        ant = k.get("ant", 50.0)
        v = zin / (zin + zs)
        return 10 * np.log10(abs(v * g) ** 2 * (1 / ant).real * 4 * z0.real
                             if np.isreal(ant) else
                             abs(v * g) ** 2 * (1 / ant).real * 4 * z0.real)
    base = power(f0, nom)
    print(f"Antenna network at 868.35 MHz, 50 ohm antenna: the chip sees "
          f"{z0.real:.0f}{z0.imag:+.0f}j ohm, {base:.2f} dB of loss in the parts")
    for n in (2, 3, 4, 5):
        print(f"  harmonic {n}: {power(n * f0, nom) - base:6.1f} dB against the carrier")
    print("  extra shunt capacitance at the antenna node, change in power:")
    for cx in (0.5, 1, 1.5, 2, 3):
        print(f"    {cx:3.1f} pF: {power(f0, nom, cx=cx*1e-12) - base:6.2f} dB")
    rng = np.random.default_rng(1)
    r = []
    for _ in range(4000):
        p = {k: v * (1 + rng.uniform(-0.05, 0.05)) for k, v in nom.items()}
        r.append(power(f0, p, cx=1e-12) - base)
    print(f"  every part +/-5 %, 1 pF added, 4000 draws: median {np.median(r):.2f} dB, "
          f"worst {min(r):.2f} dB")
    for vswr in (2, 3, 5):
        g = (vswr - 1) / (vswr + 1)
        q = [power(f0, nom, ant=50 * (1 + g * np.exp(1j * a)) / (1 - g * np.exp(1j * a)))
             - base for a in np.linspace(0, 2 * np.pi, 72, endpoint=False)]
        print(f"  antenna off by VSWR {vswr}: {max(q):5.2f} to {min(q):6.2f} dB")


def buttons():
    """BTN voltages with 1 % resistors, 10 000 draws, 3V3 within 2 %."""
    rng = np.random.default_rng(2)
    n = 10000

    def r(ref):
        return val(ref) * (1 + rng.uniform(-0.01, 0.01, n))
    v33 = 3.3 * (1 + rng.uniform(-0.02, 0.02, n))
    up, a, b, c = r("R26"), r("R27"), r("R28"), r("R29")
    con = rng.uniform(0, 100, n)  # MODEL: contact resistance
    leak = rng.uniform(-1e-6, 1e-6, n)  # MODEL: pin and board leakage

    def out(*rs):
        g = sum(1 / (x + con) for x in rs)
        return (v33 / up + leak) / (1 / up + g) * 1e3
    print("Button line, mV (min to max). A deep-sleep wake needs under 825 mV")
    for name, rs in (("MODE", (c,)), ("MINUS", (a,)), ("PLUS", (b,)),
                     ("MINUS + PLUS", (a, b)), ("MODE + PLUS", (c, b))):
        v = out(*rs)
        print(f"  {name:13s} {np.median(v):6.0f}   {v.min():6.0f} to {v.max():6.0f}")


ALL = {f.__name__: f for f in (spi, unplug, gate, reverse, rf, buttons)}
if __name__ == "__main__":
    for name in sys.argv[1:] or ALL:
        ALL[name]()
        print()
