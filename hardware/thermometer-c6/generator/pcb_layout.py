"""Authored PCB layout: board outline, placement, tracks, vias, zones, silk.

Coordinates are board-relative millimetres (origin = board top-left corner);
pcb.py adds BOARD["origin"] to everything. Rotations are KiCad footprint
orientations in degrees (CCW positive; with y down, +90 maps (x,y)->(y,-x)).

PLACE:  {ref: (x, y, rot[, "B"])}              top side; "B" flips the
                                               footprint to the bottom (bench pads)
TRACKS: [(net, layer, width_mm, [nodes...])]   node = "REF.PAD" | (x, y);
        unaligned consecutive nodes get one auto 45-degree dogleg
        (diagonal leg first). net is the circuit.py name ("~" names allowed —
        pcb.py resolves them to the exported KiCad net); every REF.PAD node
        must belong to that net (build error otherwise).
VIAS:   [(net, x, y) | (net, x, y, dia, drill)] through via, DEFAULT_VIA
                                               size or per-via override
STITCH: [(x, y) | (x, y, dia, drill)]          GND stitching vias (STITCH_VIA
                                               size, or per-via override)
COPPER_ZONES: [(net, layer, [(x, y) corners])] filled polygons, lowest priority
KEEPOUTS: [dict(name=, layers=[...], rect=(x1, y1, x2, y2),
                tracks=, vias=, fills=, pads=)] rule areas
SILK:   [(text, x, y, size_mm, rot[, layer[, hjust[, vjust]]])]  silk text,
        thickness 0.15*size; optional layer "F.SilkS" (default) or "B.SilkS"
        (mirrored so it reads correctly through the board). hjust in
        {"L","C","R"} (default "C"), vjust in {"T","C","B"} (default "C"):
        multi-line \\n blocks anchor at a corner (e.g. "R"/"T" = top-right) so
        their lines align toward one board edge; single-line labels stay centred
SILK_SHAPES: [("rect"|"line", x1, y1, x2, y2[, layer[, width]])]  silk GRAPHIC
        outlines rendered by pcb.py add_silk_shapes as pcbnew.PCB_SHAPE. "rect"
        = one unfilled rectangle (opposite corners), "line" = one straight
        segment; layer defaults "F.SilkS", width defaults 0.15mm

Rev B floorplan (53.5x32 rectangle, 4 layers, every assembled part on the
top side):
  north     button row on the north border (y 0..5.7): MINUS, PLUS, MODE, a
            3mm gap holding the antenna land AE1 at the edge, RST, BOOT; H1 in
            the NW corner west of it; button names on the line below the row
  centre    the SX1231H (rot 270) east of U1: supply pins and the crystal
            north, SPI south, DIO0 west, RF east; its RF chain folds up a
            column east of it and ends at AE1 in the button gap; the VBUS
            diode D2 under it
  west      U1 MINI-1, antenna end at the west edge, antenna strip under a
            four-layer copper keep-out that starts 3mm south of H1's head
  SW/south  rev B master's south block at its master position, copper
            included: charger, battery sense, EN cap, 32k crystal, J1, the
            battery FET, J3 and the USB cell
  east      rev B master's east block shifted 8.5mm east with its copper: J4
            FPC centred on y16, the panel capacitor column west of it, the
            booster core (0.35mm further south, clear of the button row)
            west of that; the charge pump in a column between the RF chain
            and the booster, the EPD gate south of the booster
  SE        rev B master's LDO cell (U2, C1-C4) turned 90 degrees with its
            copper, H2 in the corner
  NE        U5 on an island inside a closed L slot (no pour on any layer),
            joined to the board by a north bridge (its tracks) and an east
            bridge (no copper)
  MINI-1 rot 90 pad sides: EAST col s->n: 12 IO0, 13 IO1, 14 GND, 15 SDA,
  16 SCL, 17 D-, 18 D+, 19 VDIV_EN, 20 LED, 21 NC, 22 IO8, 23 BOOT, 24 MOSI;
  NORTH row w->e: 31 TXD0, 30 RXD0, 29 BUSY, 28 RST, 27 DC, 26 CS, 25 SCK;
  SOUTH row w->e: 1 GND, 2 GND, 3 3V3, 4 NC, 5 ADC, 6 RF_DIO, 7 NC, 8 EN,
  9 VBUS_SENSE, 10 IO5, 11 GND.
"""

import os as _os

from circuit import REV  # board revision letter; single source of truth

# Copper layer count. 4 (default) is the board; PCB_LAYERS=2 renders the
# two-layer pricing variant: F.Cu and B.Cu only, no inner zones or inner rule
# areas, plus the variant-only copper TRACKS_2L / STITCH_2L at the end of this
# file. Placement, outline and F.Cu/B.Cu signal copper are the same in both.
LAYERS = int(_os.environ.get("PCB_LAYERS", "4"))
if LAYERS not in (2, 4):
    raise SystemExit(f"pcb_layout: PCB_LAYERS={LAYERS}, want 2 or 4")

# size is the outline rectangle, whose NW corner is the coordinate origin.
# corner_r rounds every corner with an arc centred on that corner's
# (corner_r, corner_r) inset point. H1 (NW) and H2 (SE) sit exactly on their
# inset points, so those corners' arcs are CONCENTRIC with the holes and the
# 2.2mm holes keep a uniform 1.10mm of material out to the edge. Radius == the
# mount inset is what makes the arc tangent to both edges. size is the
# CENTRELINE rectangle (plots show it plus the 0.1mm Edge.Cuts stroke).
#
# The width is set by the north border: H1's screw-head circle, the five
# buttons with the gap between their groups, and the sensor island's slot.
BOARD = dict(origin=(100.0, 100.0), size=(53.5, 32.0), corner_r=2.2)
# Bounding box of the outline, (x1, y1, x2, y2).
BBOX = (0.0, 0.0, BOARD["size"][0], BOARD["size"][1])


def outline_vertices():
    """Outline corner points clockwise from the NW corner, each with its
    corner radius: [(x, y, r), ...]."""
    w, h = BOARD["size"]
    r = BOARD["corner_r"]
    return [(0.0, 0.0, r), (w, 0.0, r), (w, h, r), (0.0, h, r)]


# Sensor island: a closed L-shaped slot, 1.0mm wide (JLC non-plated slot
# minimum), drawn as the path a 1.0mm bit leaves. Its centreline runs down a
# vertical leg at x=leg_x, turns east through a bend of radius bend_r and runs
# along a horizontal leg at y=leg_y. Both ends are full-radius and stop
# `bridge` mm short of the board edge, leaving a north bridge (the island's
# only copper path) and an east bridge (no copper on any layer). The bend
# leaves a 0.5mm radius on the island side and 1.5mm on the board side.
# pcb.py draws it as a closed Edge.Cuts contour; ISLAND is the slot's
# bounding region out to the north and east edges, island and both bridges.
# The island keeps one geometry and follows the east edge: leg_x is 5.9mm
# west of it. No layer pours there except In1.Cu inside BRIDGE_GND: the north
# bridge carries GND as an In1.Cu strip, which ends at the stitch via just
# east of the bridge (thermal model: verify/thermal.py). The strip is the
# return path for the bridge's three tracks: +3V3 and SDA on F.Cu at y1.0
# and y1.55, SCL on B.Cu at y1.05.
SLOT = dict(leg_x=BOARD["size"][0] - 5.9, leg_y=6.5, width=1.0, bend_r=1.0,
            bridge=2.0)
