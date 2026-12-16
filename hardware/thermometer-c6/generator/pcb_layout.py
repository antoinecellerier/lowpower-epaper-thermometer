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

Rev B floorplan (45x32 body, 4 layers, every assembled part on the top side):
  north     button row on the north border (y -9..-1.4): MINUS, PLUS, MODE,
            a gap, RST, BOOT; H1 in the NW corner west of it
  NW        the SX1231H between the button row and U1, its RF chain in a
            band under the buttons running east to the antenna wire hole
  west      U1 MINI-1, antenna end at the west edge, antenna strip under a
            four-layer copper keep-out that starts 3mm south of H1's head
  SW        charger, LDO, battery FET and VBAT divider below U1
  south     J1 battery JST (mouth south) and J3 USB-C (mouth south), 3mm
            apart; H2 mount in the SE corner
  east      J4 FPC centred on y16, the panel capacitor column west of it,
            the booster and EPD gate west of that
  NE        U5 on an island inside a closed L slot (no pour on any layer),
            joined to the board by a north bridge (its tracks) and an east
            bridge (no copper)
  MINI-1 rot 90 pad sides: EAST col s->n: 12 IO0, 13 IO1, 14 GND, 15 SDA,
  16 SCL, 17 D-, 18 D+, 19 GATE, 20 LED, 21 NC, 22 IO8, 23 BOOT, 24 MOSI;
  NORTH row w->e: 31 TXD0, 30 RXD0, 29 BUSY, 28 RST, 27 DC, 26 CS, 25 SCK;
  SOUTH row w->e: 1 GND, 2 GND, 3 3V3, 4 NC, 5 ADC, 6 VDIV_EN, 7 NC, 8 EN,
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

# size is the 45x32 body, whose NW corner is the coordinate origin. corner_r
# rounds every convex corner of the outline with an arc centred on that
# corner's (corner_r, corner_r) inset point. H2 (SE) sits exactly on its inset
# point, so that corner's arc is CONCENTRIC with the hole and the 2.2mm hole
# keeps a uniform 1.10mm of material out to the edge. H1 sits on the body's
# NW inset point, 2.2mm from the west edge. Radius == the mount inset is what
# makes the arc tangent to both edges. size is the CENTRELINE rectangle (plots
# show it plus the 0.1mm Edge.Cuts stroke).
#
# 45mm, not 44: J3's courtyard (mouth on the south edge) and J4's (centred on
# y16) overlap in y, so J3 must end west of J4; J1's courtyard must stay 10mm
# from the antenna strip; and the two connectors keep 3mm between their
# courtyards. At 44mm those three leave J1 0.6mm short of the antenna
# distance; at 45mm J1 clears it by 0.01mm and J3 clears J4 by 0.36mm.
#
# The board extends `north` mm above that rectangle for the button row, so the
# north edge lies at y = -north and every coordinate of the 45x32 body keeps
# its value. H1 sits on the NW inset point of the extended outline.
BOARD = dict(origin=(100.0, 100.0), size=(45.0, 32.0), corner_r=2.2,
             north=9.0)
NORTH_Y = -BOARD["north"]
# Bounding box of the outline, (x1, y1, x2, y2).
BBOX = (0.0, NORTH_Y, BOARD["size"][0], BOARD["size"][1])


def outline_vertices():
    """Outline corner points clockwise from the NW corner, each with its
    corner radius: [(x, y, r), ...]."""
    w, h = BOARD["size"]
    r = BOARD["corner_r"]
    return [(0.0, NORTH_Y, r), (w, NORTH_Y, r), (w, h, r), (0.0, h, r)]


# Sensor island: a closed L-shaped slot, 1.0mm wide (JLC non-plated slot
# minimum), drawn as the path a 1.0mm bit leaves. Its centreline runs down a
# vertical leg at x=leg_x, turns east through a bend of radius bend_r and runs
# along a horizontal leg at y=leg_y. Both ends are full-radius and stop
# `bridge` mm short of the board edge, leaving a north bridge (the island's
# only copper path) and an east bridge (no copper on any layer). The bend
# leaves a 0.5mm radius on the island side and 1.5mm on the board side.
# pcb.py draws it as a closed Edge.Cuts contour; ISLAND is the slot's
# bounding region out to the north and east edges, island and both bridges.
# No layer pours there except In1.Cu inside BRIDGE_GND: the north bridge
# carries GND as an In1.Cu strip, which ends at the stitch via at
# (40.65, NORTH_Y + 1.6) just east of the bridge (thermal model:
# verify/thermal.py). The strip is the return path for the three F.Cu tracks
# of the bridge (+3V3, SCL, SDA at 0.6/1.0/1.4mm below the north edge).
SLOT = dict(leg_x=39.1, leg_y=NORTH_Y + 6.5, width=1.0, bend_r=1.0, bridge=2.0)
SLOT_N_END = NORTH_Y + SLOT["bridge"] + SLOT["width"] / 2  # centre y, north end
SLOT_E_END = BOARD["size"][0] - SLOT["bridge"] - SLOT["width"] / 2  # centre x
ISLAND = (SLOT["leg_x"] - SLOT["width"] / 2, NORTH_Y,
          BOARD["size"][0], SLOT["leg_y"] + SLOT["width"] / 2)
# In1.Cu GND strip across the north bridge, the return path under the three
# F.Cu tracks; its east and south sides stop 0.3mm past the bridge via.
BRIDGE_GND = (ISLAND[0], ISLAND[1], 40.95, NORTH_Y + 1.9)
EAST_BRIDGE = (SLOT_E_END, SLOT["leg_y"] - SLOT["width"] / 2,
               BOARD["size"][0], SLOT["leg_y"] + SLOT["width"] / 2)

DEFAULT_VIA = dict(diameter=0.6, drill=0.3)
STITCH_VIA = dict(diameter=0.5, drill=0.3)

