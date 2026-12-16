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
            column east of it and ends at AE1 in the button gap
  west      U1 MINI-1, antenna end at the west edge, antenna strip under a
            four-layer copper keep-out that starts 3mm south of H1's head
  SW        charger, battery sense and EN below U1
  south     J1 battery JST and J3 USB-C (mouths south); H2 in the SE corner;
            LDO, battery FET and USB parts north of them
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
# return path for the three F.Cu tracks of the bridge (+3V3, SCL, SDA at
# y0.6/1.0/1.4).
SLOT = dict(leg_x=BOARD["size"][0] - 5.9, leg_y=6.5, width=1.0, bend_r=1.0,
            bridge=2.0)
SLOT_N_END = SLOT["bridge"] + SLOT["width"] / 2           # centre y, north end
SLOT_E_END = BOARD["size"][0] - SLOT["bridge"] - SLOT["width"] / 2  # centre x
ISLAND = (SLOT["leg_x"] - SLOT["width"] / 2, 0.0,
          BOARD["size"][0], SLOT["leg_y"] + SLOT["width"] / 2)
# In1.Cu GND strip across the north bridge, the return path under the three
# F.Cu tracks; its east and south sides stop 0.3mm past the bridge via.
BRIDGE_GND = (ISLAND[0], ISLAND[1], round(ISLAND[0] + 2.35, 3), 1.9)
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
    "SW1": (34.29, 2.9, 180),
    "SW2": (41.89, 2.9, 180),
    # J4 centred on y16 at the east edge
    "J4": (48.58, 16.0, 90),
    # sensor island
    "U5": (50.1, 3.0, 270),
    "C12": (52.0, 2.95, 270),
    "C13": (50.1, 4.9, 0),
    # battery JST and USB-C on the south edge, mouths south, 3mm apart
    "J1": (19.0, 27.0, 0),
    "J3": (31.92, 28.84, 0),

    # ---- radio ----
    "U7": (24.55, 12.1, 270),
    "C33": (23.7, 15.7, 0),
    "L3": (28.7, 12.4, 0),
    "L4": (29.2, 10.85, 90),
    "C36": (28.15, 10.0, 90),
    "C39": (30.85, 13.7, 270),
    "C40": (30.25, 11.75, 90),
    "L5": (30.65, 9.7, 90),
    "C41": (31.7, 9.9, 270),
    "L6": (30.65, 7.75, 90),
    "C42": (29.3, 5.05, 90),
    "AE1": (29.0, 1.85, 0),
    "Y2": (20.65, 7.8, 270),
    "C37": (23.6, 8.05, 90),
    "C38": (22.65, 8.05, 90),
    "C35": (25.0, 8.5, 180),
    "C34": (26.4, 8.05, 90),
    "C31": (27.95, 8.5, 180),
    "C32": (28.35, 7.3, 0),
    "R30": (18.25, 11.95, 180),
    "R31": (18.45, 10.65, 180),
    "R25": (28.4, 14.7, 180),

    # ---- buttons and ladder ----
    "R27": (10.3, 6.2, 0),
    "R28": (12.25, 6.5, 0),
    "R29": (18.3, 6.58, 0),
    "R26": (6.9, 6.7, 0),
    "R6": (15.55, 22.0, 90),
    "R7": (36.25, 6.75, 90),

    # ---- U1 south: decoupling, EN, battery sense, charger (master cell) ----
    "C8": (9.2, 22.0, 270),
    "C7": (8.0, 22.55, 270),
    "C29": (10.9, 21.6, 0),
    "R21": (10.7, 22.75, 0),
    "C9": (14.0, 21.55, 0),
    "Q5": (11.35, 27.0, 270),
    "R19": (12.3, 24.55, 0),
    "Q4": (9.05, 28.9, 90),
    "R18": (12.9, 28.75, 180),
    "R20": (9.3, 24.3, 90),
    "U4": (5.1, 29.75, 180),
    "C6": (6.7, 27.0, 0),
    "C30": (2.3, 27.25, 180),
    "R3": (2.0, 30.4, 180),
    "Q1": (5.05, 24.05, 90),
    "R5": (2.65, 23.7, 90),
    "R22": (13.95, 26.75, 90),
    "R23": (14.0, 23.65, 270),

    # ---- 32k crystal ----
    "Y1": (18.45, 18.45, 270),
    "C11": (20.55, 17.4, 0),
    "C10": (18.8, 20.95, 0),
    "R9": (20.55, 18.7, 0),

    # ---- USB, battery FET, charge LED ----
    "Q6": (22.95, 21.5, 0),
    "U3": (31.6, 21.5, 90),
    "D7": (35.45, 18.6, 270),
    "R1": (25.25, 29.45, 270),
    "R2": (35.35, 23.05, 0),
    "D1": (25.1, 27.55, 0),
    "R4": (25.25, 26.3, 0),
    "D2": (30.6, 17.65, 0),
    "C5": (28.9, 21.55, 270),

    # ---- LDO, status LED ----
    "U2": (23.55, 18.05, 180),
    "C1": (26.35, 18.1, 270),
    "C2": (26.2, 21.3, 270),
    "C3": (21.0, 15.7, 180),
    "C4": (20.55, 20.2, 270),
    "D3": (18.2, 14.4, 90),
    "R8": (19.9, 13.75, 180),

    # ---- EPD gate ----
    "Q2": (33.3, 11.75, 90),
    "R24": (32.95, 8.7, 90),
    "R12": (33.9, 8.35, 270),
    "C28": (34.8, 10.35, 180),
    "C15": (32.0, 8.05, 90),
    "C14": (35.75, 12.3, 270),

    # ---- booster and panel capacitors ----
    "L1": (38.9, 11.35, 0),
    "Q3": (41.95, 8.75, 180),
    "R13": (44.35, 9.35, 0),
    "R14": (39.15, 7.4, 90),
    "D4": (41.25, 16.0, 90),
    "C17": (39.1, 18.3, 270),
    "C16": (38.35, 14.6, 180),
    "D5": (40.35, 22.45, 90),
    "D6": (42.85, 23.15, 270),
    "C18": (41.9, 26.5, 180),
    "R17": (43.75, 15.2, 0),
    "C19": (44.05, 11.15, 180),
    "C20": (44.3, 13.55, 180),
    "C21": (44.15, 16.7, 180),
    "C22": (44.35, 18.7, 180),
    "C23": (45.0, 22.0, 270),
    "C24": (47.3, 25.6, 180),
    "C25": (45.35, 28.3, 270),

    # ---- I2C pull-ups ----
    "R10": (45.6, 6.55, 180),
    "R11": (44.15, 6.65, 90),

    # ---- bench pads (bottom side) ----
    "TP1": (38.45, 25.95, 270),
    "TP2": (9.15, 16.9, 0, "B"),
    "TP3": (9.5, 8.25, 0, "B"),
    "TP4": (14.9, 17.0, 0, "B"),
    "TP5": (16.65, 8.1, 0, "B"),
    "TP6": (16.7, 12.3, 0, "B"),
    "TP7": (14.25, 9.7, 0, "B"),
    "TP8": (13.9, 13.1, 0, "B"),
    "TP9": (11.8, 9.95, 0, "B"),
    "TP10": (12.0, 17.65, 0, "B"),
    "TP11": (22.95, 9.55, 0, "B"),
}