SLOT_N_END = SLOT["bridge"] + SLOT["width"] / 2           # centre y, north end
SLOT_E_END = BOARD["size"][0] - SLOT["bridge"] - SLOT["width"] / 2  # centre x
ISLAND = (SLOT["leg_x"] - SLOT["width"] / 2, 0.0,
          BOARD["size"][0], SLOT["leg_y"] + SLOT["width"] / 2)
# In1.Cu GND strip across the north bridge, the return path under the three
# signal tracks; its east and south sides stop 0.3mm past the bridge via.
BRIDGE_GND = (ISLAND[0], ISLAND[1], round(ISLAND[0] + 2.4, 3), 2.0)
EAST_BRIDGE = (SLOT_E_END, SLOT["leg_y"] - SLOT["width"] / 2,
               BOARD["size"][0], SLOT["leg_y"] + SLOT["width"] / 2)

DEFAULT_VIA = dict(diameter=0.6, drill=0.3)
STITCH_VIA = dict(diameter=0.5, drill=0.3)

PLACE = {
    # ---- anchors ----
    # mounts: NW and SE corner insets, concentric with the corner arcs
    "H1": (2.2, 2.2, 0),
    "H2": (51.3, 29.8, 0),
    # U1: antenna end 0.3mm inside the west edge, antenna strip starting 3mm
    # south of H1's screw head
    "U1": (11.35, 14.15, 90),
    # button row on the north border, west to east MINUS, PLUS, MODE, a gap,
    # RST, BOOT
    "SW3": (8.5, 2.9, 180),
    "SW4": (16.1, 2.9, 180),
    "SW5": (23.7, 2.9, 180),
    "SW1": (33.79, 2.9, 180),
    "SW2": (42.1, 2.9, 180),
    # J4 centred on y16 at the east edge
    "J4": (48.575, 16.0, 90),
    # sensor island
    "U5": (50.4, 3.2, 270),
    "C12": (52.1, 3.18, 270),
    "C13": (50.4, 4.9, 0),
    # battery JST and USB-C on the south edge, mouths south, 3mm apart
    "J1": (19.0, 27.0, 0),
    "J3": (33.12, 28.84, 0),

    # ---- radio ----
    "U7": (24.55, 11.47, 270),
    "C33": (20.45, 13.45, 180),
    "L3": (28.7, 11.795, 0),
    "L4": (29.185, 10.33, 90),
    "C36": (28.225, 9.5, 90),
    "C39": (30.85, 13.2, 270),
    "C40": (30.25, 11.315, 90),
    "L5": (30.65, 9.2, 90),
    "C41": (31.7, 9.195, 270),
    "L6": (30.65, 7.25, 90),
    "C42": (29.48, 4.55, 90),
    "AE1": (28.75, 1.85, 0),
    "Y2": (20.5, 7.3, 90),
    "C37": (23.745, 7.05, 180),
    "C38": (20.4, 9.4, 180),
    "C35": (25.21, 7.42, 90),
    "C34": (26.28, 7.42, 90),
    "C31": (28.225, 8.0, 0),
    "C32": (28.225, 6.8, 0),
    "R30": (17.5, 6.2, 0),
    "R31": (18.45, 8.51, 90),
    "R25": (28.24, 13.495, 90),

    # ---- button ladder, EN and BOOT pull-ups ----
    "R27": (12.15, 6.2, 180),
    "R28": (14.2, 6.2, 0),
    "R29": (28.05, 4.89, 270),
    "R26": (5.6, 6.2, 180),
    "R6": (10.15, 6.2, 0),
    "R7": (29.48, 13.495, 270),

    # ---- U1 south: decoupling, EN, battery sense, charger (master cell) ----
    "C8": (8.9, 22.2, 270),
    "C7": (7.5, 22.8, 270),
    "C29": (11.15, 22.15, 0),
    "R21": (10.3, 24.05, 270),
    "C9": (13.35, 22.15, 0),
    "Q5": (11.4, 27.2, 270),
    "R19": (11.95, 24.6, 180),
    "Q4": (8.9, 29.2, 90),
    "R18": (11.75, 29.8, 0),
    "R20": (9.1, 24.95, 90),
    "U4": (4.95, 30.1, 180),
    "C6": (6.3, 26.85, 0),
    "C30": (2.15, 27.3, 180),
    "R3": (2.2, 30.1, 90),
    "Q1": (4.85, 23.75, 90),
    "R5": (2.55, 25.1975, 270),
    "R22": (13.65, 26.55, 90),
    "R23": (13.65, 23.85, 90),

    # ---- 32k crystal ----
    "Y1": (18.4, 18.55, 270),
    "C11": (20.6, 16.9, 0),
    "C10": (20.6, 20.2, 0),
    "R9": (20.6, 18.55, 90),

    # ---- USB, battery FET, charge LED ----
    "Q6": (23.2, 21.4, 180),
    "U3": (28.1, 20.8, 90),
    "D7": (31.1, 20.7, 270),
    "R1": (26.5, 26.69, 90),
    "R2": (34.4, 22.45, 90),
    "D1": (25.1, 26.7, 90),
    "R4": (25.1, 24.05, 270),
    "D2": (26.1, 16.6, 0),
    "C5": (30.85, 16.65, 90),

    # ---- LDO cell (master's, turned 90 with its copper), status LED ----
    "U2": (43.805, 29.58, 180),
    "C1": (45.255, 26.23, 90),
    "C2": (43.205, 25.63, 90),
    "C3": (40.055, 29.23, 180),
    "C4": (40.655, 30.53, 180),
    "D3": (39.25, 22.72, 180),
    "R8": (38.6, 20.95, 270),

    # ---- EPD gate ----
    "Q2": (36.45, 17.73, 90),
    "R24": (37.55, 20.95, 270),
    "R12": (36.55, 20.95, 90),
    "C28": (35.5, 20.92, 90),
    "C15": (35.65, 15.25, 0),
    "C14": (39.0, 16.3, 270),

    # ---- booster core (master + (8.5, 0.35)), panel capacitors (master +
    # (8.5, 0)), charge pump column west of L1 ----
    "L1": (37.0, 10.25, 0),
    "Q3": (42.2, 8.4, 180),
    "R13": (44.85, 9.8, 0),
    "R14": (44.87, 7.47, 90),
    "D4": (40.85, 12.15, 90),
    "C17": (37.75, 13.7, 180),
    "C16": (39.05, 6.8, 180),
    "D5": (33.45, 9.25, 270),
    "D6": (33.45, 14.1, 270),
    "C18": (33.5, 18.25, 270),
    "R17": (43.05, 15.62, 180),
    "R32": (45.05, 15.62, 0),
    "C19": (44.2, 11.6, 180),
    "C20": (44.2, 13.85, 180),
    "C21": (44.2, 17.6, 180),
    "C22": (44.2, 19.65, 180),
    "C23": (44.2, 22.05, 180),
    "C24": (50.05, 25.75, 0),
    "C25": (47.25, 26.45, 270),

    # ---- I2C pull-ups (anywhere on the U1 -> U5 path) ----
    "R10": (48.73, 3.45, 90),
    "R11": (19.25, 15.75, 180),

    # ---- bench pads: TP1 on top, the rest on the bottom. The panel's pads
    # stand in one column behind J4, the radio's sit behind U7 and U1, and
    # the two bus lines they share (SCK, MOSI) lie between the two groups.
    # SILK_SHAPES draws the PANEL and 868 MHz RADIO boxes round them ----
    "TP1": (39.5, 24.9, 0),
    "TP2": (38.6, 21.0, 0, 'B'),
    "TP3": (51.2, 9.0, 0, 'B'),
    "TP4": (51.2, 15.3, 0, 'B'),
    "TP5": (51.2, 18.45, 0, 'B'),
    "TP6": (37.3, 10.1, 0, 'B'),
    "TP7": (34.2, 10.1, 0, 'B'),
    "TP8": (10.25, 8.85, 0, 'B'),
    "TP9": (14.48, 12.8, 0, 'B'),
    "TP10": (34.8, 21.0, 0, 'B'),
    "TP11": (24.2, 8.85, 0, 'B'),
    "TP12": (51.2, 21.6, 0, 'B'),
    "TP13": (51.2, 12.15, 0, 'B'),
    "TP14": (26.45, 12.8, 0, 'B'),
    "TP15": (21.95, 12.8, 0, 'B'),
    "TP16": (43.4, 3.35, 0, 'B'),
    "TP17": (40.6, 3.35, 0, 'B'),
    "TP18": (36.4, 14.55, 0, 'B'),
    "TP19": (32.0, 14.55, 0, 'B'),
}

