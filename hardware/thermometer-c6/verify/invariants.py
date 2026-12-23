#!/usr/bin/env python3
"""Independent design invariants, hand-written from the design doc (REV-B.md /
plan) and checked against the EXPORTED netlist — not against circuit.py.
This closes the loop where a circuit.py mistake would satisfy its own golden
file: these assertions restate the design intent from first principles.
"""

import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "generator"))
sys.path.insert(0, HERE)

from check_netlist import load_netlist, load_components  # noqa: E402

FAIL = []


def net_of(nets, ref, pin):
    for name, pins in nets.items():
        if (ref, str(pin)) in pins:
            return name
    return None


def check(desc, cond):
    if cond:
        print(f"  ok: {desc}")
    else:
        print(f"FAIL: {desc}")
        FAIL.append(desc)


def main():
    nets = load_netlist(sys.argv[1])
    comps = load_components(sys.argv[1])

    def N(ref, pin):
        return net_of(nets, ref, pin)

    def V(ref):
        return comps.get(ref, {}).get("value", "<absent>")

    def dnp(ref):
        return comps.get(ref, {}).get("dnp", False)

    def unconnected(ref, pin):
        n = N(ref, pin)
        return n is None or n.startswith("unconnected-")

    # --- power tree -----------------------------------------------------
    check("Reverse-battery P-FET: JST+ on drain, system VBAT on source, gate "
          "grounded",
          N("J1", 1) == N("Q6", 3) and N("Q6", 2) == N("U4", 3)
          and N("Q6", 1) == "GND" and N("J1", 1) != N("Q6", 2))
    check("LDO input is VSYS (load-share node), not raw battery",
          N("U2", 1) == N("Q1", 2) == N("D2", 1) and N("U2", 1) != N("J1", 1))
    check("LDO EN tied to VIN", N("U2", 3) == N("U2", 1))
    check("Load-share P-FET: drain on VBAT, source on VSYS, gate on VBUS",
          N("Q1", 3) == N("U4", 3) and N("Q1", 2) == N("U2", 1)
          and N("Q1", 1) == N("U4", 4))
    check("Load-share gate pull-down R5 between VBUS-gate net and GND",
          N("R5", 1) == N("Q1", 1) and N("R5", 2) == "GND")
    check("Schottky D2: anode on VBUS, cathode on VSYS",
          N("D2", 2) == N("U4", 4) and N("D2", 1) == N("U2", 1))
    check("Charger BAT pin and its 4.7uF sit on system-side VBAT with divider",
          N("U4", 3) == N("C6", 1) == N("Q4", 2))
    check("Charger VDD pin has its own 4.7uF to GND (C30), same part as the "
          "VBUS bulk cap C5",
          N("C30", 1) == N("U4", 4) == N("J3", "A4") and N("C30", 2) == "GND"
          and V("C30") == "4.7uF/50V" == V("C5")
          and comps["C30"]["lcsc"] == comps["C5"]["lcsc"] == "C98192"
          and comps["C30"]["footprint"] == comps["C5"]["footprint"])
    check("Charger PROG: U4 pin 5 through R3 to GND, nothing else on the node",
          nets.get(N("U4", 5), set()) == {("U4", "5"), ("R3", "1")}
          and N("R3", 2) == "GND")
    check("Charge current 100mA: R3 = 10k (MCP73831 IREG = 1000V/R, 0.25C for "
          "a 400-500mAh pouch)",
          V("R3") == "10k")
    check("LDO output on +3V3 with 10uF + 100nF caps to GND",
          N("U2", 5) == "+3V3" and N("C3", 1) == "+3V3" and N("C4", 1) == "+3V3"
          and N("C3", 2) == "GND" and N("C4", 2) == "GND"
          and V("C3") == "10uF" and V("C4") == "100nF")

    # --- USB ------------------------------------------------------------
    check("CC1/CC2 each have their own 5.1k to GND",
          N("J3", "A5") == N("R1", 1) and N("J3", "B5") == N("R2", 1)
          and N("R1", 2) == "GND" and N("R2", 2) == "GND"
          and N("J3", "A5") != N("J3", "B5"))
    check("USB D-: connector pins A7/B7 into ESD pin 1; ESD pin 6 to GPIO12 "
          "(flow-through — the USBLC6 symbol joins the line internally)",
          N("J3", "A7") == N("J3", "B7") == N("U3", 1)
          and N("U3", 6) == N("U1", 17) and N("U3", 1) != N("U3", 6))
    check("USB D+: connector pins A6/B6 into ESD pin 3; ESD pin 4 to GPIO13",
          N("J3", "A6") == N("J3", "B6") == N("U3", 3)
          and N("U3", 4) == N("U1", 18) and N("U3", 3) != N("U3", 4))
    check("Charge LED powered from VBUS (not battery)",
          N("R4", 1) == N("J3", "A4") and N("D1", 1) == N("U4", 1))
    check("VBUS sense: 100k/100k from VBUS to GPIO4 (pin 9), nothing else on "
          "the tap, zero drain with USB absent",
          N("R22", 1) == N("J3", "A4")
          and nets.get(N("U1", 9), set()) == {("U1", "9"), ("R22", "2"), ("R23", "1")}
          and N("R23", 2) == "GND")
    check("VBUS TVS (DNP) clamps VBUS to GND",
          N("D7", 1) == N("J3", "A4") and N("D7", 2) == "GND")

    # --- MCU support ----------------------------------------------------
    check("EN has pull-up to 3V3, RC cap to GND, reset button to GND",
          N("R6", 2) == N("U1", 8) == N("C9", 1) == N("SW1", 1)
          and N("R6", 1) == "+3V3" and N("C9", 2) == "GND" and N("SW1", 2) == "GND")
    check("BOOT button on GPIO9 (pin 23) with 10k pull-up to 3V3",
          N("SW2", 1) == N("U1", 23) == N("R7", 2) and N("R7", 1) == "+3V3"
          and N("SW2", 2) == "GND")
    check("32k crystal on GPIO0/GPIO1 (module pins 12/13) with load caps to GND",
          N("Y1", 1) == N("U1", 12) == N("C10", 1)
          and N("Y1", 2) == N("U1", 13) == N("C11", 1)
          and N("C10", 2) == "GND" and N("C11", 2) == "GND")
    check("Status LED on GPIO15 (pin 20) — NOT on strap GPIO8/GPIO9 (pins 22/23)",
          N("R8", 1) == N("U1", 20) and N("D3", 2) == N("R8", 2)
          and N("D3", 1) == "GND")
    check("GPIO8 (pin 22) carries a 10k pull-up to 3V3 (strap high so "
          "BOOT-held reset enters download mode), the radio's NSS, an "
          "input that cannot pull the strap low, and bench pad TP14",
          nets.get(N("U1", 22), set()) ==
          {("U1", "22"), ("R25", "2"), ("U7", "18"), ("TP14", "1")}
          and N("R25", 1) == "+3V3")

    # --- 868MHz radio (acova-x2d docs/integration-hardware.md, Rev B) ----
    # SX1231H pin numbers are from its datasheet (rev 1, table 1); the part
    # values from the +13dBm reference design (figure 41, table 32, 868MHz).
    check("Radio supply: VBAT1 and VBAT2 (pins 1, 13) on the always-on 3V3 "
          "rail, each with 100nF; GND pins 14, 20, 22 and the exposed pad on "
          "GND; a 10uF bulk capacitor on the rail",
          N("U7", 1) == "+3V3" and N("U7", 13) == "+3V3"
          and all(N("U7", p) == "GND" for p in (14, 20, 22, 25))
          and all(N(c, 1) == "+3V3" and N(c, 2) == "GND"
                  for c in ("C31", "C33", "C32"))
          and V("C31") == "100nF" and V("C33") == "100nF"
          and V("C32") == "10uF")
    check("Radio regulators: VR_ANA (pin 2) and VR_DIG (pin 3) each carry "
          "100nF to GND and nothing else",
          nets.get(N("U7", 2), set()) == {("U7", "2"), ("C34", "1")}
          and nets.get(N("U7", 3), set()) == {("U7", "3"), ("C35", "1")}
          and N("C34", 2) == "GND" and N("C35", 2) == "GND"
          and V("C34") == "100nF" and V("C35") == "100nF")
    check("Radio crystal: 32MHz across XTA/XTB (pins 4, 5), 15pF from each "
          "to GND, case pads grounded",
          {N("Y2", 1), N("Y2", 3)} == {N("U7", 4), N("U7", 5)}
          and N("U7", 4) != N("U7", 5)
          and len(nets.get(N("U7", 4), set())) == 3
          and len(nets.get(N("U7", 5), set())) == 3
          and N("C37", 1) == N("U7", 4) and N("C38", 1) == N("U7", 5)
          and N("C37", 2) == "GND" and N("C38", 2) == "GND"
          and N("Y2", 2) == "GND" and N("Y2", 4) == "GND"
          and V("C37") == "15pF" and V("C38") == "15pF"
          and V("Y2").startswith("32MHz"))
    check("Radio SPI: SCK (15) and MOSI (17) share the panel's GPIO19 and "
          "GPIO18 (U1 pins 25, 24), MISO (16) on GPIO16 (U1 pin 31) with "
          "bench pad TP8",
          N("U7", 15) == N("U1", 25) == N("J4", 13)
          and N("U7", 17) == N("U1", 24) == N("J4", 14)
          and nets.get(N("U1", 31), set()) ==
          {("U1", "31"), ("TP8", "1"), ("U7", "16")})
    check("Shared SCK and MOSI each carry a 100k pull-down",
          N("R30", 1) == N("U7", 15) and N("R31", 1) == N("U7", 17)
          and N("R30", 2) == "GND" and N("R31", 2) == "GND"
          and V("R30") == "100k" and V("R31") == "100k")
    check("GPIO3 (pin 6, a low-power pin) reaches bench pad TP9 and the "
          "radio's DIO0 (pin 7), crossing the module pad column through NC "
          "pad 21, and nothing else",
          nets.get(N("U1", 6), set()) ==
          {("U1", "6"), ("U1", "21"), ("TP9", "1"), ("U7", "7")})
    check("Radio RESET (pin 6) goes to bench pad TP11 and nothing else; "
          "DIO2 (pin 9) to TP15 and nothing else; DIO1, DIO3..DIO5, RXTX "
          "and PA_BOOST are unconnected",
          nets.get(N("U7", 6), set()) == {("U7", "6"), ("TP11", "1")}
          and nets.get(N("U7", 9), set()) == {("U7", "9"), ("TP15", "1")}
          and all(unconnected("U7", p) for p in (8, 10, 11, 12, 19, 23)))
    check("RF chain, chip to antenna: RFIO (21), 4.7nH series, 5.6pF shunt "
          "with a 33nH choke to VR_PA (24, 10nF to GND), 47pF series, then "
          "6.8nH / 8.2pF / 6.8nH / 6.8pF low-pass into the wire land AE1",
          nets.get(N("U7", 21), set()) == {("U7", "21"), ("L3", "1")}
          and nets.get(N("L3", 2), set()) ==
          {("L3", "2"), ("L4", "1"), ("C39", "1"), ("C40", "1")}
          and nets.get(N("U7", 24), set()) ==
          {("U7", "24"), ("L4", "2"), ("C36", "1")}
          and nets.get(N("C40", 2), set()) == {("C40", "2"), ("L5", "1")}
          and nets.get(N("L5", 2), set()) ==
          {("L5", "2"), ("C41", "1"), ("L6", "1")}
          and nets.get(N("L6", 2), set()) ==
          {("L6", "2"), ("C42", "1"), ("AE1", "1")}
          and all(N(c, 2) == "GND" for c in ("C36", "C39", "C41", "C42"))
          and (V("L3"), V("L4"), V("L5"), V("L6")) ==
          ("4.7nH", "33nH", "6.8nH", "6.8nH")
          and (V("C36"), V("C39"), V("C40"), V("C41"), V("C42")) ==
          ("10nF", "5.6pF", "47pF", "8.2pF", "6.8pF"))

    # --- buttons (one ADC ladder on GPIO5) ---------------------------------
    check("GPIO5 (pin 10) is the button line: 100k pull-up to 3V3 and the "
          "three ladder resistors, nothing else",
          nets.get(N("U1", 10), set()) ==
          {("U1", "10"), ("R26", "2"), ("R27", "1"), ("R28", "1"),
           ("R29", "1")}
          and N("R26", 1) == "+3V3" and V("R26") == "100k")
    check("Each button switches its own ladder resistor to GND: MINUS 10k, "
          "PLUS 22k, MODE 1k",
          all(nets.get(N(sw, 1), set()) == {(sw, "1"), (r, "2")}
              and N(sw, 2) == "GND" and V(sw) == name and V(r) == val
              for sw, r, name, val in (("SW3", "R27", "MINUS", "10k"),
                                       ("SW4", "R28", "PLUS", "22k"),
                                       ("SW5", "R29", "MODE", "1k"))))
    ladder = {"MODE": 1e3, "MINUS": 10e3, "PLUS": 22e3}
    volts = {k: 3.3 * r / (r + 100e3) for k, r in ladder.items()}
    check("Every button level is under the 0.25 x VDD wake-up limit "
          "(0.825V) and at least 0.2V from the next",
          max(volts.values()) < 0.825
          and min(b - a for a, b in zip(sorted(volts.values()),
                                        sorted(volts.values())[1:])) > 0.2)

    # --- sensor ---------------------------------------------------------
    check("BMP581 on LP I2C: SDA=GPIO6 (pin 15), SCL=GPIO7 (pin 16)",
          N("U5", 4) == N("U1", 15) and N("U5", 2) == N("U1", 16))
    check("Exactly one 4.7k pull-up to 3V3 on each of SDA/SCL",
          N("R10", 2) == N("U5", 4) and N("R11", 2) == N("U5", 2)
          and N("R10", 1) == "+3V3" and N("R11", 1) == "+3V3")
    check("BMP581 addr 0x47 strapping: SDO and CSB tied to VDDIO rail (3V3)",
          N("U5", 5) == "+3V3" and N("U5", 6) == "+3V3")
    check("BMP581 INT unconnected (firmware: int_en=1, int_od=0, drv=0)",
          unconnected("U5", 7))
    check("BMP581 supplies on always-on 3V3 (LP core reads during deep sleep)",
          N("U5", 1) == "+3V3" and N("U5", 10) == "+3V3")
    check("One sensor on the LP I2C bus: SDA/SCL carry only GPIO, BMP581, "
          "pull-up and bench pad",
          nets.get(N("U1", 15), set()) == {("U1", "15"), ("U5", "4"), ("R10", "2"), ("TP16", "1")}
          and nets.get(N("U1", 16), set()) == {("U1", "16"), ("U5", "2"), ("R11", "2"), ("TP17", "1")})

    # --- battery sense (high-side switched) ------------------------------
    check("Divider is high-side switched: P-FET source on VBAT, drain feeds top 100k",
          N("Q4", 2) == N("U4", 3) and N("Q4", 3) == N("R20", 1))
    check("Sense node: top 100k + bottom 100k + GPIO2 (pin 5) + "
          "sampling cap, nothing else",
          nets.get(N("U1", 5), set()) ==
          {("U1", "5"), ("R20", "2"), ("R21", "1"), ("C29", "1")})
    check("Bottom 100k grounds the divider directly (pin at 0V when off)",
          N("R21", 2) == "GND")
    check("P-gate pulled to VBAT (off) and pulled low by 2N7002 drain",
          N("R18", 1) == N("Q4", 2) and N("R18", 2) == N("Q4", 1) == N("Q5", 3))
    check("VDIV_EN = GPIO14 (pin 19) with 100k pull-down (off in deep sleep)",
          N("Q5", 1) == N("U1", 19) == N("R19", 1) and N("R19", 2) == "GND"
          and N("Q5", 2) == "GND")
    check("VDIV_EN crosses the module pad row through NC pad 7",
          N("U1", 7) == N("U1", 19))

    # --- EPD gate + booster ----------------------------------------------
    check("EPD gate P-FET: source 3V3, drain EPD_VCC; GPIO17 (pin 30) drives "
          "through the R24/C28 soft-start (~100us ramp)",
          N("Q2", 2) == "+3V3" and N("Q2", 3) == N("L1", 1)
          and N("Q2", 1) == N("R24", 1) == N("C28", 2)
          and N("R24", 2) == N("U1", 30) and N("C28", 1) == "+3V3"
          and N("Q2", 1) != N("U1", 30))
    check("Gate pull-up 10k to 3V3 -> panel OFF at reset/deep-sleep",
          N("R12", 2) == N("Q2", 1) and N("R12", 1) == "+3V3")
    check("Panel RST pull-up goes to EPD_VCC, NOT 3V3",
          N("R17", 1) == N("Q2", 3) and N("R17", 2) == N("J4", 10)
          and N("R17", 1) != "+3V3")
    check("Panel CS pull-up is 100k to EPD_VCC, NOT 3V3: CS follows the "
          "panel's own rail when firmware releases it",
          N("R32", 1) == N("Q2", 3) and N("R32", 2) == N("J4", 12)
          and N("R32", 1) != "+3V3" and V("R32") == "100k")
    check("Booster runs from gated EPD_VCC: inductor + panel VDDIO/VCI",
          N("L1", 1) == N("J4", 15) == N("J4", 16) == N("Q2", 3))
    check("Boost switch: FET drain on SW node with the inductor wired direct, "
          "D4 anode, pump cap",
          N("Q3", 3) == N("L1", 2) == N("D4", 2) == N("C16", 1))
    check("GDR drives boost FET gate, 10k bleed to GND, panel pin 2",
          N("Q3", 1) == N("J4", 2) == N("R13", 1) and N("R13", 2) == "GND")
    check("RESE: FET source to panel pin 3, one sense resistor wired direct to "
          "GND",
          N("Q3", 2) == N("J4", 3) == N("R14", 1) and N("R14", 2) == "GND"
          and nets.get(N("Q3", 2), set()) == {("Q3", "2"), ("J4", "3"), ("R14", "1")})
    check("PREVGH: D4 cathode + storage cap + panel pin 21",
          N("D4", 1) == N("C17", 1) == N("J4", 21) and N("C17", 2) == "GND")
    check("Negative pump: SW -> C16 -> node with D5 anode (clamp to GND) + D6 cathode",
          N("C16", 2) == N("D5", 2) == N("D6", 1) and N("D5", 1) == "GND")
    check("PREVGL: D6 anode + storage cap + panel pin 23",
          N("D6", 2) == N("C18", 1) == N("J4", 23) and N("C18", 2) == "GND")
    check("BS (panel pin 8) tied to GND -> 4-wire SPI",
          N("J4", 8) == "GND")

    # --- FPC pin map (transcribed from DESPI-C02) ------------------------
    check("FPC 9..14 = BUSY,RES,D/C,CS,SCLK,SDI to GPIO23,22,21,20,19,18",
          N("J4", 9) == N("U1", 29) and N("J4", 10) == N("U1", 28)
          and N("J4", 11) == N("U1", 27) and N("J4", 12) == N("U1", 26)
          and N("J4", 13) == N("U1", 25) and N("J4", 14) == N("U1", 24))
    check("Panel storage caps on 4,5,18,19,20,22,24 (VGL,VGH,VDD,VPP,VSH,VSL,VCOM)",
          N("J4", 4) == N("C19", 1) and N("J4", 5) == N("C20", 1)
          and N("J4", 18) == N("C21", 1) and N("J4", 19) == N("C22", 1)
          and N("J4", 20) == N("C23", 1) and N("J4", 22) == N("C24", 1)
          and N("J4", 24) == N("C25", 1))
    check("Panel VSS (17) on GND; pins 1,6,7 unconnected",
          N("J4", 17) == "GND" and unconnected("J4", 1)
          and unconnected("J4", 6) and unconnected("J4", 7))

    # --- bench pads (decision 2026-11-12) ----------------------------------
    tps = {r for r in comps if r.startswith("TP")}
    check("Exactly nineteen test points, TP1..TP19",
          tps == {f"TP{i}" for i in range(1, 20)})
    check("TP10 is the 3V3 pad",
          N("TP10", 1) == "+3V3")
    check("TP1 and TP2 are GND anchors",
          N("TP1", 1) == "GND" and N("TP2", 1) == "GND")
    check("Panel bus pads: TP3 BUSY and TP4 D/C, each net carrying only its "
          "GPIO, its FPC pin and its pad; TP5 CS, which also carries its "
          "pull-up; TP6 SCLK and TP7 SDI, which also carry the radio pin and "
          "a pull-down",
          all(nets.get(N(tp, 1), set()) ==
              {("U1", str(u1)), ("J4", str(j4)), (tp, "1")}
              for tp, u1, j4 in (("TP3", 29, 9), ("TP4", 27, 11)))
          and nets.get(N("TP5", 1), set()) ==
          {("U1", "26"), ("J4", "12"), ("TP5", "1"), ("R32", "2")}
          and all(nets.get(N(tp, 1), set()) ==
                  {("U1", str(u1)), ("J4", str(j4)), (tp, "1"),
                   ("U7", str(u7)), (r, "1")}
                  for tp, u1, j4, u7, r in (("TP6", 25, 13, 15, "R30"),
                                            ("TP7", 24, 14, 17, "R31"))))
    check("Panel RES (FPC pin 10): GPIO22, FPC pin, pull-up and bench pad "
          "TP13 only",
          nets.get(N("J4", 10), set()) ==
          {("U1", "28"), ("J4", "10"), ("R17", "2"), ("TP13", "1")})
    check("TP12 is the switched panel rail EPD_VCC",
          N("TP12", 1) == N("Q2", 3))
    check("TP14 is the radio's chip select: the net of the SX1231H's NSS "
          "pin (18)",
          N("TP14", 1) == N("U7", 18))
    check("TP18 is on the panel gate line (GPIO17, RXD0) and TP19 on the "
          "status LED line (GPIO15)",
          N("TP18", 1) == N("U1", 30) and N("TP19", 1) == N("U1", 20))
    check("Test points are bare 1.5mm pads: no LCSC part, out of the BOM, "
          "not DNP",
          all(comps[r]["footprint"] == "local:TestPoint_Pad_D1.5mm_Bare"
              and not comps[r]["lcsc"] and comps[r]["exclude_from_bom"]
              and not comps[r]["dnp"] for r in tps))
    check("Mounting holes H1/H2 carry no net",
          N("H1", 1) is None and N("H2", 1) is None)

    # --- component values (datasheet-derived, read from the exported -------
    # --- netlist's components section, not from circuit.py) ----------------
    check("EN reset RC = 10k + 1uF (Espressif C6 HDG CHIP_PU recommendation)",
          V("R6") == "10k" and V("C9") == "1uF")
    check("BOOT pull-up R7 = 10k", V("R7") == "10k")
    check("GPIO8 pull-up R25 = 10k, same part as R7",
          V("R25") == "10k" and comps["R25"]["lcsc"] == comps["R7"]["lcsc"])
    check("32k load caps = 20pF each (FC-135 CL 12.5pF, 2*(CL-~2.5pF stray))",
          V("C10") == "20pF" and V("C11") == "20pF")
    check("I2C pull-ups = 4.7k to the always-on rail",
          V("R10") == "4.7k" and V("R11") == "4.7k")
    check("USB-C CC pull-downs = 5.1k (UFP Rd)",
          V("R1") == "5.1k" and V("R2") == "5.1k")
    check("Battery divider = matched 100k 1% pair (VBAT/2 into the ADC)",
          V("R20") == "100k 1%" and V("R21") == "100k 1%")
    check("Divider switch + VBUS sense resistors 100k, Q1 gate pull-down 10k",
          V("R18") == "100k" and V("R19") == "100k"
          and V("R22") == "100k" and V("R23") == "100k" and V("R5") == "10k")
    check("EPD gate: 10k pull-up, 10k series + 10nF soft-start (~100us ramp)",
          V("R12") == "10k" and V("R24") == "10k" and V("C28") == "10nF")
    check("RESE = 0.47R 1% (DESPI-C02 value)",
          V("R14") == "0.47R 1%")
    check("Boost inductor L1 = 10uH (DESPI-C02 value)",
          V("L1").startswith("10uH"))
    check("Every cap that can see boost rails is 50V-rated "
          "(VGH/VGL reach ~±20V; DESPI reference used 25V)",
          all(V(r) == "4.7uF/50V" for r in
              ("C16", "C17", "C18", "C19", "C20", "C23", "C24"))
          and all(V(r) == "1uF/50V" for r in ("C21", "C22", "C25")))
    check("Sensor U5 BMP581 fitted", not dnp("U5"))
    check("DNP roster: R9 crystal bias, D7 VBUS TVS — everything else populated",
          {r for r, c in comps.items() if c["dnp"]} == {"R9", "D7"})

    print()
    if FAIL:
        print(f"invariants: {len(FAIL)} FAILURES")
        sys.exit(1)
    print("invariants: all passed")


if __name__ == "__main__":
    main()