PLACE = {
    # mounts: NW and SE corner insets, concentric with the corner arcs
    "H1": (2.2, -6.8, 0),
    "H2": (42.8, 29.8, 0),

    # U1: antenna end 0.3mm inside the west edge, antenna strip starting 3mm
    # south of H1's screw head
    "U1": (11.35, 14.15, 90),

    # RST and BOOT buttons above U1; the BOOT pull-up between SW2 and the
    # EPD gate
    "R7": (32.2, -0.2, 90),
    "R25": (21.5, 3.8, 180),

    # under U1's south row, outside its 1.2mm fan-out ring: C7/C8 at pin 3, C29
    # at pin 5 (VBAT_ADC) with R21, C9 at pin 8
    "C8": (8.9, 22.2, 270),
    "C7": (7.5, 22.8, 270),
    "C29": (11.15, 22.15, 0),
    "R21": (10.3, 24.05, 270),
    "C9": (13.35, 22.15, 0),

    # EN pull-up at the north end of EN, between U1's north row and SW1. South
    # of U1 its +3V3 pad sat east of the VBAT_ADC and VDIV_EN tracks with no
    # F.Cu path and no via spot; here EN surfaces for SW1 anyway and +3V3
    # costs one via off the B.Cu trunk

    # VBAT divider below the south row: Q5 gate driver with R19 (VDIV_EN from
    # pin 6, on F.Cu down x12.25 between C29.2 and C9.1), Q4 high-side switch
    # with R18 (gate to source) and R20 to the ADC node
    "Q5": (11.4, 27.2, 270),
    "R19": (11.95, 24.6, 180),
    "Q4": (8.9, 29.2, 90),
    "R18": (11.75, 29.8, 0),
    "R20": (9.1, 24.95, 90),

    # charger, load share and VBUS sense in the SW strip, as far from U5 as the
    # outline allows. Q1 faces its VBAT drain north so the gate (pin 1) sits
    # on the west side with R5.1 and U4.4, and VBAT runs between Q1's gate
    # and source pads down to C6.1 and U4.3. C30, the charger's input
    # capacitor, lies between R5 and U4 with its VBUS pad 2.0mm from U4.4:
    # VBUS comes up through one via at (4.3, 28.1) east of that pad and
    # reaches U4.4, C30.1 and, past it, Q1.1 and R5.1 on F.Cu. C30.2 has its
    # own GND via south of the pad.
    "U4": (4.95, 30.1, 180),
    "C6": (6.3, 26.85, 0),
    "C30": (2.15, 27.3, 180),
    "R3": (2.2, 30.1, 90),
    "Q1": (4.85, 23.75, 90),
    "R5": (2.55, 25.1975, 270),
    "R22": (13.8, 26.55, 90),
    "R23": (13.65, 23.85, 90),

    # 32k crystal beside pins 12/13 on F.Cu, a load cap at each crystal pad
    "Y1": (18.4, 18.55, 270),
    "C11": (20.6, 16.9, 0),
    "C10": (20.6, 20.2, 0),
    "R9": (20.6, 18.55, 90),

    # status LED and its resistor north-east of the LDO, south of the EPD
    # lanes, where LED_STATUS and the cathode can each take a via
    "D3": (22.4, 9.2, 90),
    "R8": (23.7, 8.6, 90),

    # LDO on U1's north-east flank (>= 20mm from U5), VSYS caps at its input
    # pins
    "U2": (19.55, 11.2, 90),
    "C1": (23.7, 13.7, 0),
    "C2": (23.5, 11.8, 0),
    "C3": (19.9, 7.45, 90),
    "C4": (18.6, 8.05, 90),

    # VBUS to VSYS diode and VBUS bulk cap between the LDO and USB-C
    "D2": (26.1, 16.45, 0),
    "C5": (30.85, 16.65, 90),

    # battery JST and USB-C on the south edge, mouths south, 3mm apart; battery
    # FET just north-east of J1's pins; USB ESD and TVS at J3; only low parts
    # in the gap
    "J1": (19.0, 27.0, 0),
    "Q6": (23.2, 21.4, 180),
    "J3": (31.92, 28.84, 0),
    "U3": (28.1, 20.8, 90),
    "D7": (31.1, 20.7, 270),
    "R1": (25.9, 29.35, 270),
    "R2": (33.2, 22.45, 90),
    "D1": (24.55, 26.7, 90),
    "R4": (25.1, 24.05, 270),

    # EPD gate: R24 west of the gate column (its EPD_PWR_EN pad faces south),
    # C15 at Q2's drain with its GND pad north, beside the one via spot
    "Q2": (24.4, 4.45, 270),
    "R24": (21.9, 6.0, 270),
    "R12": (23.3, 6.55, 270),
    "C28": (26.55, 2.45, 270),
    "C15": (26.65, 5.3, 90),
    "C14": (25.1, 9.05, 270),
    "R17": (35.75, 15.8, 0),

    # booster: hot loop L1/Q3/D4/C17, charge pump north of it
    "L1": (28.5, 9.9, 0),
    "Q3": (33.7, 8.05, 180),
    "R13": (36.35, 9.45, 0),
    "R14": (36.3, 6.6, 90),
    "D4": (32.35, 11.8, 90),
    "C17": (29.25, 13.35, 180),
    "C16": (30.55, 6.45, 180),
    "D5": (28.35, 2.85, 270),
    "D6": (32.0, 4.1, 0),
    "C18": (36.3, 3.7, 0),

    # J4 centred on y16 at the east edge, panel capacitors west and south of it
    "J4": (40.075, 16.0, 90),
    "C19": (35.7, 11.6, 180),
    "C20": (35.7, 13.85, 180),
    "C21": (35.7, 17.6, 180),
    "C22": (35.7, 19.65, 180),
    "C23": (35.7, 22.05, 180),
    "C24": (41.55, 25.75, 0),
    "C25": (38.45, 26.45, 270),

    # sensor island (U5 escapes toward the north bridge) and its I2C pull-ups
    # west of the bridge, +3V3 pads north on the y0.73 feed
    "U5": (41.6, -6.0, 270),
    "C12": (43.5, -6.05, 270),
    "C13": (41.6, -4.1, 0),
    "R10": (35.15, 1.24, 270),
    "R11": (36.2, 1.24, 270),

    # bench pads (bare 1.5mm, nothing assembled; "B" = bottom side). TP1 GND
    # on top, north of the charge pump. TP2 GND and TP3 BUSY on the bottom
    # north of the EPD lanes, behind SW2. TP9 RX behind SW1. TP8 TX and
    # TP4..TP7 DC/CS/SCK/MOSI in one bottom row south of the EPD via row,
    # behind U1's north pin row, west to east in lane order.
    "TP1": (33.0, 1.85, 0),
    "TP2": (21.0, 2.9, 0, "B"),
    "TP3": (24.4, 4.0, 0, "B"),
    "TP8": (9.84, 8.4, 0, "B"),
    "TP9": (10.3, 4.5, 0, "B"),
    "TP4": (12.04, 8.4, 0, "B"),
    "TP5": (14.24, 8.4, 0, "B"),
    "TP6": (16.6, 8.4, 0, "B"),
    "TP7": (18.95, 8.4, 0, "B"),

    # ---- button row on the north border, west to east ----
    # Turned 90 degrees: pin 1 is each button's west pad pair, pin 2 (GND) its
    # east pair. MINUS, PLUS, MODE, then RST and BOOT behind a 2.6mm gap.
    "SW3": (7.85, -5.15, 90),
    "SW4": (13.6, -5.15, 90),
    "SW5": (19.35, -5.15, 90),
    "SW1": (27.6, -5.15, 90),
    "SW2": (33.35, -5.15, 90),
    # ---- 868MHz radio, between the button row and U1 ----
    # U7 SX1231H unrotated: RF pins north, supply/crystal/reset west, DIO
    # south, SPI east. North side e->w 19 RXTX, 20 GND, 21 RFIO, 22 GND,
    # 23 PA_BOOST, 24 VR_PA; west side n->s 1 VBAT1, 2 VR_ANA, 3 VR_DIG,
    # 4 XTA, 5 XTB, 6 RESET; south side w->e 7 DIO0 .. 12 DIO5; east side
    # s->n 13 VBAT2, 14 GND, 15 SCK, 16 MISO, 17 MOSI, 18 NSS.
    "U7": (12.3, 2.95, 0),
    # RF chain in one row east from RFIO, in the band between the button
    # row and U7: L3, the node's shunt C39, C40, then the low-pass L5, C41,
    # L6, C42 into AE1, the wire hole in the gap between the button groups.
    # The choke L4 and VR_PA's capacitor C36 stand west of L3 over pin 24.
    "L3": (13.11, -0.74, 0),
    "L4": (11.16, -0.74, 180),
    "C36": (9.2, -0.74, 180),
    "C39": (16.2, -0.26, 270),
    "C40": (17.7, -0.74, 0),
    "L5": (19.65, -0.74, 0),
    "C41": (21.15, -0.26, 270),
    "L6": (22.65, -0.74, 0),
    "C42": (24.15, -0.26, 270),
    "AE1": (25.6, -0.3, 0),
    # crystal west of pins 4/5, decoupling north-west of pins 1..3
    "Y2": (6.3, 4.0, 0),
    "C37": (8.4, 3.7, 270),
    "C38": (8.4, 5.62, 270),
    "C31": (8.6, 0.75, 90),
    "C34": (7.58, 0.75, 90),
    "C35": (6.56, 0.75, 90),
    "C33": (15.98, 4.405, 90),
    "C32": (5.28, 0.75, 90),
    "R30": (18.5, 0.9, 0),
    "R31": (19.2, 2.375, 0),
    # ladder: one resistor under each user button's pin 1, pull-up R26
    "R27": (2.1, -2.4, 90),
    "R28": (3.15, -2.4, 90),
    "R29": (4.2, -2.4, 90),
    "R26": (3.5, -0.8, 0),
    "R6": (30.0, -0.6, 0),
    # bench pads, bottom side: +3V3 and the radio's RESET
    "TP10": (12.3, -0.55, 0, "B"),
    "TP11": (2.6, 4.5, 0, "B"),
}

