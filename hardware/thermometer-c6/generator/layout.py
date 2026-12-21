"""Authored schematic layout: per-component placement and drawn wire routes.

Coordinates are zone-relative millimetres on the 1.27 mm grid. Rotations are
KiCad instance rotations (0/90/180/270, no mirror). Wire routes list nodes:
"REF.PIN" resolves to the pin's exact connection point; (x, y) tuples are
waypoints. Unaligned consecutive nodes get one auto L-bend (horizontal
first). Pins not covered by any route fall back to a stub + global label
(or power symbol) — that is deliberate for cross-zone signals (MCU GPIOs,
FPC control pins) and for GND/3V3/VBUS rail pins.

Inside a zone, parts are joined by wire. generate.py fails when two parts of
one net share a zone and both take the net from a fallback label. A net that
never leaves its zone is named "~..." in circuit.py (anonymous, no label,
must be fully routed), unless a doc or a proof cites its name: then it keeps
the name and carries one authored label at a wire end.

Component orientation cheat sheet (sheet space, y down):
  R/C/L rot0: pin1 top, pin2 bottom;  rot90: pin1 left;  rot270: pin1 right
  LED/diode rot0: K left, A right;  rot90: A top, K bottom (flow downward)
  SOT-23 FET rot0: G left, D top, S bottom;  rot180: G right, S top, D bottom
    rot90: D left, S right, G bottom
  Conn_01xN rot0: pins on the left, pin1 topmost;  rot180: pins right,
    pin1 bottommost
"""

A = "A: Battery input"
B = "B: 3V3 LDO"
C = "C: USB-C + charger"
D = "D: ESP32-C6"
E = "E: BMP581"
F = "F: EPD power gate"
G = "G: EPD booster"
H = "H: EPD FPC"
I = "I: Battery sense"
J = "J: Mounting holes"
K = "K: Bench pads"
L = "L: 868MHz radio"
M = "M: Buttons"

ZONES = (A, B, C, D, E, F, G, H, I, J, K, L, M)

# Sheet arrangement: rows top to bottom; each row lists columns left to
# right, and a tuple stacks zones top to bottom in one column. The generator
# heads each zone with its title, fits the frame to the content and packs
# the frames (generate.py pack_zones), so a zone's origin is arbitrary.
PAPER = "A2"
SHEET = [
    [(A, B), C, D],
    [G, H, (F, I), (E, J), K],
    [L, M],
]