# The h1-corner plane keep-out ends at SW3's courtyard.
H1_CORNER_X = 4.7
# button labels (SILK): one line south of the button row
BTN_LABEL_Y = 6.2
# Bench-pad label anchors, south and north of the pad centre: 0.14 mm from the
# footprint's silk ring (outer radius 1.01) to the ink of 0.8 mm text, whose
# cap glyphs run 0.513 above and 0.437 below the anchor. 0.14 is the widest
# gap that keeps TP11's and TP12's names off the via holes beyond them.
TP_S, TP_N = 1.663, -1.587

# EPD lane (pcb_routes.py): the six panel lines U1 -> J4 run on B.Cu. BUSY,
# RST, DC, CS and SCK drop through a via row 0.94mm north of U1's north pins
# (y 7.19, 0.8mm pitch) and run east in a band at 0.4mm pitch, jogged south to
# y 4.5-6.5 past AE1's anchor hole, below SDA and SCL. MOSI leaves its
# east-column pin on F.Cu to two vias that bridge the panel-gate lane, the
# north one feeding the band's south lane. SCK and MOSI pass through their
# bench pads (TP6, TP7) where the band turns; BUSY, RST, DC and CS reach
# theirs from the via field. The band drops diagonally under the booster as on
# master and ends in a staggered via field under J4's body with short F.Cu
# stubs onto J4.9-14. The SPI tees to U7 (SCK, MOSI, MISO) run as a B.Cu
# bundle under U7's south half into vias between its SPI pins and D2; MISO
# comes in under D2 from the module's underside. NSS and the +3V3 feed for
# C33 run between the two rows of U7's exposed-pad vias. Keep vias and B.Cu
# copper of other nets out of the band and the bundle.
# Three more B.Cu lanes pass north of U7 at 0.4mm pitch, between the ground
# via of Y2/C37 and the RF_RESET via: EPD_PWR_EN from U1's north row, then
# BOOT and LED_STATUS out of the pocket between U1 and U7. EPD_PWR_EN and
# BOOT carry on east as the two lanes south of MOSI; LED_STATUS turns south
# down the east side of the +3V3 spur.
# In2 carries no signal. RF_DIO crosses U1's east pin column on F.Cu through
# the module's unconnected pad, because the MOSI and SCK tees close B.Cu
# there. VDIV_EN leaves through its own south-row pin. On F.Cu under U1,
# VDIV_EN takes the one lane between the ground pads and the SCL/SDA vias,
# and RF_DIO goes round the north and west of the ground pads to pin 6.

# U1's module body spans local x -11.05..5.65, y -6.65..6.65 (F.Fab) at rot 90.
# The antenna section is the module's west end, up to local x -6.5.
_U1X, _U1Y = PLACE.get("U1", (0, 0))[:2]
ANTENNA = (0.0, round(_U1Y - 6.70, 3), round(_U1X - 6.50, 3), round(_U1Y + 6.70, 3))

# ---------------------------------------------------------------------------