# The h1-corner plane keep-out ends at SW3's courtyard.
H1_CORNER_X = 4.7
# button labels (SILK): one line south of the button row
BTN_LABEL_Y = 6.35

# EPD lane reservation (planned, unrouted): the six panel lines U1 -> J4
# (BUSY, RST, DC, CS, SCK on U1's north row, MOSI at the north end of its east
# column) run on B.Cu. Each drops through a via just north of U1's courtyard
# (y ~6.5-7.1, between the ladder resistors), runs east under the button row
# in a 6-track band at 0.4mm pitch (y ~3.7-5.7, south of AE1's anchor hole),
# turns south at x ~46-47 past the slot's SW corner, and rises through a
# staggered via field under J4's body east of its pads (x ~48-50, y ~13.5-17.5)
# to short F.Cu stubs onto J4.9-14. SCK and MOSI also tee south to U7's SPI
# side on F.Cu. No net of the lane needs In2.Cu. Keep vias and B.Cu copper
# of other nets out of that band.

# U1's module body spans local x -11.05..5.65, y -6.65..6.65 (F.Fab) at rot 90.
# The antenna section is the module's west end, up to local x -6.5.
_U1X, _U1Y = PLACE.get("U1", (0, 0))[:2]
ANTENNA = (0.0, round(_U1Y - 6.70, 3), round(_U1X - 6.50, 3), round(_U1Y + 6.70, 3))