PLACE = {
    # ---- A ----
    "J1": (A, 12.7, 17.78, 180),
    "Q6": (A, 25.4, 20.32, 90),
    # ---- B ----
    "U2": (B, 33.02, 15.24, 0),
    "C1": (B, 8.89, 21.59, 0),
    "C2": (B, 15.24, 21.59, 0),
    "C3": (B, 48.26, 21.59, 0),
    "C4": (B, 58.42, 21.59, 0),
    # ---- C ----
    "J3": (C, 17.78, 38.1, 0),
    "R1": (C, 45.72, 19.05, 180),
    "R2": (C, 50.8, 19.05, 180),
    "U3": (C, 55.88, 35.56, 0),
    "C5": (C, 111.76, 20.32, 0),
    "R22": (C, 116.84, 58.42, 0),
    "R23": (C, 116.84, 69.85, 0),
    "D7": (C, 130.81, 20.32, 270),
    "U4": (C, 48.26, 68.58, 0),
    "R3": (C, 33.02, 77.47, 0),
    "C6": (C, 77.47, 73.66, 0),
    "C30": (C, 38.1, 58.42, 0),
    "R4": (C, 99.06, 20.32, 0),
    "D1": (C, 99.06, 30.48, 90),
    "D2": (C, 86.36, 17.78, 180),
    "Q1": (C, 76.2, 30.48, 90),
    "R5": (C, 80.01, 41.91, 0),
    # ---- D ----
    "U1": (D, 35.56, 45.72, 0),
    "C7": (D, 55.88, 88.9, 0),
    "C8": (D, 62.23, 88.9, 0),
    "R6": (D, 88.9, 24.13, 0),
    "C9": (D, 95.25, 36.83, 0),
    "SW1": (D, 101.6, 36.83, 270),
    "R7": (D, 88.9, 55.88, 0),
    "SW2": (D, 101.6, 68.58, 270),
    "R25": (D, 114.3, 55.88, 0),
    "R8": (D, 88.9, 81.28, 0),
    "D3": (D, 88.9, 91.44, 90),
    "Y1": (D, 25.4, 88.9, 0),
    "C10": (D, 10.16, 96.52, 0),
    "C11": (D, 40.64, 96.52, 0),
    "R9": (D, 19.05, 101.6, 90),
    # ---- E ----
    "U5": (E, 25.4, 25.4, 0),
    "R10": (E, 55.88, 8.89, 0),
    "R11": (E, 48.26, 8.89, 0),
    "C12": (E, 17.78, 50.8, 0),
    "C13": (E, 33.02, 50.8, 0),
    # ---- F ----
    "Q2": (F, 25.4, 20.32, 180),
    "R12": (F, 35.56, 16.51, 0),
    "R24": (F, 41.91, 20.32, 90),
    "C28": (F, 31.75, 13.97, 0),
    "C14": (F, 27.94, 36.83, 0),
    "C15": (F, 34.29, 36.83, 0),
    # ---- G ----
    "L1": (G, 27.94, 15.24, 90),
    "Q3": (G, 43.18, 35.56, 0),
    "R13": (G, 27.94, 39.37, 0),
    "R14": (G, 45.72, 50.8, 0),
    "C16": (G, 50.8, 20.32, 0),
    "D4": (G, 57.15, 15.24, 180),
    "D5": (G, 54.61, 30.48, 90),
    "D6": (G, 72.39, 26.67, 0),
    "C17": (G, 86.36, 11.43, 180),
    "C18": (G, 86.36, 30.48, 0),
    # ---- H ----
    # Panel caps hang below the connector as a comb: each rail runs left
    # to its own column, upper pins outermost so no two runs cross.
    "J4": (H, 77.47, 40.64, 0),
    "C19": (H, 45.72, 24.13, 0),
    "C20": (H, 55.88, 26.67, 0),
    "C21": (H, 1.27, 78.74, 0),
    "C22": (H, 17.78, 78.74, 0),
    "C23": (H, 34.29, 78.74, 0),
    "C24": (H, 52.07, 78.74, 0),
    "C25": (H, 69.85, 78.74, 0),
    "R17": (H, 34.29, 34.29, 0),
    "R32": (H, 13.97, 36.83, 0),
    # ---- I ----
    "Q4": (I, 25.4, 15.24, 180),
    "R18": (I, 36.83, 8.89, 0),
    "Q5": (I, 52.07, 26.67, 0),
    "R19": (I, 46.99, 50.8, 0),
    "C29": (I, 30.48, 40.64, 0),
    "R20": (I, 22.86, 27.94, 0),
    "R21": (I, 22.86, 41.91, 0),
    # ---- J ----
    "H1": (J, 48.26, 15.24, 0),
    "H2": (J, 58.42, 15.24, 0),
    # ---- K ----
    # one column, pins west; each pad takes its net from the label or power
    # symbol on its pin
    "TP1": (K, 10.16, 10.16, 270),
    "TP2": (K, 10.16, 20.32, 270),
    "TP3": (K, 10.16, 30.48, 270),
    "TP4": (K, 10.16, 40.64, 270),
    "TP5": (K, 10.16, 50.8, 270),
    "TP6": (K, 10.16, 60.96, 270),
    "TP7": (K, 10.16, 71.12, 270),
    "TP8": (K, 10.16, 81.28, 270),
    "TP9": (K, 10.16, 91.44, 270),
    "TP10": (K, 10.16, 101.6, 270),
    "TP11": (K, 10.16, 111.76, 270),
    "TP12": (K, 10.16, 121.92, 270),
    "TP13": (K, 10.16, 132.08, 270),
    "TP14": (K, 10.16, 142.24, 270),
    "TP15": (K, 10.16, 152.4, 270),
    "TP16": (K, 45.72, 10.16, 270),
    "TP17": (K, 45.72, 20.32, 270),
    "TP18": (K, 45.72, 30.48, 270),
    "TP19": (K, 45.72, 40.64, 270),
    # ---- L ----
    # the chip in the middle: supply decoupling above it, SPI pull-downs to
    # the left, regulator caps and crystal below right, RF chain along the
    # RFIO row to the antenna
    "U7": (L, 132.08, 71.12, 0),
    "C33": (L, 119.38, 36.83, 0),
    "C31": (L, 106.68, 36.83, 0),
    "C32": (L, 93.98, 36.83, 0),
    "R31": (L, 93.98, 64.77, 0),
    "R30": (L, 73.66, 59.69, 0),
    "C35": (L, 157.48, 85.09, 0),
    "C34": (L, 177.8, 82.55, 0),
    "C36": (L, 165.1, 110.49, 0),
    "C38": (L, 198.12, 90.17, 0),
    "Y2": (L, 210.82, 86.36, 0),
    "C37": (L, 223.52, 90.17, 0),
    "L3": (L, 236.22, 60.96, 90),
    "L4": (L, 243.84, 64.77, 0),
    "C39": (L, 254.0, 64.77, 0),
    "C40": (L, 264.16, 60.96, 90),
    "L5": (L, 274.32, 60.96, 90),
    "C41": (L, 281.94, 64.77, 0),
    "L6": (L, 292.1, 60.96, 90),
    "C42": (L, 299.72, 64.77, 0),
    "AE1": (L, 307.34, 55.88, 0),
    # ---- M ----
    # pull-up on the left of the BTN bus, then one ladder resistor over its
    # switch per button
    "R26": (M, 10.16, 12.7, 0),
    "SW3": (M, 35.56, 40.64, 270),
    "R27": (M, 35.56, 24.13, 0),
    "SW4": (M, 60.96, 40.64, 270),
    "R28": (M, 60.96, 24.13, 0),
    "SW5": (M, 86.36, 40.64, 270),
    "R29": (M, 86.36, 24.13, 0),
}