# Authored GND copper: pad stubs (TRACKS) and their GND vias (STITCH, at
# STITCH_VIA size or a per-via override). F.Cu carries no pour, so every F.Cu
# GND pad reaches the In1/In2/B.Cu planes through a STITCH via. The crystal
# cluster keeps one via inside the loop its two signal lines close (Y2.2,
# C37.2); the switches' GND pads share one rail per switch group under the
# bodies, with the via beside the rail's end pad.
TRACKS = [
    ('GND', 'F.Cu', 0.3, [(43.25, 22.05), (43.25, 22.75), (44.0, 23.5)]),
    ('GND', 'F.Cu', 0.3, [(43.25, 19.65), (42.7, 20.2), (42.1, 20.2)]),
    ('GND', 'F.Cu', 0.3, [(43.25, 17.6), (42.25, 17.6), (42.038, 17.812)]),
    ('GND', 'F.Cu', 0.3, [(51.0, 25.75), (52.15, 25.75)]),
    ('GND', 'F.Cu', 0.3, [(47.25, 27.4), (47.25, 28.55)]),
    ('GND', 'F.Cu', 0.3, [(43.25, 11.6), (43.25, 10.2)]),
    ('GND', 'F.Cu', 0.3, [(43.25, 13.85), (43.25, 11.6)]),
    ('GND', 'F.Cu', 0.3, [(45.36, 9.8), (45.9, 9.8), (46.25, 9.45)]),
    ('GND', 'F.Cu', 0.3, [(44.87, 6.5575), (46.27, 6.5575)]),
    ('GND', 'F.Cu', 0.25, [(46.95, 13.75), (47.8, 13.75), (48.2, 13.35), (48.2, 12.95)]),
    ('GND', 'F.Cu', 0.25, [(46.95, 18.25), (47.9, 18.25), (48.25, 18.6), (48.819, 19.169)]),
    ('GND', 'F.Cu', 0.2, [(51.1625, 3.2), (51.1625, 3.7)]),
    ('GND', 'F.Cu', 0.2, [(51.1625, 3.7), (51.1625, 3.66), (52.1, 3.66)]),
    ('GND', 'F.Cu', 0.2, [(50.88, 4.9), (51.1625, 4.6175), (51.1625, 3.7)]),
    ('GND', 'F.Cu', 0.2, [(49.6375, 2.7), (49.2, 2.2625), (49.2, 1.7)]),
    ('GND', 'F.Cu', 0.25, [(52.1, 3.66), (52.1, 4.6)]),
    ('GND', 'B.Cu', 0.3, [(49.2, 1.7), (52.1, 4.6)]),
    ('GND', 'F.Cu', 0.3, [(45.255, 25.455), (45.255, 24.3)]),
    ('GND', 'F.Cu', 0.3, [(43.205, 24.68), (43.205, 23.53)]),
    ('GND', 'F.Cu', 0.3, [(44.943, 29.58), (43.6, 29.58)]),
    ('GND', 'F.Cu', 0.3, [(40.175, 30.53), (39.28, 29.635), (39.28, 29.23)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 9.35), (7.2, 9.35), (7.75, 9.35)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 10.15), (7.2, 9.65), (7.2, 9.35)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 10.95), (7.35, 10.95), (7.75, 11.35)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 11.75), (7.35, 11.75), (7.75, 11.35)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 12.55), (7.35, 12.55), (7.75, 12.95)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 13.35), (7.35, 13.35), (7.75, 12.95)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 14.15), (7.35, 14.15), (7.75, 14.55)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 14.95), (7.35, 14.95), (7.75, 14.55)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 15.75), (7.35, 15.75), (7.75, 16.15)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 16.55), (7.35, 16.55), (7.75, 16.15)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 17.35), (7.35, 17.35), (7.75, 17.75)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 18.15), (7.35, 18.15), (7.75, 17.75)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 8.2), (6.7, 9.35)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 18.95), (7.75, 18.95)]),
    ('GND', 'F.Cu', 0.25, [(6.7, 20.1), (6.7, 18.95)]),
    ('GND', 'F.Cu', 0.3, [(7.35, 20.05), (7.35, 19.35), (7.75, 18.95)]),
    ('GND', 'F.Cu', 0.25, [(8.15, 20.05), (8.15, 19.35), (7.75, 18.95)]),
    ('GND', 'F.Cu', 0.5, [(9.375, 12.28), (11.35, 12.28), (13.1, 12.28), (13.19, 12.19)]),
    ('GND', 'F.Cu', 0.5, [(9.375, 14.15), (11.35, 14.15), (13.19, 14.15)]),
    ('GND', 'F.Cu', 0.5, [(9.375, 16.125), (11.35, 16.125), (13.19, 16.125)]),
    ('GND', 'F.Cu', 0.5, [(9.375, 12.28), (9.375, 14.15), (9.375, 16.125)]),
    ('GND', 'F.Cu', 0.5, [(11.35, 12.28), (11.35, 14.15), (11.35, 16.125), (11.35, 16.5)]),
    ('GND', 'F.Cu', 0.5, [(13.19, 12.19), (13.19, 14.15), (13.19, 16.125)]),
    ('GND', 'F.Cu', 0.3, [(16.25, 17.35), (15.2, 17.35)]),
    ('GND', 'F.Cu', 0.3, [(15.35, 20.05), (15.2, 19.9), (15.2, 19.0)]),
    ('GND', 'F.Cu', 0.25, [(16.3, 20.1), (15.75, 19.55), (15.2, 19.55)]),
    ('GND', 'F.Cu', 0.3, [(8.9, 22.68), (9.85, 22.68)]),
    ('GND', 'F.Cu', 0.3, [(7.5, 23.575), (8.6, 23.575)]),
    ('GND', 'F.Cu', 0.3, [(7.25, 26.85), (7.25, 25.45)]),
    ('GND', 'F.Cu', 0.3, [(2.55, 25.7075), (1.5, 25.7075)]),
    ('GND', 'F.Cu', 0.3, [(1.2, 27.3), (1.2, 28.7)]),
    ('GND', 'F.Cu', 0.3, [(2.2, 29.59), (2.2, 28.64)]),
    ('GND', 'F.Cu', 0.3, [(6.0875, 30.1), (4.74, 30.1)]),
    ('GND', 'F.Cu', 0.3, [(11.44, 24.6), (11.44, 25.75)]),
    ('GND', 'F.Cu', 0.3, [(10.3, 24.56), (10.3, 24.6), (11.44, 24.6)]),
    ('GND', 'F.Cu', 0.3, [(10.45, 26.2625), (10.9275, 26.2625), (11.44, 25.75)]),
    ('GND', 'F.Cu', 0.3, [(11.63, 22.15), (11.63, 23.15)]),
    ('GND', 'F.Cu', 0.3, [(13.83, 22.15), (14.15, 22.15), (14.75, 22.75)]),
    ('GND', 'F.Cu', 0.3, [(13.65, 23.34), (14.16, 23.34), (14.75, 22.75)]),
    ('GND', 'F.Cu', 0.6, [(20.0, 24.15), (21.15, 24.15)]),
    ('GND', 'F.Cu', 0.3, [(24.1375, 22.35), (23.24, 22.35), (22.7, 22.89)]),
    ('GND', 'F.Cu', 0.3, [(26.5, 26.18), (26.5, 25.22)]),
    ('GND', 'F.Cu', 0.3, [(29.87, 24.965), (29.125, 25.71), (28.8, 25.71)]),
    ('GND', 'F.Cu', 0.3, [(36.37, 24.965), (37.44, 24.965), (37.44, 25.71)]),
    ('GND', 'F.Cu', 0.6, [(31.1, 22.1), (31.1, 20.9)]),
    ('GND', 'F.Cu', 0.3, [(28.1, 21.9375), (28.1, 21.35), (27.55, 20.8), (26.2, 20.8)]),
    ('GND', 'F.Cu', 0.3, [(26.2, 20.8), (26.2, 21.4), (26.0, 21.6)]),
    ('GND', 'F.Cu', 0.4, [(30.85, 15.7), (30.85, 14.85), (30.6, 14.6)]),
    ('GND', 'F.Cu', 0.3, [(21.08, 16.9), (21.6, 17.42), (21.6, 18.6)]),
    ('GND', 'F.Cu', 0.3, [(21.08, 20.2), (21.88, 19.4)]),
    # SCK / MOSI pull-downs R30 / R31, grounded through one via
    ('GND', 'F.Cu', 0.4, [(18.01, 6.2), (18.01, 6.95), (18.01, 7.56), (18.45, 8.0)]),
    ('GND', 'F.Cu', 0.3, [(36.8, 13.7), (36.8, 15.1)]),
    ('GND', 'F.Cu', 0.3, [(36.13, 15.25), (36.28, 15.1), (36.8, 15.1), (37.65, 15.1), (37.75, 15.0)]),
    ('GND', 'F.Cu', 0.2, [(25.21, 6.94), (26.28, 6.94)]),
    ('GND', 'F.Cu', 0.2, [(18.45, 8.0), (19.95, 8.0)]),
    ('GND', 'F.Cu', 0.2, [(19.95, 8.0), (19.95, 9.37), (19.92, 9.4)]),
    # C38.2, the radio crystal's load cap, to its own via in the pocket west
    # of it, beside the BOOT and NSS vias
    ('GND', 'F.Cu', 0.2, [(19.92, 9.4), (19.26, 9.4), (18.7, 9.96)]),
    ('GND', 'F.Cu', 0.2, [(21.05, 6.6), (22.05, 6.6), (22.2, 6.75)]),
    ('GND', 'F.Cu', 0.2, [(23.265, 7.05), (22.5, 7.05), (22.2, 6.75)]),
    ('GND', 'F.Cu', 0.2, [(29.0, 6.02), (29.0, 6.8)]),
    ('GND', 'F.Cu', 0.2, [(29.48, 4.07), (29.83, 3.72), (30.6, 3.72)]),
    ('GND', 'F.Cu', 0.2, [(26.28, 6.94), (26.28, 6.02), (29.0, 6.02)]),
    ('GND', 'F.Cu', 0.6, [(29.0, 6.8), (29.0, 8.0)]),
    ('GND', 'F.Cu', 0.4, [(28.705, 8.0), (29.0, 8.0), (29.66, 8.0)]),
    ('GND', 'F.Cu', 0.2, [(28.225, 9.02), (28.395, 8.85), (29.3, 8.85)]),
    ('GND', 'F.Cu', 0.2, [(25.75, 6.02), (26.28, 6.02)]),
    ('GND', 'F.Cu', 0.3, [(33.45, 7.6), (33.45, 8.75)]),
    ('GND', 'F.Cu', 0.2, [(31.7, 9.675), (31.7, 10.65)]),
    ('GND', 'F.Cu', 0.3, [(39.0, 17.075), (39.0, 17.3), (39.8, 18.1)]),
    ('GND', 'F.Cu', 0.6, [(33.5, 19.2), (31.8, 20.9), (31.1, 20.9)]),
    ('GND', 'F.Cu', 0.2, [(34.4, 21.94), (33.49, 21.94), (33.0, 21.45)]),
    ('GND', 'F.Cu', 0.3, [(40.037, 22.72), (40.037, 23.223), (38.295, 24.965), (37.44, 24.965)]),
    ('GND', 'F.Cu', 0.3, [(39.28, 29.23), (38.1, 29.23), (37.44, 29.89)]),
    ('GND', 'F.Cu', 0.2, [(27.0, 11.145), (24.875, 11.145), (24.55, 11.47)]),
    ('GND', 'F.Cu', 0.55, [(5.5, 1.025), (26.7, 1.025)]),
    ('GND', 'F.Cu', 0.3, [(5.5, 1.025), (5.5, 2.05)]),
    ('GND', 'F.Cu', 0.55, [(30.79, 1.025), (35.9233, 1.025), (36.79, 1.8917), (36.79, 3.6)]),
    ('GND', 'F.Cu', 0.55, [(45.1, 1.025), (39.9667, 1.025), (39.1, 1.8917), (39.1, 3.6)]),
    ('GND', 'F.Cu', 0.2, [(27.0, 12.445), (24.945, 12.445), (24.9, 12.4)]),
    ('GND', 'F.Cu', 0.2, [(23.575, 13.92), (23.575, 12.675), (23.3, 12.4)]),
    ('GND', 'F.Cu', 0.2, [(18.01, 6.2), (18.76, 5.45), (25.18, 5.45), (25.75, 6.02)]),
    ('GND', 'F.Cu', 0.2, [(25.21, 6.94), (25.21, 6.56), (25.75, 6.02)]),
    ('GND', 'F.Cu', 0.2, [(16.3, 8.2), (16.3, 7.7), (17.05, 6.95), (18.01, 6.95)]),
    ('GND', 'F.Cu', 0.2, [(19.97, 13.45), (19.25, 13.45), (19.0, 13.2)]),
    # stubs to a second ground via (STITCH) where one via carried a function:
    # battery return J1.2, Q6's gate, the west button rail, charger U4.2,
    # the radio's supply cap C33, the PA shunt C39 with C5, the booster
    # caps C19 and C20,
    # and C14 with the GND bench pad TP2 (the 2-layer variant's only way
    # out of TP2's pocket)
    ('GND', 'F.Cu', 0.6, [(21.15, 24.15), (21.75, 24.75)]),
    ('GND', 'F.Cu', 0.3, [(22.7, 22.89), (22.7, 23.7)]),
    ('GND', 'F.Cu', 0.3, [(5.5, 2.05), (4.9, 2.65)]),
    ('GND', 'F.Cu', 0.3, [(4.74, 30.1), (3.2, 30.1)]),
    ('GND', 'F.Cu', 0.2, [(19.0, 13.2), (18.15, 13.2)]),
    ('GND', 'F.Cu', 0.3, [(30.85, 13.68), (31.3, 13.68), (31.88, 13.1)]),
    ('GND', 'F.Cu', 0.3, [(43.25, 11.6), (42.15, 10.5)]),
    ('GND', 'F.Cu', 0.2, [(39.0, 17.075), (39.375, 16.7), (40.1, 16.7)]),
    ('GND', 'F.Cu', 0.4, [(30.85, 13.68), (30.85, 14.35), (30.6, 14.6)]),
]
VIAS = []
STITCH = [
    (9.375, 12.28, 0.6, 0.3),
    (9.375, 16.125, 0.6, 0.3),
    (11.35, 14.15, 0.6, 0.3),
    (13.19, 12.19, 0.6, 0.3),
    (13.19, 16.125, 0.6, 0.3),
    (11.35, 16.5, 0.6, 0.3),
    (7.75, 9.35, 0.6, 0.3),
    (7.75, 11.35, 0.6, 0.3),
    (7.75, 12.95, 0.6, 0.3),
    (7.75, 14.55, 0.6, 0.3),
    (7.75, 16.15, 0.6, 0.3),
    (7.75, 17.75, 0.6, 0.3),
    (7.75, 18.95, 0.6, 0.3),
    (15.2, 17.35, 0.6, 0.3),
    (15.2, 19.0, 0.6, 0.3),
    (9.85, 22.68),
    (8.6, 23.575),
    (7.25, 25.45, 0.6, 0.3),
    (1.5, 25.7075, 0.6, 0.3),
    (1.2, 28.7, 0.6, 0.3),
    (2.2, 28.64, 0.6, 0.3),
    (4.74, 30.1, 0.6, 0.3),
    (11.44, 25.75),
    (11.63, 23.15, 0.6, 0.3),
    (14.75, 22.75, 0.6, 0.3),
    (21.15, 24.15, 0.6, 0.3),
    (22.7, 22.89, 0.6, 0.3),
    (26.5, 25.22, 0.6, 0.3),
    (31.1, 20.9, 0.6, 0.3),
    (26.2, 20.8, 0.6, 0.3),
    (26.0, 21.6, 0.6, 0.3),
    (44.0, 23.5, 0.6, 0.3),
    (42.1, 20.2, 0.6, 0.3),
    (42.038, 17.812),
    (52.15, 25.75, 0.6, 0.3),
    (47.25, 28.55, 0.6, 0.3),
    (30.6, 14.6),
    (45.255, 24.3, 0.6, 0.3),
    (43.205, 23.53, 0.6, 0.3),
    (43.6, 29.58, 0.6, 0.3),
    (21.6, 18.6, 0.6, 0.3),
    (21.88, 19.4, 0.6, 0.3),
    (43.25, 10.2, 0.6, 0.3),
    (46.25, 9.45),
    (46.27, 6.5575, 0.6, 0.3),
    (48.2, 12.95),
    (48.25, 18.6, 0.6, 0.3),
    (48.819, 19.169, 0.6, 0.3),
    (51.9, 16.87, 0.6, 0.3),
    (51.9, 13.72, 0.6, 0.3),
    (51.9, 10.57, 0.6, 0.3),
    (49.2, 1.7, 0.6, 0.3),
    (52.1, 4.6, 0.6, 0.3),
    (37.75, 15.0, 0.6, 0.3),
    (23.3, 10.4, 0.6, 0.3),
    (24.1, 10.4, 0.6, 0.3),
    (24.9, 10.4, 0.6, 0.3),
    (25.7, 10.4, 0.6, 0.3),
    (23.3, 12.4, 0.6, 0.3),
    (24.1, 12.4, 0.6, 0.3),
    (24.9, 12.4, 0.6, 0.3),
    (22.2, 6.75, 0.6, 0.3),
    (29.66, 8.0, 0.6, 0.3),
    (30.6, 3.72, 0.6, 0.3),
    (29.3, 8.85, 0.6, 0.3),
    (18.7, 9.96, 0.6, 0.3),
    (25.75, 6.02, 0.6, 0.3),
    (33.45, 8.75, 0.6, 0.3),
    (31.7, 10.65, 0.6, 0.3),
    (39.8, 18.1, 0.6, 0.3),
    (33.0, 21.45, 0.6, 0.3),
    (5.5, 2.05, 0.6, 0.3),
    (36.79, 3.6, 0.6, 0.3),
    (39.1, 3.6, 0.6, 0.3),
    (19.0, 13.2, 0.6, 0.3),
    # second vias, one per stub listed at the end of TRACKS
    (21.75, 24.75, 0.6, 0.3),
    (22.7, 23.7, 0.6, 0.3),
    (4.9, 2.65, 0.6, 0.3),
    (3.2, 30.1, 0.6, 0.3),
    (18.15, 13.2, 0.6, 0.3),
    (31.88, 13.1, 0.6, 0.3),
    (42.15, 10.5, 0.6, 0.3),
    (40.1, 16.7, 0.5, 0.3),
]