# EPD lane. The six EPD lines leave U1 pins 29..24 in the order J4 pins 9..14
# receive them (BUSY, RST, DC, CS, SCK, MOSI). Pins 29..25 drop straight north
# on F.Cu to a row of 0.6/0.3 vias at y6.9 (x12.15..15.35, 0.8mm pitch; the
# 0.35mm mask dam allows y5.8..7.2 there); MOSI leaves pin 24 east, climbs at
# x17.0 and drops at (16.15, 6.95). On B.Cu each line rises north of the row
# to its lane, BUSY outermost: lanes at y4.7/5.1/5.5/5.9/6.3/6.95 run east,
# turn 45 degrees at x25.8..26.7 onto the diagonals x - y = 22.0 (BUSY) ..
# 18.82 (MOSI), and turn east again at x35.8..36.3 onto y13.8/14.45/15.1/
# 15.9/16.55/17.2. The via field sits east of J4's pads, under the connector
# body (J4 is not a metal body for via_rules): BUSY and MOSI at x40.2, RST and
# SCK at x41.0, DC and CS at x41.8, each 0.65mm or more from the lanes and
# tracks passing it on both layers. F.Cu runs from each pin east to its via in
# pin order. GND returns: a stitch at (10.55, 5.9) west of the via row, the
# J4.8 via north of the field, stitches inside it at (42.05, 14.3) and
# (41.45, 17.25), 0.83mm from the DC and SCK vias, and the J4.17 via and a
# stitch at x44.2 east of it. West of J4 there is no room for the field:
# C20.1 and C21.1 end at x37.15 and R17 sits between them, so no 0.6mm via clears the
# mask dam anywhere in x35..37.
#
# Bench pads on the EPD lines (TP3..TP7, bottom side, no via of their own).
# Only the outer lanes can be reached from outside the bus: BUSY's pad hangs
# north of its lane on a stub at x15.0, behind SW2, and MOSI's hangs south on
# a 45 degree stub from (17.5, 6.95). DC, CS and SCK are tapped where every
# lane is open to the south, at the y6.9 via row: each stub leaves its via
# south and fans out to a pad on y8.4, behind U1's north pin row, 1.4mm or
# more from every via (pad edge to via annulus 0.35mm, the mask dam). TP8
# (RF_MISO, TXD0) takes the row's west end: pin 31 runs 1.3mm on F.Cu to a 0.5mm via
# at (10.94, 9.36) midway between the TX and DC pads, as U1.51's GND via sits
# between CS and SCK. TX, DC and CS are 2.2mm apart: the +3V3 drop on B.Cu
# west of TX and U1.51's via east of CS bound the three. The row leaves y9.15..9.81 between the pads and the
# +3V3 trunk, and the back-silk names sit over the trunk. TP9 (RF_DIO, RXD0) is
# apart from the row, behind SW1: pin 30 runs north on F.Cu to a via at
# (11.35, 6.9), the west end of the y6.9 via row, and B.Cu carries it
# north-west to the pad at (9.9, 4.2).
#
# I2C (routing plan, not a rule area). SDA/SCL go round the east end of the
# EPD lane instead of crossing it, on B.Cu between two via pairs. They leave
# pins 15/16 east on F.Cu and drop through vias at (17.35, 15.95) SDA and
# (17.45, 15.15) SCL, south of USB D-'s y14.55 run. B.Cu: SCL east along
# y15.15 to x28.8, SDA along y15.95 to x28.4, 45 degrees down to y18.2 (SCL)
# and y18.6 (SDA) between the C21.2 and C22.2 vias, east under J4's pads to
# x42.8/43.2 (east of the via field), north to y13.6/13.4, 45 degrees
# north-west under J4.MP (0.6mm clear of the R13.2 via, 1mm of the slot) to
# x36.85/37.25 and north under R14 and C18.2 to vias at (37.3, 1.75) SCL and
# (38.0, 2.2) SDA. On F.Cu each via feeds its
# pull-up by a stub west (SCL along y1.75 to R11.2, SDA along y2.55 between
# the pull-ups and C18 to R10.2) and crosses the north bridge beside +3V3.
# Near U1 the lane cannot be crossed: SW2's metal body (y up to 5.5) bars
# vias north of the lane at x14..19.2, and BOOT and GPIO8 fill the gap
# between U1.51 and C4. GND returns: the C18.2 and R14.2 vias beside the
# north run, the bridge via at (40.65, 1.6), the J4.17 stitch at x44.2.
#
# Sensor island. +3V3 reaches R10.1/R11.1 along y0.73 from C28.1 (0.3mm,
# under D5 at y2.15), crosses the bridge at y0.6 into U5.1 and U5.10/C12.1,
# and loops round C12 and C13 (x44.3, y5.55) to C13.1, U5.6 and U5.5, the
# only F.Cu way past the GND pads on U5's east side. SCL enters U5.2 from the
# north, SDA runs down x40.05 beside the slot into U5.4. U5.3 takes the
# bridge via directly; U5.8/U5.9/C12.2/C13.2, enclosed by the +3V3 loop,
# reach it through a via at (43.5, 4.45) and a B.Cu hop under U5.
#
# PREVGH/PREVGL. Both must cross the EPD lanes and the I2C path on F.Cu, and
# the only F.Cu column for that is x32..34.25 between D4/C5/D7 and the
# capacitor column: PREVGH at x32.15-32.25, PREVGL (down from D6 over a B.Cu
# hop under Q3) at x32.875-33.1. They drop south of the I2C path at (32.25,
# 20.7) and (33.1, 19.35) and run east on B.Cu to vias east of J4's pads:
# J4.21 and J4.23 cannot be entered from the west (C22.1 and C23.1 leave a
# 0.7mm corridor, no room for a jog), and J4.20's link to C23.1 holds that
# corridor. PREVGL takes the north B.Cu lane and loops round the J4.21 via
# so the two lanes never cross. The C5.2 and C22.2 vias sit off the column.
#
# Crossing U1 (routing plan, not a rule area). The antenna keep-outs bar every
# layer west of the module and the pin rows have 0.4mm gaps, so a net going
# from the south of U1 to its north or east side crosses under the module on
# B.Cu. Three do. +3V3 comes down x8.56 from the y10.06 trunk to a via at
# (8.95, 18.3) inside the south row and reaches pin 3 on F.Cu, which lets EN
# pass under that F.Cu stub. EN goes from a via at (12.95, 17.9) west along
# y19.6 and north at x7.0, between the antenna margin (x6.55) and the x7.75
# stitch column, to a via at (7.0, 6.6) for R6 and SW1. VSYS leaves Q1.2
# east to a via at (6.8, 24.69), climbs 45 degrees under C7 to y21.2, runs
# east below the south row, north at x14.26 between the centre-pad
# vias (x13.325) and the east-side stitches (x15.2), and east along y13.5 to
# a via at (21.6, 13.5) between U2 and C1. On F.Cu it feeds U2.1 and U2.3
# along y13.5 and C1.1, and C1.1 drops straight to D2.1.
#
# BOOT and RF_NSS (GPIO8) leave pins 23/22 north on F.Cu at x17.5 and x17.9, in the
# gap between MOSI's stub and C4. BOOT joins SW2's two pin-1 pads along y1.025
# and climbs x20.99 to R7.2; RF_NSS passes north of the SW2.2 via along y3.0
# to a via at (20.6, 3.9), and B.Cu takes it north into the radio strip.
# USB D+ leaves pin 18 east along y14.15 and D- jogs from pin 17 to y14.55,
# between the VSYS join (south edge y13.75) and the I2C escape vias. The
# C1.1-D2.1 link closes F.Cu between C1 and D2, so the pair turns south at
# x22.15/21.75, steps east to x22.55/22.15 past C11 and the C11.2 via
# (21.6, 18.6) and runs east south of D2's pads on F.Cu: D+ along y17.7
# and down into U3.4, D- along y18.35 into U3.6 (D- is 1.8mm shorter). VBUS
# stays out of the pair's way: D2.2 feeds C5.1 and D7.1 east of U3, and U3.5
# takes it from the (30.05, 20.35) via through the east half of the gap
# between U3's pad rows; U3.2's GND link holds the west half.
# Q2's gate and +3V3 both cross the EPD lanes on F.Cu, and Q2.1 sits behind
# Q2.2 (+3V3) and Q2.3 (EPD_VCC), whose corners leave 0.53mm. The gate climbs
# x22.65 between R24 and R12 to a via at (22.8, 1.75) and hops on B.Cu to a
# via at (25.35, 2.0) above Q2.1. The trunk stops at R25.1; +3V3 goes on
# through R7.1 to a y0.95 line along the north edge that drops into Q2.2
# (which feeds R12.1 below it) and ends on C28.1, the hand-over point for
# the sensor island's +3V3.
# LED_STATUS and EPD_PWR_EN. Pins 19/20 face a pocket closed on F.Cu by
# GPIO8, U2.1 and USB D+, so both drop to B.Cu at (17.45, 11.65) and (17.45,
# 12.65) and run east under U2 between the +3V3 trunk (y10.06) and VSYS
# (y13.5). EPD_PWR_EN surfaces at (21.2, 8.75) and climbs F.Cu to R24.2;
# R24.1 joins the gate column at y5.49. LED_STATUS passes north of that via
# along y7.6, 0.45mm south of the MOSI lane, and surfaces at (23.7, 10.1)
# under R8.1. D3's cathode shares U2.2's via.