WIRES = [
    # ---- A: JST -> reverse-polarity FET -> VBAT ----
    (A, ["J1.1", "Q6.3"]),
    (A, ["Q6.2", (40.64, 17.78)]),
    (A, ["J1.2", (19.05, 15.24), (19.05, 11.43)]),

    # ---- B: VSYS -> LDO -> 3V3 ----
    (B, ["U2.1", (5.08, 12.7)]),
    (B, ["U2.3", (17.78, 17.78), (17.78, 12.7)]),
    (B, ["C1.1", (8.89, 12.7)]),
    (B, ["C2.1", (15.24, 12.7)]),
    (B, ["U2.5", (63.5, 12.7), (63.5, 8.89)]),
    (B, ["C3.1", (48.26, 12.7)]),
    (B, ["C4.1", (58.42, 12.7)]),

    # ---- C: USB-C, CC pulldowns, ESD, charger, LED, load share ----
    (C, ["J3.A4", (35.56, 22.86), (35.56, 5.08), (92.71, 5.08)]),
    (C, ["J3.B4", (35.56, 25.4), (35.56, 22.86)]),
    (C, ["J3.A5", (45.72, 27.94), "R1.1"]),
    (C, ["J3.B5", (50.8, 30.48), "R2.1"]),
    (C, ["J3.A7", "U3.1"]),
    (C, ["J3.B7", (41.91, 38.1), (41.91, 35.56)]),
    (C, ["J3.A6", (48.26, 40.64), (48.26, 38.1), "U3.3"]),
    (C, ["J3.B6", (44.45, 43.18), (44.45, 40.64)]),
    (C, ["U3.6", (63.5, 35.56)]),
    (C, ["U3.4", (63.5, 38.1)]),
    (C, ["Q1.1", (92.71, 35.56), (92.71, 5.08)]),
    (C, ["D2.2", (74.93, 17.78), (74.93, 5.08)]),
    (C, ["R22.2", "R23.1"]),
    (C, ["C5.1", (111.76, 12.7), (130.81, 12.7)]),
    (C, ["D7.1", (130.81, 12.7)]),
    (C, ["R23.1", (121.92, 66.04)]),
    (C, ["Q1.1", "R5.1"]),
    (C, ["D2.1", (90.17, 17.78), (90.17, 27.94), "Q1.2"]),
    (C, ["Q1.3", (66.04, 27.94), (66.04, 15.24)]),
    (C, ["U4.3", (80.01, 66.04)]),
    (C, ["C6.1", (77.47, 66.04)]),
    (C, ["R4.2", "D1.2"]),
    (C, ["D1.1", (99.06, 45.72)]),
    (C, ["U4.1", (62.23, 71.12)]),
    (C, ["U4.5", "R3.1"]),
    (C, ["U4.4", (48.26, 50.8)]),
    (C, ["C30.1", (48.26, 54.61)]),
    (C, ["C30.2", (38.1, 63.5)]),

    # ---- D: EN, BOOT, LED, 32k crystal ----
    (D, ["SW1.1", (101.6, 30.48), (82.55, 30.48)]),
    (D, ["R6.2", (88.9, 30.48)]),
    (D, ["C9.1", (95.25, 30.48)]),
    (D, ["SW2.1", (101.6, 62.23), (82.55, 62.23)]),
    (D, ["R7.2", (88.9, 62.23)]),
    (D, ["R25.2", (114.3, 62.23), (120.65, 62.23)]),
    (D, ["R8.1", (88.9, 74.93), (82.55, 74.93)]),
    (D, ["R8.2", "D3.2"]),
    (D, ["Y1.1", (15.24, 88.9), (15.24, 101.6), "R9.1"]),
    (D, ["Y1.2", (35.56, 88.9), (35.56, 101.6), "R9.2"]),
    (D, ["C10.1", (15.24, 92.71)]),
    (D, ["C11.1", (35.56, 92.71)]),

    # ---- E: sensor 3V3 strap buses, I2C ----
    (E, ["U5.6", (8.89, 27.94), (8.89, 12.7)]),
    (E, ["U5.1", (8.89, 17.78)]),
    (E, ["U5.10", (8.89, 20.32)]),
    (E, ["U5.5", (8.89, 25.4)]),
    (E, ["U5.2", (45.72, 17.78)]),
    (E, ["U5.4", (50.8, 20.32)]),
    (E, ["R11.2", (48.26, 15.24)]),
    (E, ["R10.2", (55.88, 15.24)]),
    (E, ["U5.3", (22.86, 41.91), (25.4, 41.91)]),
    (E, ["U5.9", (27.94, 41.91), (25.4, 41.91)]),
    (E, ["U5.8", (25.4, 41.91)]),

    # ---- F: gate P-FET ----
    (F, ["Q2.1", "R24.1"]),
    (F, ["C28.2", (31.75, 20.32)]),
    (F, ["C28.1", (31.75, 11.43), (35.56, 11.43)]),
    (F, ["R24.2", (50.8, 20.32)]),
    (F, ["R12.2"]),
    (F, ["R12.1", (35.56, 11.43), (43.18, 11.43)]),
    (F, ["Q2.3", (22.86, 30.48), (48.26, 30.48)]),
    (F, ["C14.1", (27.94, 30.48)]),
    (F, ["C15.1", (34.29, 30.48)]),

    # ---- G: booster (DESPI-C02 topology) ----
    (G, ["L1.1", (13.97, 15.24)]),
    (G, ["L1.2", (45.72, 15.24), "Q3.3"]),
    (G, ["D4.2", (45.72, 15.24)]),
    (G, ["C16.1", (50.8, 15.24)]),
    (G, ["C16.2", (50.8, 26.67), "D6.1"]),
    (G, ["D5.2"]),
    (G, ["D6.2", (91.44, 26.67)]),
    (G, ["C18.1"]),
    (G, ["D4.1", (91.44, 15.24)]),
    (G, ["C17.1"]),
    (G, ["Q3.1", (22.86, 35.56)]),
    (G, ["R13.1"]),
    (G, ["Q3.2", (45.72, 45.72), (50.8, 45.72)]),
    (G, ["R14.1", (45.72, 45.72)]),

    # ---- H: FPC rails + panel caps ----
    (H, ["J4.15", (64.77, 48.26)]),
    (H, ["J4.16", (64.77, 50.8), (64.77, 48.26)]),
    # top caps sit between their rail and the pin-8 GND run
    (H, ["J4.4", (45.72, 20.32), "C19.1"]),
    (H, ["J4.5", (55.88, 22.86), "C20.1"]),
    (H, ["J4.8", (45.72, 30.48), "C19.2"]),
    (H, ["C20.2"]),
    # bottom comb: rails turn down at their columns; pin 17 GND runs
    # outside them to the GND bar under the caps
    (H, ["J4.18", (1.27, 55.88), "C21.1"]),
    (H, ["J4.19", (17.78, 58.42), "C22.1"]),
    (H, ["J4.20", (34.29, 60.96), "C23.1"]),
    (H, ["J4.22", (52.07, 66.04), "C24.1"]),
    (H, ["J4.24", (69.85, 71.12), "C25.1"]),
    (H, ["J4.17", (-1.27, 53.34), (-1.27, 82.55), "C25.2"]),
    (H, ["C21.2"]),
    (H, ["C22.2"]),
    (H, ["C23.2"]),
    (H, ["C24.2"]),
    # pull-ups stand on their signal row, tops on one EPD_VCC rail; the reset
    # row steps down a lane to pass under the GND symbol
    (H, ["J4.10", (50.8, 35.56), (50.8, 38.1), "R17.2", (31.75, 38.1)]),
    (H, ["J4.12", "R32.2", (11.43, 40.64)]),
    (H, [(11.43, 27.94), (34.29, 27.94), "R17.1"]),
    (H, ["R32.1", (13.97, 27.94)]),

    # ---- I: high-side switched divider ----
    (I, ["Q4.2", (22.86, 7.62), (15.24, 7.62)]),
    (I, ["Q4.1", (54.61, 15.24), "Q5.3"]),
    (I, ["R18.2", (36.83, 15.24)]),
    (I, ["R18.1", (19.05, 5.08), (19.05, 7.62)]),
    (I, ["Q4.3", "R20.1"]),
    (I, ["R20.2", (22.86, 34.29), (33.02, 34.29)]),
    (I, ["R21.1", (22.86, 34.29)]),
    (I, ["Q5.1", "R19.1"]),
    (I, ["C29.1", (30.48, 34.29)]),

    # ---- L: supply rail with its decoupling ----
    (L, ["U7.1", (129.54, 48.26), (132.08, 48.26), (132.08, 30.48)]),
    (L, ["U7.13", (134.62, 48.26), (132.08, 48.26)]),
    (L, ["C33.1", (132.08, 33.02)]),
    (L, ["C33.1", "C31.1", "C32.1"]),
    # SPI pull-downs: the lower row's resistor sits nearer the chip
    (L, ["U7.17", "R31.1", (91.44, 60.96)]),
    (L, ["U7.15", "R30.1", (71.12, 55.88)]),
    # regulator caps, the lower pin's cap nearer the chip, each row ending
    # in its label beyond the cap; VR_PA drops to a bus under everything and
    # comes back up through the choke
    (L, ["U7.3", "C35.1", (170.18, 81.28), (170.18, 83.82)]),
    (L, ["U7.2", "C34.1", (190.5, 78.74), (190.5, 81.28)]),
    (L, ["U7.24", (152.4, 83.82), (152.4, 106.68), "C36.1", (246.38, 106.68)]),
    (L, ["L4.2", (243.84, 106.68)]),
    # crystal between the two drops, a load cap under each
    (L, ["U7.5", (200.66, 73.66)]),
    (L, ["C38.1", (198.12, 73.66)]),
    (L, ["C38.1", "Y2.1"]),
    (L, ["U7.4", (226.06, 71.12)]),
    (L, ["C37.1", (223.52, 71.12)]),
    (L, ["C37.1", "Y2.3"]),
    # RF chain along the RFIO row: series parts in line, shunts hanging
    (L, ["U7.21", (160.02, 60.96), (160.02, 55.88)]),
    (L, ["L3.1", (160.02, 60.96)]),
    (L, ["L3.2", "L4.1", "C39.1", "C40.1"]),
    (L, ["C40.2", "L5.1"]),
    (L, ["L5.2", "C41.1", "L6.1"]),
    (L, ["L6.2", "C42.1", "AE1.1", (309.88, 60.96)]),

    # ---- M: ladder resistor straight down into its switch ----
    (M, ["R26.2", (10.16, 20.32)]),
    (M, [(5.08, 20.32), "R27.1", "R28.1", "R29.1"]),
    (M, ["R27.2", "SW3.1"]),
    (M, ["R28.2", "SW4.1"]),
    (M, ["R29.2", "SW5.1"]),
]