# Ground on the three lower layers: In1.Cu is the solid reference plane under
# the F.Cu signal layer and carries no tracks. In2.Cu is the reference plane
# under B.Cu and takes a track only when no outer-layer path exists, never
# under a B.Cu lane. B.Cu is the second signal layer (EPD lane, I2C, crossing
# hops), where a trace stays reachable for probing and rework, with GND pour
# in the rest. Plain rectangles: pcbnew's filler intersects every zone
# with the real Edge.Cuts profile (corner arcs and the island slot included)
# minus copper_edge_clearance, and the keep-outs below cut the antenna strip
# out of every layer and the sensor island out of every layer but In1.Cu's
# bridge strip (BRIDGE_GND).
_FULL = [(BBOX[0], BBOX[1]), (BBOX[2], BBOX[1]), (BBOX[2], BBOX[3]),
         (BBOX[0], BBOX[3])]
COPPER_ZONES = [
    ("GND", "In1.Cu", _FULL),
    ("GND", "In2.Cu", _FULL),
    ("GND", "B.Cu", _FULL),
]

# Pour-to-copper clearance of the GND zones, equal to the Default netclass
# clearance: plane copper stays between signal vias 1mm apart.
ZONE_CLEARANCE = 0.2

ALL_CU = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
if LAYERS == 2:
    ALL_CU = ["F.Cu", "B.Cu"]
    COPPER_ZONES = [z for z in COPPER_ZONES if z[1] in ALL_CU]