# U1's module body spans local x -11.05..5.65, y -6.65..6.65 (F.Fab) at rot 90.
# The antenna section is the module's west end, up to local x -6.5.
_U1X, _U1Y = PLACE.get("U1", (0, 0))[:2]
ANTENNA = (0.0, round(_U1Y - 6.70, 3), round(_U1X - 6.50, 3), round(_U1Y + 6.70, 3))

# ---------------------------------------------------------------------------

# Authored GND copper. F.Cu carries no pour, so every F.Cu GND pad reaches
# the In1/In2/B.Cu planes through a STITCH via, joined to it by a short F.Cu
# stub on the pad's outer side where via_rules.py allows one. Pads 1mm or less
# apart may share a via; no decoupling or booster capacitor shares one with
# the booster, the charger or the USB shell. U1's GND centre pad is nine
# segments: the four corner segments and the middle one carry a via, and a
# 0.5mm F.Cu grid through the nine centres joins the rest to them. U1's west column (36..48) cannot take a via on its outer,
# antenna side: its stubs start at x6.7, east of the antenna-margin keep-out,
# and pair up on vias at x7.75 under the module. J3's GND pads tie to the
# shell legs, which are plated through-holes. No GND via sits on the EPD
# lanes or on the I2C and PREVGH paths planned above.
#
# C4.2 and C3.2 have no via spot between the EPD lanes, the +3V3 trunk and
# BOOT/GPIO8: C4.2 links to C3.2 and C3.2 to SW2.2's east pad, whose via
# serves all three. U2.2 leaves through the gap between U2's pad rows to a
# via east of the LDO at (21.3, 11.2). U3.2 leaves west between U3's pad
# rows to two vias west of U3.1, the only legal spots within 2.6mm of it.
# D3.1 links 1.6mm south-west to that via. U1.51 sits behind pins 24/25,
# MOSI's escape and the via row: a 0.15mm link passes between the two pin
# corners (0.2mm clear of each) to a via at (15.24, 9.36) under the module.
# C15.2's via at (26.935, 3.865) is the one spot north-east of the EPD lanes
# between C28 and D5; C14.2's at (25.75, 10.95) leaves the pad's west side
# to R8 and the LED_STATUS via. C18.2 and R14.2 keep separate vias east of the I2C
# north run. C20.2 has no spot of its own (the EPD diagonal runs under it)
# and shares C19.2's via, 0.8mm away. On the sensor island only the via at
# (40.65, 1.6) meets a plane (the In1.Cu bridge strip); the via at
# (43.5, 4.45) joins F.Cu to the B.Cu hop.
TRACKS = [
    ('GND', 'F.Cu', 0.25, [(6.7, 9.35), (7.35, 9.35), (7.75, 9.75)]),  # U1.36
    ('GND', 'F.Cu', 0.25, [(6.7, 10.15), (7.35, 10.15), (7.75, 9.75)]),  # U1.37
    ('GND', 'F.Cu', 0.25, [(6.7, 10.95), (7.35, 10.95), (7.75, 11.35)]),  # U1.38
    ('GND', 'F.Cu', 0.25, [(6.7, 11.75), (7.35, 11.75), (7.75, 11.35)]),  # U1.39
    ('GND', 'F.Cu', 0.25, [(6.7, 12.55), (7.35, 12.55), (7.75, 12.95)]),  # U1.40
    ('GND', 'F.Cu', 0.25, [(6.7, 13.35), (7.35, 13.35), (7.75, 12.95)]),  # U1.41
    ('GND', 'F.Cu', 0.25, [(6.7, 14.15), (7.35, 14.15), (7.75, 14.55)]),  # U1.42
    ('GND', 'F.Cu', 0.25, [(6.7, 14.95), (7.35, 14.95), (7.75, 14.55)]),  # U1.43
    ('GND', 'F.Cu', 0.25, [(6.7, 15.75), (7.35, 15.75), (7.75, 16.15)]),  # U1.44
    ('GND', 'F.Cu', 0.25, [(6.7, 16.55), (7.35, 16.55), (7.75, 16.15)]),  # U1.45
    ('GND', 'F.Cu', 0.25, [(6.7, 17.35), (7.35, 17.35), (7.75, 17.75)]),  # U1.46
    ('GND', 'F.Cu', 0.25, [(6.7, 18.15), (7.35, 18.15), (7.75, 17.75)]),  # U1.47
    ('GND', 'F.Cu', 0.25, [(6.7, 8.2), (6.7, 9.35)]),  # U1.50 -> U1.36
    ('GND', 'F.Cu', 0.25, [(6.7, 18.95), (7.75, 18.95)]),  # U1.48
    ('GND', 'F.Cu', 0.25, [(6.7, 20.1), (6.7, 18.95)]),  # U1.53
    ('GND', 'F.Cu', 0.25, [(7.35, 20.05), (7.35, 19.35), (7.75, 18.95)]),  # U1.1
    ('GND', 'F.Cu', 0.25, [(8.15, 20.05), (8.15, 19.35), (7.75, 18.95)]),  # U1.2
    # U1.49: the nine centre-pad segments, three rows and three columns
    ('GND', 'F.Cu', 0.5, [(9.375, 12.175), (11.35, 12.175), (13.325, 12.175)]),
    ('GND', 'F.Cu', 0.5, [(9.375, 14.15), (11.35, 14.15), (13.325, 14.15)]),
    ('GND', 'F.Cu', 0.5, [(9.375, 16.125), (11.35, 16.125), (13.325, 16.125)]),
    ('GND', 'F.Cu', 0.5, [(9.375, 12.175), (9.375, 14.15), (9.375, 16.125)]),
    ('GND', 'F.Cu', 0.5, [(11.35, 12.175), (11.35, 14.15), (11.35, 16.125)]),
    ('GND', 'F.Cu', 0.5, [(13.325, 12.175), (13.325, 14.15), (13.325, 16.125)]),
    ('GND', 'F.Cu', 0.25, [(16.25, 17.35), (15.2, 17.35)]),  # U1.14
    ('GND', 'F.Cu', 0.25, [(15.35, 20.05), (15.2, 20.05), (15.2, 19.0)]),  # U1.11
    ('GND', 'F.Cu', 0.25, [(16.3, 20.1), (15.75, 19.55), (15.2, 19.55)]),  # U1.52, onto U1.11's stub
    ('GND', 'F.Cu', 0.3, [(8.9, 22.68), (9.85, 22.68)]),  # C8.2
    ('GND', 'F.Cu', 0.3, [(7.5, 23.575), (8.6, 23.575)]),  # C7.2
    ('GND', 'F.Cu', 0.3, [(7.25, 26.85), (7.25, 25.45)]),  # C6.2
    ('GND', 'F.Cu', 0.3, [(2.55, 25.7075), (1.5, 25.7075)]),  # R5.2
    ('GND', 'F.Cu', 0.3, [(1.2, 27.3), (1.2, 28.7)]),  # C30.2
    ('GND', 'F.Cu', 0.3, [(2.2, 29.59), (2.2, 28.64)]),  # R3.2
    ('GND', 'F.Cu', 0.3, [(6.0875, 30.1), (4.74, 30.1)]),  # U4.2
    ('GND', 'F.Cu', 0.3, [(11.44, 24.6), (11.44, 25.75)]),  # R19.2
    ('GND', 'F.Cu', 0.3, [(10.3, 24.56), (10.3, 24.6), (11.44, 24.6)]),  # R21.2
    ('GND', 'F.Cu', 0.3, [(10.45, 26.2625), (10.45, 25.75), (11.44, 25.75)]),  # Q5.2
    ('GND', 'F.Cu', 0.3, [(11.63, 22.15), (11.63, 23.15)]),  # C29.2
    ('GND', 'F.Cu', 0.3, [(13.83, 22.15), (14.15, 22.15), (14.75, 22.75)]),  # C9.2
    ('GND', 'F.Cu', 0.3, [(13.65, 23.34), (14.16, 23.34), (14.75, 22.75)]),  # R23.2
    ('GND', 'F.Cu', 0.5, [(20.0, 24.15), (21.15, 24.15)]),  # J1.2
    ('GND', 'F.Cu', 0.3, [(24.1375, 22.35), (25.55, 22.35)]),  # Q6.1
    ('GND', 'F.Cu', 0.3, [(25.9, 29.86), (25.9, 30.81)]),  # R1.2
    ('GND', 'F.Cu', 0.3, [(28.67, 24.965), (27.6, 24.965), (27.6, 25.71)]),  # J3.A1/B12 -> shell
    ('GND', 'F.Cu', 0.3, [(35.17, 24.965), (36.24, 24.965), (36.24, 25.71)]),  # J3.A12/B1 -> shell
    ('GND', 'F.Cu', 0.3, [(31.1, 22.1), (31.1, 20.9)]),  # D7.2
    ('GND', 'F.Cu', 0.3, [(28.1, 21.9375), (28.1, 21.35), (27.55, 20.8), (26.2, 20.8)]),  # U3.2, west between U3's rows
    ('GND', 'F.Cu', 0.3, [(26.2, 20.8), (26.2, 21.4), (26.0, 21.6)]),  # U3.2, second via
    ('GND', 'F.Cu', 0.3, [(33.2, 21.94), (32.25, 21.94)]),  # R2.2
    ('GND', 'F.Cu', 0.3, [(34.75, 22.05), (34.75, 22.75), (35.5, 23.5)]),  # C23.2
    ('GND', 'F.Cu', 0.3, [(34.75, 19.65), (34.75, 20.2), (33.6, 20.2)]),  # C22.2
    ('GND', 'F.Cu', 0.3, [(34.75, 17.6), (33.65, 17.6)]),  # C21.2
    ('GND', 'F.Cu', 0.3, [(42.5, 25.75), (43.65, 25.75)]),  # C24.2
    ('GND', 'F.Cu', 0.3, [(38.45, 27.4), (38.45, 28.55)]),  # C25.2
    ('GND', 'F.Cu', 0.3, [(30.85, 15.7), (30.85, 14.95), (31.2, 14.6)]),  # C5.2
    ('GND', 'F.Cu', 0.3, [(28.3, 13.35), (27.15, 13.35)]),  # C17.2
    ('GND', 'F.Cu', 0.3, [(24.475, 13.7), (25.575, 13.7)]),  # C1.2
    ('GND', 'F.Cu', 0.3, [(24.45, 11.8), (25.6, 11.8)]),  # C2.2
    ('GND', 'F.Cu', 0.3, [(19.55, 12.338), (19.55, 11.7), (20.05, 11.2), (21.3, 11.2)]),  # U2.2, between U2's pad rows
    ('GND', 'F.Cu', 0.3, [(18.6, 7.57), (19.495, 6.675), (19.9, 6.675)]),  # C4.2 -> C3.2
    ('GND', 'F.Cu', 0.3, [(19.9, 6.675), (19.9, 5.075), (19.6, 4.775), (19.6, 3.575)]),  # C3.2
    ('GND', 'F.Cu', 0.3, [(25.1, 9.825), (25.1, 10.3), (25.75, 10.95)]),  # C14.2
    ('GND', 'F.Cu', 0.3, [(21.08, 16.9), (21.6, 17.42), (21.6, 18.6)]),  # C11.2, east of R9, west of the USB pair
    ('GND', 'F.Cu', 0.3, [(21.08, 20.2), (22.03, 20.2)]),  # C10.2
    ('GND', 'F.Cu', 0.3, [(34.75, 11.6), (34.75, 10.2)]),  # C19.2
    ('GND', 'F.Cu', 0.3, [(34.75, 13.85), (34.75, 11.6)]),  # C20.2 -> C19.2
    ('GND', 'F.Cu', 0.3, [(36.86, 9.45), (37.75, 9.45)]),  # R13.2
    ('GND', 'F.Cu', 0.3, [(36.3, 5.6875), (37.9, 5.6875)]),  # R14.2
    ('GND', 'F.Cu', 0.3, [(37.25, 3.7), (37.25, 4.32), (37.95, 5.02)]),  # C18.2
    ('GND', 'F.Cu', 0.3, [(26.65, 4.82), (26.65, 4.15), (26.935, 3.865)]),  # C15.2
    ('GND', 'F.Cu', 0.3, [(22.4, 9.9875), (22.4, 10.1), (21.3, 11.2)]),  # D3.1 -> U2.2's via
    ('GND', 'F.Cu', 0.15, [(16.3, 8.2), (16.3, 8.3), (15.24, 9.36)]),  # U1.51, between pins 24 and 25
    ('GND', 'F.Cu', 0.3, [(28.35, 1.2), (29.6, 1.2)]),  # D5.1
    ('GND', 'F.Cu', 0.3, [(33.0, 1.85), (32.5, 1.85), (31.75, 2.6)]),  # TP1
    ('GND', 'F.Cu', 0.25, [(38.45, 13.75), (39.3, 13.75), (39.7, 13.35), (39.7, 12.95)]),  # J4.8
    ('GND', 'F.Cu', 0.25, [(38.45, 18.25), (44.2, 18.25)]),  # J4.17
    # sensor island, joined on the island only
    ('GND', 'F.Cu', 0.2, [(42.3625, -6.0), (42.3625, -5.5)]),  # U5.9 - U5.8
    ('GND', 'F.Cu', 0.2, [(42.3625, -5.5), (42.3625, -5.57), (43.5, -5.57)]),  # U5.8 - C12.2
    ('GND', 'F.Cu', 0.2, [(42.08, -4.1), (42.08, -4.4), (42.3625, -4.6825), (42.3625, -5.5)]),  # C13.2 - U5.8
    ('GND', 'F.Cu', 0.2, [(40.8375, -6.5), (40.65, -6.6875), (40.65, -7.4)]),  # U5.3 -> bridge via
    ('GND', 'F.Cu', 0.25, [(43.5, -5.57), (43.5, -4.55)]),  # C12.2 -> hop via
    ('GND', 'B.Cu', 0.25, [(40.65, -7.4), (43.5, -4.55)]),  # hop under U5 to the bridge via
    # --- rev B radio TRACKS (begin) ---
    ('GND', 'F.Cu', 0.2, [(13.275, 0.5), (13.275, 1.9)]),
    ('GND', 'F.Cu', 0.2, [(11.975, 0.5), (11.975, 1.9)]),
    ('GND', 'F.Cu', 0.2, [(14.75, 3.925), (13.3, 3.925)]),
    ('GND', 'F.Cu', 0.2, [(14.75, 3.925), (15.98, 3.925)]),
    ('GND', 'F.Cu', 0.2, [(16.2, 0.22), (15.25, 0.35)]),
    ('GND', 'F.Cu', 0.2, [(21.15, 0.22), (20.2, 0.55)]),
    ('GND', 'F.Cu', 0.2, [(24.15, 0.22), (23.2, 0.2)]),
    ('GND', 'F.Cu', 0.3, [(8.72, -0.74), (8.72, -1.75)]),
    ('GND', 'F.Cu', 0.2, [(5.28, -0.025), (6.56, 0.27), (7.58, 0.27), (8.6, 0.27), (8.72, -0.74)]),
    # --- rev B radio TRACKS (end) ---
]
VIAS = []
STITCH = [
    (9.375, 12.175, 0.6, 0.3),
    (9.375, 16.125, 0.6, 0.3),
    (11.35, 14.15, 0.6, 0.3),
    (13.325, 12.175, 0.6, 0.3),
    (13.325, 16.125, 0.6, 0.3),
    (7.75, 9.75, 0.6, 0.3),
    (7.75, 11.35, 0.6, 0.3),
    (7.75, 12.95, 0.6, 0.3),
    (7.75, 14.55, 0.6, 0.3),
    (7.75, 16.15, 0.6, 0.3),
    (7.75, 17.75, 0.6, 0.3),
    (7.75, 18.95, 0.6, 0.3),
    (15.2, 17.35, 0.6, 0.3),
    (15.2, 19.0, 0.6, 0.3),
    (19.6, 3.575),
    (9.85, 22.68),
    (8.6, 23.575),
    (7.25, 25.45, 0.6, 0.3),
    (1.5, 25.7075, 0.6, 0.3),
    (1.2, 28.7, 0.6, 0.3),
    (2.2, 28.64, 0.6, 0.3),
    (4.74, 30.1, 0.6, 0.3),
    (11.44, 25.75),
    (11.63, 23.15, 0.6, 0.3),
    (23.4, 26.6, 0.6, 0.3),
    (14.75, 22.75, 0.6, 0.3),
    (21.15, 24.15, 0.6, 0.3),
    (25.55, 22.35, 0.6, 0.3),
    (25.9, 30.81, 0.6, 0.3),
    (31.1, 20.9, 0.6, 0.3),
    (26.2, 20.8, 0.6, 0.3),
    (26.0, 21.6, 0.6, 0.3),
    (32.25, 21.94),
    (35.5, 23.5, 0.6, 0.3),
    (33.6, 20.2, 0.6, 0.3),
    (33.65, 17.6),
    (43.65, 25.75, 0.6, 0.3),
    (38.45, 28.55, 0.6, 0.3),
    (31.2, 14.6),
    (27.15, 13.35, 0.6, 0.3),
    (25.575, 13.7, 0.6, 0.3),
    (25.6, 11.8, 0.6, 0.3),
    (21.3, 11.2, 0.6, 0.3),
    (25.75, 10.95, 0.6, 0.3),
    (21.6, 18.6, 0.6, 0.3),
    (22.03, 20.2, 0.6, 0.3),
    (34.75, 10.2, 0.6, 0.3),
    (37.75, 9.45),
    (37.9, 5.6875, 0.6, 0.3),
    (37.95, 5.02, 0.6, 0.3),
    (26.935, 3.865, 0.6, 0.3),
    (15.24, 9.36),
    (29.6, 1.2, 0.6, 0.3),
    (31.75, 2.6, 0.6, 0.3),
    (39.7, 12.95),
    (44.2, 18.25, 0.6, 0.3),
    (44.2, 15.5, 0.6, 0.3),
    (42.05, 14.3, 0.6, 0.3),
    (41.45, 17.25, 0.6, 0.3),
    (6.0, 6.6, 0.6, 0.3),
    (40.65, -7.4, 0.6, 0.3),
    (43.5, -4.55, 0.6, 0.3),
    # --- rev B radio STITCH (begin) ---
    (11.975, 1.9, 0.5, 0.3),
    (13.275, 1.9, 0.5, 0.3),
    (11.975, 3.925, 0.5, 0.3),
    (13.3, 3.925, 0.5, 0.3),
    (15.25, 0.35, 0.5, 0.3),
    (20.2, 0.55, 0.5, 0.3),
    (23.2, 0.2, 0.5, 0.3),
    (8.72, -1.75, 0.5, 0.3),
    # --- rev B radio STITCH (end) ---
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
    # keep-out) is clear on In1.Cu, In2.Cu and B.Cu. It ends 0.3mm west of
    # SW1's west pads, whose GND via keeps its plane connection. Tracks and
    # vias stay legal. The radio strip north of y0 keeps its planes: they are
    # the antenna wire's counterpoise and the RF chain's reference.
    dict(name="h1-corner", layers=["In1.Cu", "In2.Cu", "B.Cu"],
         rect=(0.0, 0.0, 4.9, ANTENNA[1]),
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

# Reference-designator overrides for the refs kept on F.SilkS (J1, per
# add_footprints' KEEP_SILK_REFS). Tuple is (x, y, size_mm, angle_deg),
# board-relative like PLACE.
REF_POS = {
    "J1": (19.0, 27.2, 0.8, 0),     # between J1's pin row and its mounting pads
}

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
    # SW1 is RST (net EN), SW2 is BOOT (net BOOT, GPIO9). Each name sits on
    # its button's outer side, the only free silk beside them. Neither fits
    # turned 90 degrees: BOOT is 3.1mm long and the gaps beside SW2 are 0.5mm
    # (east, before R7) and 0.8mm (between the buttons). The line south
    # of the buttons is the download-mode key sequence: hold BOOT while
    # tapping RST. It ends 0.3mm short of C3, as far east under SW2 as it goes.
    ("RST", 27.6, -8.6, 0.8, 0),
    ("BOOT", 33.35, -8.6, 0.8, 0),
    ("CHG", 26.05, 26.7, 0.8, 90),    # E of D1 (charge LED), in the J1/J3 gap
    # D3 (status LED) carries no label: no silk spot is free within 3 mm of it
    # battery connector J1: BAT + polarity over its pads. J1.1 (x18) feeds
    # Q6's drain, whose source is VBAT and gate GND, so it is +; J1.2 (x20)
    # is GND. check_pcb.py check 12 re-derives this from the board's nets.
    ("BAT", 15.6, 21.55, 0.8, 0),
    # cell voltage under it, in the pocket between C9, J1.1 and J1's outline;
    # a second line does not fit above the outline
    ("3.7V", 15.6, 22.85, 0.8, 0),
    ("+", 18.0, 21.65, 0.9, 0),
    ("-", 20.0, 21.65, 0.9, 0),
    # EPD FPC J4: pin 1 carries the footprint's own silk dot at the north end;
    # "24" marks the south end
    ("24", 37.2, 23.6, 0.8, 90),
    ("GND", 30.65, 1.85, 0.8, 0),     # bench pad TP1, west of it
    # user buttons, each named on its body's north side
    ("-", 7.85, -8.6, 0.9, 0),
    ("+", 13.6, -8.6, 0.9, 0),
    ("MODE", 19.35, -8.6, 0.8, 0),

    # === BACK (B.SilkS, mirrored) ===
    # Project block, a footer along the south edge west of J3: URL, product
    # name, "rev B" (holds the check_pcb "rev " token) and the indoor charge
    # range as one phrase. It is clear of every pad and of J3's shell tabs,
    # 15mm from the nearest bench-pad label, with two vias under its glyphs.
    # Stored justify is verbatim (SetMirrored does not flip it), so "R"/top
    # puts the lines' common edge at x5.3, the right-hand end seen from the
    # back.
    (f"github.com/antoinecellerier\nLow Power ePaper Thermometer\nrev {REV}\n"
     "CHARGE INDOORS 0-45°C", 5.3, 25.8, 0.8, 0, "B.SilkS", "R", "T"),
    # bench pads: each name sits beside its pad
    ("GND", 21.0, 1.25, 0.8, 0, "B.SilkS"),    # TP2
    ("BSY", 23.1, 5.05, 0.8, 0, "B.SilkS"),    # TP3
    ("3V3", 14.3, -0.55, 0.8, 0, "B.SilkS"),    # TP10
    ("RFRST", 2.6, 6.15, 0.8, 0, "B.SilkS"),   # TP11, the radio's RESET
    ("ANT", 25.9, 1.3, 0.8, 0, "B.SilkS"),     # AE1, the antenna wire hole
    ("TX", 9.84, 10.15, 0.8, 0, "B.SilkS"),   # TP8
    ("RX", 8.0, 4.2, 0.8, 0, "B.SilkS"),      # TP9
    ("DC", 12.04, 10.15, 0.8, 0, "B.SilkS"),   # TP4
    ("CS", 14.24, 10.15, 0.8, 0, "B.SilkS"),   # TP5
    ("SCK", 16.6, 10.15, 0.8, 0, "B.SilkS"),   # TP6
    ("SDI", 18.95, 10.15, 0.8, 0, "B.SilkS"),  # TP7
    # Enclosure note inside the antenna keep-out outline (SILK_SHAPES): keep
    # metal, ground and the battery clear of the antenna region.
    ("ANTENNA", 2.0, round((ANTENNA[1] + ANTENNA[3]) / 2, 3), 0.8, 90, "B.SilkS"),
    ("KEEP CLEAR", 3.6, round((ANTENNA[1] + ANTENNA[3]) / 2, 3), 0.8, 90, "B.SilkS"),
]

SILK_SHAPES = [
    # Antenna keep-out reminder outline on the BACK, tracing the antenna rule
    # area with the west edge inset to x0.5 for silk_edge_clearance.
    ("rect", 0.5, ANTENNA[1], ANTENNA[2], ANTENNA[3], "B.SilkS", 0.15),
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
        if LAYERS == 2:
            # The radio and button lines cross under the old north edge on
            # In2.Cu, which the two-layer variant does not have: there those
            # nets stay open.
            TRACKS = [t for t in TRACKS if t[1] in ("F.Cu", "B.Cu")]
        HAND_ROUTED = getattr(_routes, "HAND_ROUTED", False)
    except ImportError:
        pass

# ---------------------------------------------------------------------------
# Two-layer variant copper (PCB_LAYERS=2 only; the 4-layer board never sees
# it). Without In1/In2 the B.Cu pour is the only plane. At ZONE_CLEARANCE it
# fills as one piece, so every GND pad keeps the via it has on the 4-layer
# board and no F.Cu tie joins pour islands. Two things differ: a B.Cu track
# replaces the In1.Cu BRIDGE_GND strip as the sensor island's GND across the
# north bridge, and U1.51 reaches the centre pad on F.Cu.
TRACKS_2L = [
    # sensor island: 1.38mm across the bridge (0.31mm to the top edge, the
    # pour's own edge line, and to the slot's north end), from the main pour
    # west of the slot, under the three F.Cu tracks, over the bridge via onto
    # the B.Cu hop, ending on the hop at BRIDGE_GND's corner so no joint pairs
    # two widths
    ('GND', 'B.Cu', 1.38, [(38.3, 1.0), (40.05, 1.0), (40.95, 1.9)]),
    # U1.51: the bench-pad row and its stubs close the B.Cu pour round the
    # (15.24, 9.36) via, so the corner pad's 0.15mm link runs on to the
    # centre pad on F.Cu and the via goes (STITCH_DROP_2L)
    ('GND', 'F.Cu', 0.15, [(15.24, 9.36), (13.325, 11.275), (13.325, 12.175)]),
]
# GND vias that only reach the inner planes: on two layers each touches one
# layer and DRC flags it dangling. (15.24, 9.36) reaches B.Cu, but only a
# pour patch the bench pads cut off; TRACKS_2L ties U1.51 on F.Cu instead.
STITCH_DROP_2L = [(6.0, 6.6), (10.55, 5.9), (23.4, 26.6), (41.45, 17.25),
                  (42.05, 14.3), (44.2, 15.5), (15.24, 9.36)]
if LAYERS == 2:
    TRACKS = TRACKS + TRACKS_2L
    STITCH = [s for s in STITCH if tuple(s[:2]) not in STITCH_DROP_2L]