# Authored power-symbol placements: (zone, net, x, y[, rot]).
POWER = [
    (A, "GND", 19.05, 11.43, 180),
    (B, "+3V3", 63.5, 8.89),
    (C, "VBUS", 41.91, 5.08),
    (C, "VBUS", 130.81, 12.7),
    (C, "VBUS", 48.26, 50.8),
    (C, "GND", 38.1, 63.5),
    (E, "+3V3", 8.89, 12.7),
    (E, "GND", 25.4, 41.91),
    (H, "GND", 45.72, 30.48),
    (H, "GND", -1.27, 82.55),
    (F, "+3V3", 43.18, 11.43),
    (L, "+3V3", 132.08, 30.48),
]

# Authored global labels: (zone, net, x, y, angle). Anchor must lie on a
# wire of that net. Cross-zone nets also get labels from pin fallbacks.
LABELS = [
    (A, "VBAT", 40.64, 17.78, 0),
    (B, "VSYS", 5.08, 12.7, 180),
    (C, "USB_D-", 63.5, 35.56, 0),
    (C, "USB_D+", 63.5, 38.1, 0),
    (C, "VSYS", 90.17, 22.86, 180),
    (C, "VBAT", 66.04, 15.24, 90),
    (C, "VBUS_SENSE", 121.92, 66.04, 0),
    (C, "CHG_STAT", 99.06, 45.72, 0),
    (C, "CHG_STAT", 62.23, 71.12, 0),
    (C, "VBAT", 80.01, 66.04, 0),
    (D, "EN", 82.55, 30.48, 180),
    (D, "BOOT", 82.55, 62.23, 180),
    (D, "RF_NSS", 120.65, 62.23, 0),
    (D, "LED_STATUS", 82.55, 74.93, 180),
    (D, "XTAL_32K_P", 15.24, 88.9, 180),
    (D, "XTAL_32K_N", 35.56, 88.9, 0),
    (E, "SCL", 45.72, 17.78, 0),
    (E, "SCL", 48.26, 15.24, 0),
    (E, "SDA", 50.8, 20.32, 0),
    (E, "SDA", 55.88, 15.24, 0),
    (F, "EPD_PWR_EN", 50.8, 20.32, 0),
    (F, "EPD_VCC", 48.26, 30.48, 0),
    (G, "EPD_VCC", 13.97, 15.24, 180),
    (G, "EPD_SW", 45.72, 20.32, 180),
    (G, "EPD_GDR", 22.86, 35.56, 180),
    (G, "EPD_RESE", 50.8, 45.72, 0),
    (G, "EPD_PREVGH", 91.44, 15.24, 0),
    (G, "EPD_PREVGL", 91.44, 26.67, 0),
    (H, "EPD_VCC", 64.77, 48.26, 180),
    (H, "EPD_VCC", 11.43, 27.94, 180),
    (H, "EPD_RST", 31.75, 38.1, 180),
    (H, "EPD_CS", 11.43, 40.64, 180),
    (I, "VBAT", 15.24, 7.62, 180),
    (I, "VBAT_ADC", 33.02, 34.29, 0),
    (I, "VDIV_EN", 46.99, 44.45, 0),
    (L, "EPD_MOSI", 91.44, 60.96, 180),
    (L, "EPD_SCK", 71.12, 55.88, 180),
    (L, "RF_VRDIG", 170.18, 83.82, 270),
    (L, "RF_VRANA", 190.5, 81.28, 270),
    (L, "RF_VRPA", 246.38, 106.68, 0),
    (L, "RF_XTB", 200.66, 73.66, 0),
    (L, "RF_XTA", 226.06, 71.12, 0),
    (L, "RF_IO", 160.02, 55.88, 90),
    (L, "RF_ANT", 309.88, 60.96, 0),
    (M, "BTN", 5.08, 20.32, 180),
]

# PWR_FLAG anchors: bare wire corners so the ERC driver flags stop stacking
# on power symbols/pins. Nets absent here fall back to auto placement.
FLAGS = {
    "GND": (H, -1.27, 53.34),
    "VBUS": (C, 35.56, 5.08),
    "VSYS": (C, 90.17, 17.78),
}

# Optional per-component overrides for Reference/Value text offsets.
FIELD_POS = {
    # left of the cap, below J3's body and clear of the U4.4 wire east of it
    "C30": ((-2.8, 1.2, "right"), (-2.8, 3.6, "right")),
}