KEEPOUTS = [
    # marker area (no restrictions): HV clearance relaxes to 0.18mm here so
    # the 0.5mm-pitch FPC escape routing is legal (see pcb.py .kicad_dru)
    dict(name="fpc-fanout", layers=ALL_CU,
         rect=(PLACE.get("J4", (0, 0))[0] - 5.575, PLACE.get("J4", (0, 0))[1] - 6.8,
               PLACE.get("J4", (0, 0))[0] + 0.425, PLACE.get("J4", (0, 0))[1] + 6.7),
         tracks=False, vias=False, fills=False, pads=False),
    # MINI-1 antenna section to the west edge: no copper on any layer and no
    # part courtyard (Espressif HDG)
    dict(name="antenna", layers=ALL_CU, rect=ANTENNA,
         tracks=True, vias=True, fills=True, pads=False),
    # RF margin east of the antenna strip: no tracks or vias; GND pour stays
    # allowed as the antenna's counterpoise
    dict(name="antenna-margin", layers=ALL_CU,
         rect=(ANTENNA[2], ANTENNA[1], ANTENNA[2] + 1.7, ANTENNA[3]),
         tracks=True, vias=True, fills=False, pads=False),
    # No plane copper beside the antenna's north end: the mounting-hole
    # corner (H1's courtyard and the strip south of it down to the antenna
    # keep-out) is clear on In1.Cu, In2.Cu and B.Cu. It ends at the west edge
    # of SW3's courtyard. Tracks and vias stay legal.
    dict(name="h1-corner", layers=["In1.Cu", "In2.Cu", "B.Cu"],
         rect=(0.0, 0.0, H1_CORNER_X, ANTENNA[1]),
         tracks=False, vias=False, fills=True, pads=False),
    # No copper POUR on the sensor island (Bosch thermal-fidelity guidance;
    # the slot does the rest): F.Cu, In2.Cu and B.Cu over all of ISLAND,
    # In1.Cu over ISLAND less BRIDGE_GND, the GND strip across the north
    # bridge (two In1.Cu rectangles, east and south of the strip). Tracks and
    # vias stay legal: the LGA's escape traces are unavoidable. Keep vias off
    # the die pads (via-in-pad wicks solder on an LGA).
    dict(name="U5-sensor", layers=["F.Cu", "In2.Cu", "B.Cu"], rect=ISLAND,
         tracks=False, vias=False, fills=True, pads=False),
    dict(name="U5-sensor-in1-east", layers=["In1.Cu"],
         rect=(BRIDGE_GND[2], ISLAND[1], ISLAND[2], BRIDGE_GND[3]),
         tracks=False, vias=False, fills=True, pads=False),
    dict(name="U5-sensor-in1-south", layers=["In1.Cu"],
         rect=(ISLAND[0], BRIDGE_GND[3], ISLAND[2], ISLAND[3]),
         tracks=False, vias=False, fills=True, pads=False),
    # The east bridge carries no copper on any layer; the sensor's nets cross
    # the north bridge only.
    dict(name="east-bridge", layers=ALL_CU, rect=EAST_BRIDGE,
         tracks=True, vias=True, fills=True, pads=True),
]
if LAYERS == 2:
    # no inner layers: the In1.Cu island areas go, the rest keep their outer
    # layers
    KEEPOUTS = [dict(k, layers=[l for l in k["layers"] if l in ALL_CU])
                for k in KEEPOUTS if set(k["layers"]) & set(ALL_CU)]

# Reference-designator overrides for refs kept on F.SilkS (add_footprints'
# KEEP_SILK_REFS, empty today). Tuple is (x, y, size_mm, angle_deg),
# board-relative like PLACE.
REF_POS = {}

# Footprint F.SilkS graphic items relocated to F.Fab: U1's pin-1 triangle (a
# POLY) sits over a neighbouring pad while the module outline stays on silk.
SILK_TO_FAB = {"U1": "poly"}