# ---------------------------------------------------------------------------

# Authored GND copper: pad stubs (TRACKS) and their GND vias (STITCH, at
# STITCH_VIA size or a per-via override). F.Cu carries no pour, so every F.Cu
# GND pad reaches the In1/In2/B.Cu planes through a STITCH via. None is seeded
# yet: placement comes first (.claude/skills/pcb-edit/placement.md, step 5).
TRACKS = []
VIAS = []
STITCH = []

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
    # Buttons, west to east: MINUS, PLUS, MODE | RST (net EN), BOOT (GPIO9).
    # Each name sits on the line just south of its button (BTN_LABEL_Y); the
    # placement keeps that line free of courtyards (a box per label).
    ("-", PLACE["SW3"][0], BTN_LABEL_Y, 0.9, 0),
    ("+", PLACE["SW4"][0], BTN_LABEL_Y, 0.9, 0),
    ("MODE", PLACE["SW5"][0], BTN_LABEL_Y, 0.8, 0),
    ("RST", PLACE["SW1"][0], BTN_LABEL_Y, 0.8, 0),
    ("BOOT", PLACE["SW2"][0], BTN_LABEL_Y, 0.8, 0),
    ("CHG", 25.1, 30.85, 0.8, 0),  # S of D1 (charge LED), in the J1/J3 gap
    # D3 (status LED) carries no label
    # battery connector J1: BAT + polarity over its pads. J1.1 (x18) feeds
    # Q6's drain, whose source is VBAT and gate GND, so it is +; J1.2 (x20)
    # is GND. check_pcb.py check 12 re-derives this from the board's nets.
    # cell type and voltage, under J1's reference between its pin row and
    # its mounting pads
    ("BAT 3.7V", 19.0, 28.4, 0.8, 0),
    ("+", 18.0, 21.65, 0.9, 0),
    ("-", 20.0, 21.65, 0.9, 0),
    # EPD FPC J4: pin 1 carries the footprint's own silk dot at the north end;
    # "24" marks the south end
    ("24", round(PLACE["J4"][0] - 3.6, 3), 24.5, 0.8, 90),
    ("GND", round(PLACE["TP1"][0] + 0.3, 3), round(PLACE["TP1"][1] + 1.95, 3), 0.8, 0),  # TP1, south of it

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
    # bench pads: each name sits just south of its pad
    *[(name, round(PLACE[tp][0] + dx, 3), round(PLACE[tp][1] + 1.65, 3), 0.8, 0, "B.SilkS")
      for tp, name, dx in (("TP2", "GND", 0), ("TP3", "BSY", 0), ("TP4", "DC", 0),
                           ("TP5", "CS", 0), ("TP6", "SCK", 0), ("TP7", "SDI", 0),
                           ("TP8", "TX", 0), ("TP9", "RX", 0), ("TP10", "3V3", 0),
                           ("TP11", "RFRST", 0.6))],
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
        HAND_ROUTED = getattr(_routes, "HAND_ROUTED", False)
    except ImportError:
        pass

# ---------------------------------------------------------------------------
# Two-layer variant copper (PCB_LAYERS=2 only; the 4-layer board never sees
# it): tracks the variant adds, and GND vias it drops because they reach only
# the inner planes. Empty until the board is routed.
TRACKS_2L = []
STITCH_DROP_2L = []
if LAYERS == 2:
    TRACKS = TRACKS + TRACKS_2L
    STITCH = [s for s in STITCH if tuple(s[:2]) not in STITCH_DROP_2L]