# 3D models for the footprints kicad-packages3d can't render: the six local
# footprints ship no (model) at all, and the two stock KiCad footprints (J1
# JST, J3 USB-C) reference STEP files absent from the installed 3D library.
# pcb.py attaches these after FootprintLoad. Keyed by footprint id so one entry
# covers every instance (SW1/SW2). STEP files live in local.3dmodels/
# (gitignored; regenerate with ./fetch-3dmodels.sh, which pulls them from the
# BOM's LCSC ids via easyeda2kicad) and resolve through ${KIPRJMOD}.
#
# The EasyEDA models are each authored against their own EasyEDA footprint, whose
# origin is not our footprint's origin, so the four larger parts need an offset
# to land their body on our F.Fab outline. Values were measured by rendering each
# part ALONE (no neighbours) and comparing the model silhouette bbox against the
# F.Fab rect; see the offset->board mapping below, which depends on the
# footprint's board rotation:
#   rot   0 : board displacement = (+ox, -oy)
#   rot +90: board displacement = (-oy, -ox)
#   rot -90: board displacement = (+oy, +ox)
# U1/J4 are rotated on this board, which is why their offsets look transposed.
# U5/SW1/SW2 are symmetric about their origin and need nothing.
#
# Verify any change by rendering the part in isolation and checking its body
# against the F.Fab outline. Do NOT use model-silhouette-vs-pad-centroid
# metrics: neighbouring models bleed into the measurement window, and a pad
# bbox is not the body centre for castellated/asymmetric parts.
# value = (step_filename, offset_mm(x,y,z), rotate_deg(x,y,z), scale(x,y,z))
MODELS_3D = {
    # U7 SX1231H: the stock footprint names a STEP the 3D library does not
    # ship. Its sibling has the same 5x5mm body, 0.65mm pitch and 24 leads;
    # only the exposed pad underneath is 3.2mm instead of 3.25mm.
    "Package_DFN_QFN:QFN-24-1EP_5x5mm_P0.65mm_EP3.25x3.25mm":
        ("${KICAD10_3DMODEL_DIR}/Package_DFN_QFN.3dshapes/"
         "QFN-24-1EP_5x5mm_P0.65mm_EP3.2x3.2mm.step", (0, 0, 0), (0, 0, 0), (1, 1, 1)),
    "local:ESP32-C6-MINI-1":
        ("ESP32-C6-MINI-1.step", (0, 2.70, 0), (0, 0, 0), (1, 1, 1)),
    "local:Bosch_LGA-10_2x2mm":
        ("Bosch_LGA-10_2x2mm_BMP581.step", (0, 0, 0), (0, 0, 0), (1, 1, 1)),
    "local:XUNPU_FPC-05FB-24PH20":
        # The model renders the physical truth: SMT tails at the REAR
        # (actuator) face, mouth/cable-entry slot on the far side. J4 is placed
        # pads-west / mouth-east (rot 90), so the model seats mouth-east.
        # oy=1.825 registers THREE independent features exactly (err 0.000 on
        # each), against the footprint's corrected outline: rear/actuator wall
        # on F.Fab -2.075, mouth face on F.Fab +3.325, and the gold feet
        # centred on the pad row at -1.625. The former 1.35 was fitted against
        # the 7.05mm-deep body outline that the raw-CARTESIAN_POINT bbox
        # artifact produced (archive/proofs/j3-land/ section 7), and it sat the
        # whole model 0.475mm east -- far enough that the feet (local
        # -1.500..-0.800) hung off the south end of their own 1.2mm pads
        # (-2.225..-1.025).
        ("XUNPU_FPC-05FB-24PH20.step", (0, 1.825, 0), (0, 0, 0), (1, 1, 1)),
    "local:SW_TS-1187A":
        ("SW_TS-1187A.step", (0, 0, 0), (0, 0, 0), (1, 1, 1)),
    "Connector_JST:JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal":
        ("JST_PH_S2B-PH-SM4-TB_Horizontal.step", (0.98, -3.25, 0), (0, 0, 0), (1, 1, 1)),
    "local:USB_C_Receptacle_HRO_TYPE-C-31-M-12":
        # The JLC/EasyEDA STEP has its gold SMT tails at model +y and its origin
        # at the front-shell reference, ~2.3mm from the land-pattern centroid
        # -- so the z-rot-180 that turns the model onto the footprint pivots
        # the body about that off-centre origin and needs a y offset re-derived
        # in the rotated frame, not the un-rotated value. rotate (0,0,180)
        # seats the mouth on the footprint's mouth side (+y) and the gold tails
        # on its pad row (-y), whatever the board rotation.
        # oy=-1.050 is PEG-EXACT: it puts the front shell legs and both plastic
        # posts dead on their holes (residual 0.000mm) and the rear legs 0.005mm
        # out -- that 0.005 is the model's own 4.175mm front->rear leg span vs
        # the land's 4.180mm and is irreducible. The feet then land at 6.560..
        # 7.410 inside the 6.310..7.760 pad, i.e. heel +0.250 / toe +0.350, so
        # pegs, posts AND feet register simultaneously. (The former -0.94 was a
        # compromise splitting 0.22mm between pegs and feet; that 0.22mm WAS the
        # land error the archive/proofs/j3-land pad shift removes.) Measured
        # from FACE VERTICES only -- a raw CARTESIAN_POINT bbox picks up LINE /
        # AXIS2_PLACEMENT_3D parameterisation origins that own no geometry.
        ("USB_C_Receptacle_HRO_TYPE-C-31-M-12.step", (0, -1.050, 0), (0, 0, 180), (1, 1, 1)),
}

# Functional silkscreen. Every authored label is >=0.8mm text / >=0.15mm
# stroke (JLCPCB reliable-silk minimum, DRC-enforced via
# min_text_height/min_text_thickness) and sits on exposed silk beside its part.
SILK = [
    # === TOP (F.SilkS) -- beside the part each label names ===
    # Buttons, west to east: MINUS, PLUS, MODE | RST (net EN), BOOT (GPIO9).
    # Each name sits on the line just south of its button (BTN_LABEL_Y); the
    # placement keeps that line free of courtyards (a box per label).
    ("-", PLACE["SW3"][0], BTN_LABEL_Y, 0.9, 0),
    ("+", PLACE["SW4"][0], BTN_LABEL_Y, 0.9, 0),
    ("MODE", 23.85, BTN_LABEL_Y - 0.05, 0.8, 0),  # under SW5, between its ground vias
    ("RST", PLACE["SW1"][0], BTN_LABEL_Y, 0.8, 0),
    ("BOOT", PLACE["SW2"][0], BTN_LABEL_Y, 0.8, 0),
    ("CHG", 25.1, 29.0, 0.8, 0),  # directly S of D1 (charge LED), in the J1/J3 gap
    ("STATUS", 41.6, PLACE["D3"][1], 0.8, 90),  # E of D3 (status LED), centred on it
    # battery connector J1: polarity over its pads. J1.1 (x18) feeds
    # Q6's drain, whose source is VBAT and gate GND, so it is +; J1.2 (x20)
    # is GND. check_pcb.py check 12 re-derives this from the board's nets.
    # cell type and voltage, two lines west of the pin row and north of the
    # connector body (F.Fab y 23.75), where a fitted connector leaves them
    # readable
    ("BAT", 15.6, 21.7, 0.8, 0),
    ("3.7V", 15.6, 22.9, 0.8, 0),
    ("+", 18.0, 21.65, 0.9, 0),
    ("-", 20.0, 21.65, 0.9, 0),
    # EPD FPC J4: pin 1 carries the footprint's own silk dot at the north end;
    # "24" marks the south end
    ("24", round(PLACE["J4"][0] - 3.775, 3), 23.5, 0.8, 0),
    ("GND", PLACE["TP1"][0], round(PLACE["TP1"][1] + TP_S, 3), 0.8, 0),  # TP1, south of it

    # === BACK (B.SilkS, mirrored) ===
    # Project block, a footer along the south edge west of J3: product name,
    # URL, the indoor charge range as one phrase and "rev B" (holds the
    # check_pcb "rev " token). The rev line is last because the fab stamp
    # lengthens it to x 24.4 with glyphs that change per export, and only
    # that row is free of via holes over its whole length. Order and anchor
    # keep every hole 0.07 mm or more from a glyph; the block is clear of
    # every pad and of J3's shell tabs, 15mm from the nearest bench-pad
    # label. Stored justify is verbatim (SetMirrored does not flip it), so
    # "R"/top puts the lines' common edge at x6.57, the right-hand end seen
    # from the back.
    ("Low Power ePaper Thermometer\ngithub.com/antoinecellerier\n"
     f"CHARGE INDOORS 0-45°C\nrev {REV}", 6.57, 25.96, 0.8, 0, "B.SilkS", "R", "T"),
    # AE1 (the 868MHz wire land), inside the radio box: one line beside the
    # land, clear of every via hole. It is read once, when the wire goes on;
    # 86 mm is the quarter-wave length.
    ("ANTENNA WIRE 86 mm", 27.5, 2.6, 0.8, 0, "B.SilkS", "L", "C"),
    # bench pads: each name is centred on its pad, TP_S south of it, or TP_N
    # north where vias lie south. A pad with two uses carries two lines, the
    # board's own function first, then the bench function.
    *[(name, PLACE[tp][0], round(PLACE[tp][1] + dy, 3), 0.8, 0, "B.SilkS")
      for tp, name, dy in (("TP2", "GND", TP_S), ("TP6", "SCK", TP_S),
                           ("TP7", "MOSI", TP_S), ("TP9", "DIO0", TP_S),
                           ("TP10", "3V3", TP_S), ("TP11", "RST", TP_N),
                           ("TP14", "CS", TP_N), ("TP15", "DIO2", TP_S),
                           ("TP16", "SDA", TP_S), ("TP17", "SCL", TP_S))],
    # TP18's is off centre so the PREVGL via misses its letters
    *[(name, PLACE[tp][0] + dx, y, 0.8, 0, "B.SilkS", "C", "T")
      for tp, name, dx, y in (("TP8", "MISO\nCPU TX", 0, 10.05),
                              ("TP18", "PNL EN\nCPU RX", 0.1, 15.713),
                              ("TP19", "LED\nIO15", 0, 15.713))],
    # the panel column's names stand beside the pads, on the board-centre side
    *[(name, 50.06, PLACE[tp][1], 0.8, 0, "B.SilkS", "L", "C")
      for tp, name in (("TP3", "BUSY"), ("TP13", "RST"), ("TP4", "DC"),
                       ("TP5", "CS"), ("TP12", "3V3"))],
    # box titles, each in a gap of its box's line (SILK_SHAPES)
    ("868 MHz RADIO", 18.375, 1.0, 0.8, 0, "B.SilkS"),
    ("PANEL", 49.6, 23.45, 0.8, 0, "B.SilkS"),
    # Enclosure note inside the antenna keep-out outline (SILK_SHAPES): keep
    # metal, ground and the battery clear of the antenna region.
    ("2.4 GHz ANTENNA", 2.0, round((ANTENNA[1] + ANTENNA[3]) / 2, 3), 0.8, 90, "B.SilkS"),
    ("KEEP CLEAR", 3.6, round((ANTENNA[1] + ANTENNA[3]) / 2, 3), 0.8, 90, "B.SilkS"),
]

SILK_SHAPES = [
    # Antenna keep-out reminder outline on the BACK, tracing the antenna rule
    # area with the west edge inset to x0.5 for silk_edge_clearance.
    ("rect", 0.5, ANTENNA[1], ANTENNA[2], ANTENNA[3], "B.SilkS", 0.15),
    # box round the radio's bench pads and antenna land, title in the top line
    ("line", 6.7, 15.45, 30.05, 15.45, "B.SilkS", 0.15),
    ("line", 6.7, 1.0, 6.7, 15.45, "B.SilkS", 0.15),
    ("line", 30.05, 1.0, 30.05, 15.45, "B.SilkS", 0.15),
    ("line", 6.7, 1.0, 13.375, 1.0, "B.SilkS", 0.15),
    ("line", 23.375, 1.0, 30.05, 1.0, "B.SilkS", 0.15),
    # box round the panel's bench pads, title in the bottom line
    ("line", 46.6, 7.7, 52.6, 7.7, "B.SilkS", 0.15),
    ("line", 46.6, 7.7, 46.6, 23.45, "B.SilkS", 0.15),
    ("line", 52.6, 7.7, 52.6, 23.45, "B.SilkS", 0.15),
    ("line", 46.6, 23.45, 47.45, 23.45, "B.SilkS", 0.15),
    ("line", 51.75, 23.45, 52.6, 23.45, "B.SilkS", 0.15),
]

# Routed copper (generator/pcb_routes.py, checked in): pcb_routes.py IS the
# board's copper once a GUI routing pass is harvested (HAND_ROUTED sentinel:
# harvested verbatim, no dogleg expansion in pcb.py; route.py refuses to
# overwrite it). Hand-tweaks there are fine (same data format).
HAND_ROUTED = False
if not _os.environ.get("PCB_NO_ROUTES"):
    try:
        import pcb_routes as _routes
        TRACKS = TRACKS + _routes.TRACKS
        VIAS = VIAS + _routes.VIAS
        HAND_ROUTED = getattr(_routes, "HAND_ROUTED", False)
    except ImportError:
        pass

# ---------------------------------------------------------------------------
# Two-layer variant copper (PCB_LAYERS=2 only; the 4-layer board never sees
# it): GND links the variant adds where B.Cu lanes cut its only pour into
# islands, the vias those links need (STITCH_2L), and GND vias it drops
# because they reach only the inner planes.
TRACKS_2L = [
    # U1: east GND pin 14 to the south-east corner stub, joining the pour
    # pieces under the module (the centre pad reaches them through its
    # (11.35, 16.5) via, south of the SDA lane)
    ('GND', 'F.Cu', 0.3, [(15.2, 17.35), (15.2, 19.0)]),
    # U1: south-east corner pad out to the main pour
    ('GND', 'F.Cu', 0.2, [(16.3, 20.1), (16.3, 21.2), (16.65, 21.55)]),
    # U1: west GND column out to the main pour
    ('GND', 'F.Cu', 0.3, [(7.35, 20.05), (7.35, 20.5), (6.0, 21.85)]),
    # sensor island: across the bridge on B.Cu
    ('GND', 'B.Cu', 0.3, [(49.2, 1.7), (49.0, 1.5), (47.1, 1.5), (46.6, 2.0), (46.6, 2.3)]),
    # R2 to the J3 shield stub
    ('GND', 'F.Cu', 0.2, [(33.0, 21.45), (32.45, 20.9), (31.1, 20.9)]),
    # C39 / C41 / C5 / D5 pour east of the RF chain, south to the main pour
    ('GND', 'F.Cu', 0.6, [(30.85, 15.7), (31.76, 15.7), (32.16, 16.1), (32.16, 20.54)]),
    # C33's via to U7's exposed-pad via, between bench pad TP15 and MOSI
    ('GND', 'B.Cu', 0.2, [(19.0, 13.2), (19.65, 13.85), (22.4, 13.85), (23.3, 12.95), (23.3, 12.4)]),
    # U7: GND pin 20 east between L3 and the pull-ups, then south to C39.2
    ('GND', 'F.Cu', 0.2, [(27.0, 12.445), (27.03, 12.415), (29.94, 12.415), (30.2, 12.675), (30.2, 13.2), (30.68, 13.68), (30.85, 13.68)]),
    # D5's pocket (between the EPD_PWR_EN lane at x 32.55 and the panel
    # diagonals): west under D5 to C41.2, on the main pour
    ('GND', 'F.Cu', 0.3, [(33.45, 8.75), (32.775, 8.75), (31.85, 9.675), (31.7, 9.675)]),
]
STITCH_2L = [(16.65, 21.55, 0.6, 0.3), (6.0, 21.85, 0.6, 0.3)]
STITCH_DROP_2L = [(33.0, 21.45), (33.45, 8.75), (51.9, 16.87), (51.9, 13.72), (51.9, 10.57)]
if LAYERS == 2:
    TRACKS = TRACKS + TRACKS_2L
    STITCH = [s for s in STITCH if tuple(s[:2]) not in STITCH_DROP_2L] + STITCH_2L
