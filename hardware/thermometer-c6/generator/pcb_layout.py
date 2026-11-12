"""Authored PCB layout: board outline, placement, tracks, vias, zones, silk.

Coordinates are board-relative millimetres (origin = board top-left corner);
pcb.py adds BOARD["origin"] to everything. Rotations are KiCad footprint
orientations in degrees (CCW positive; with y down, +90 maps (x,y)->(y,-x)).

PLACE:  {ref: (x, y, rot)}                     all footprints top side
TRACKS: [(net, layer, width_mm, [nodes...])]   node = "REF.PAD" | (x, y);
        unaligned consecutive nodes get one auto 45-degree dogleg
        (diagonal leg first). net is the circuit.py name ("~" names allowed —
        pcb.py resolves them to the exported KiCad net); every REF.PAD node
        must belong to that net (build error otherwise).
VIAS:   [(net, x, y)]                          through via, DEFAULT_VIA sizes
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

Rev B floorplan (45x32, 4 layers, every part on the top side):
  NW        H1 mount, then the EN/BOOT buttons along the north edge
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

from circuit import REV  # board revision letter; single source of truth

# corner_r rounds all four corners with arcs centred on each corner's
# (corner_r, corner_r) inset point. H1 (NW) and H2 (SE) sit exactly on two of
# those inset points, so each holed corner's arc is CONCENTRIC with its hole
# and each 2.2mm hole keeps a uniform 1.10mm of material out to the edge. The
# NE/SW corners carry the same arc with no hole so the outline reads as one
# shape. Radius == the mount inset is what makes the arc tangent to both
# edges. size is the CENTRELINE rectangle (plots show it plus the 0.1mm
# Edge.Cuts stroke).
#
# 45mm, not 44: J3's courtyard (mouth on the south edge) and J4's (centred on
# y16) overlap in y, so J3 must end west of J4; J1's courtyard must stay 10mm
# from the antenna strip; and the two connectors keep 3mm between their
# courtyards. At 44mm those three leave J1 0.6mm short of the antenna
# distance; at 45mm J1 clears it by 0.01mm and J3 clears J4 by 0.36mm.
BOARD = dict(origin=(100.0, 100.0), size=(45.0, 32.0), corner_r=2.2)

# Sensor island: a closed L-shaped slot, 1.0mm wide (JLC non-plated slot
# minimum), drawn as the path a 1.0mm bit leaves. Its centreline runs down a
# vertical leg at x=leg_x, turns east through a bend of radius bend_r and runs
# along a horizontal leg at y=leg_y. Both ends are full-radius and stop
# `bridge` mm short of the board edge, leaving a north bridge (the island's
# only copper path: SDA, SCL, +3V3, GND as thin tracks) and an east bridge
# (no copper on any layer). The bend leaves a 0.5mm radius on the island
# side and 1.5mm on the board side. pcb.py draws it as a closed Edge.Cuts
# contour; ISLAND is the slot's bounding region out to the north and east
# edges, island and both bridges, where no layer may pour.
SLOT = dict(leg_x=39.1, leg_y=6.5, width=1.0, bend_r=1.0, bridge=2.0)
SLOT_N_END = SLOT["bridge"] + SLOT["width"] / 2           # centre y, north end
SLOT_E_END = BOARD["size"][0] - SLOT["bridge"] - SLOT["width"] / 2  # centre x
ISLAND = (SLOT["leg_x"] - SLOT["width"] / 2, 0.0,
          BOARD["size"][0], SLOT["leg_y"] + SLOT["width"] / 2)
EAST_BRIDGE = (SLOT_E_END, SLOT["leg_y"] - SLOT["width"] / 2,
               BOARD["size"][0], SLOT["leg_y"] + SLOT["width"] / 2)

DEFAULT_VIA = dict(diameter=0.6, drill=0.3)
STITCH_VIA = dict(diameter=0.5, drill=0.3)

PLACE = {
    # mounts: NW and SE corner insets, concentric with the corner arcs
    "H1": (2.2, 2.2, 0),
    "H2": (42.8, 29.8, 0),

    # U1: antenna end 0.3mm inside the west edge, antenna strip starting 3mm
    # south of H1's screw head
    "U1": (11.35, 14.15, 90),

    # buttons on the north edge above U1; BOOT and GPIO8 pull-ups between SW2
    # and the EPD gate
    "SW1": (8.7, 2.9, 0),
    "SW2": (16.6, 2.9, 0),
    "R7": (21.1, 2.65, 90),
    "R25": (21.55, 4.25, 180),

    # U1 decoupling (pin 3) and EN RC (pin 8) under the south row
    "C8": (7.75, 21.7, 180),
    "C7": (9.6, 22.75, 270),
    "R6": (11.8, 22.3, 0),
    "C9": (13.4, 22.6, 270),

    # 32k crystal beside pins 12/13 on F.Cu, a load cap at each crystal pad
    "Y1": (18.4, 18.55, 270),
    "C11": (20.6, 16.9, 0),
    "C10": (20.6, 20.2, 0),
    "R9": (20.6, 18.55, 90),

    # status LED on U1's east flank
    "D3": (20.35, 15.5, 0),
    "R8": (22.6, 9.2, 270),

    # VBAT divider south of the booster, clear of the EPD lane and >= 6mm
    # (centre to centre) from L1
    "Q4": (24.0, 17.65, 0),
    "Q5": (23.5, 13.95, 180),
    "R18": (26.6, 17.4, 90),
    "R19": (26.75, 15.6, 0),
    "R20": (27.75, 17.2, 90),
    "R21": (29.65, 16.0, 0),
    "C29": (28.9, 17.7, 270),

    # charger, load share and battery FET in the SW strip, as far from U5 as the
    # outline allows
    "D2": (2.35, 27.0, 90),
    "C5": (3.15, 22.3, 0),
    "U4": (7.8, 27.85, 0),
    "C6": (9.05, 30.75, 0),
    "R3": (9.45, 25.05, 0),
    "R5": (11.55, 24.1, 270),
    "Q1": (6.3, 24.25, 180),
    "Q6": (12.2, 27.25, 0),
    "R22": (15.8, 22.55, 180),

    # LDO on U1's north-east flank (>= 20mm from U5), VSYS caps at its south
    # input pins
    "U2": (19.6, 10.15, 90),
    "C1": (23.0, 11.05, 0),
    "C2": (19.65, 13.4, 180),
    "C3": (21.05, 7.1, 0),
    "C4": (18.85, 6.9, 90),

    # battery JST and USB-C on the south edge, mouths south, 3mm apart; CHG LED
    # and only low parts in the gap
    "J1": (19.0, 27.0, 0),
    "J3": (31.92, 28.84, 0),
    "U3": (28.7, 21.3, 90),
    "D7": (23.9, 21.3, 0),
    "R1": (38.5, 29.0, 0),
    "R2": (32.95, 22.45, 90),
    "D1": (24.6, 27.25, 90),
    "R4": (25.85, 24.2, 270),
    "R23": (26.05, 19.4, 0),

    # EPD gate
    "Q2": (24.45, 4.55, 270),
    "R24": (23.2, 6.6, 270),
    "R12": (21.6, 5.7, 0),
    "C28": (26.65, 2.55, 270),
    "C15": (25.3, 7.35, 180),
    "C14": (24.95, 9.05, 180),
    "R17": (26.15, 6.15, 0),

    # booster: hot loop L1/Q3/D4/C17, charge pump north of it
    "L1": (29.0, 9.95, 0),
    "Q3": (33.85, 7.9, 180),
    "R13": (36.1, 9.65, 180),
    "R14": (36.45, 7.15, 90),
    "D4": (32.65, 12.0, 90),
    "C17": (32.45, 16.35, 90),
    "C16": (30.25, 6.5, 180),
    "D5": (31.6, 1.65, 180),
    "D6": (31.8, 4.15, 0),
    "C18": (36.05, 3.7, 0),

    # J4 centred on y16 at the east edge, panel capacitors west and south of it
    "J4": (40.075, 16.0, 90),
    "C19": (35.7, 11.3, 180),
    "C20": (35.7, 13.75, 180),
    "C21": (35.65, 17.15, 180),
    "C22": (35.7, 19.3, 180),
    "C23": (41.6, 25.75, 0),
    "C24": (38.65, 26.5, 270),
    "C25": (35.7, 22.05, 180),

    # sensor island (U5 escapes toward the north bridge) and its I2C pull-ups
    # west of the bridge
    "U5": (41.6, 3.0, 270),
    "C12": (43.5, 3.2, 90),
    "C13": (41.6, 5.1, 0),
    "R10": (37.0, 1.95, 180),
    "R11": (36.85, 0.8, 0),
}

# EPD lane (routing plan, not a rule area). The six EPD lines leave U1 pins
# 29..24 in the order J4 pins 9..14 receive them. They drop through vias in
# U1's north fan-out ring (y~6.7, x 12..16.3), run on In2.Cu east along y~6.7
# to x~27, then diagonally to a via field at x~37.2, y 14.25..16.75, inside
# the part-free band west of J4's pads. Keep that band free of other vias.

# U1's module body spans local x -11.05..5.65, y -6.65..6.65 (F.Fab) at rot 90.
# The antenna section is the module's west end, up to local x -6.5.
_U1X, _U1Y = PLACE.get("U1", (0, 0))[:2]
ANTENNA = (0.0, round(_U1Y - 6.70, 3), round(_U1X - 6.50, 3), round(_U1Y + 6.70, 3))

# ---------------------------------------------------------------------------

# No authored copper yet: rev B is placed, not routed.
TRACKS = []
VIAS = []
STITCH = []

# Ground on the three lower layers: In1.Cu is the solid reference plane under
# the F.Cu signal layer; In2.Cu and B.Cu are GND pours that later share their
# area with routing. Plain rectangles: pcbnew's filler intersects every zone
# with the real Edge.Cuts profile (corner arcs and the island slot included)
# minus copper_edge_clearance, and the keep-outs below cut the antenna strip
# and the sensor island out of every layer.
_FULL = [(0, 0), (BOARD["size"][0], 0), BOARD["size"], (0, BOARD["size"][1])]
COPPER_ZONES = [
    ("GND", "In1.Cu", _FULL),
    ("GND", "In2.Cu", _FULL),
    ("GND", "B.Cu", _FULL),
]

ALL_CU = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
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
    # No copper POUR on the sensor island on any layer (Bosch thermal-fidelity
    # guidance; the slot does the rest). Tracks and vias stay legal: the LGA's
    # escape traces are unavoidable and one GND via is a comparable thermal
    # path. Keep vias off the die pads (via-in-pad wicks solder on an LGA).
    dict(name="U5-sensor", layers=ALL_CU, rect=ISLAND,
         tracks=False, vias=False, fills=True, pads=False),
    # The east bridge carries no copper on any layer; the sensor's nets cross
    # the north bridge only.
    dict(name="east-bridge", layers=ALL_CU, rect=EAST_BRIDGE,
         tracks=True, vias=True, fills=True, pads=True),
]

# Reference-designator overrides for the refs kept on F.SilkS (J1/U5 per
# add_footprints' KEEP_SILK_REFS). Tuple is (x, y, size_mm, angle_deg),
# board-relative like PLACE.
REF_POS = {
    "J1": (22.2, 23.0, 0.8, 0),     # NE of J1's pads, under D7's courtyard
    "U5": (43.6, 5.1, 0.8, 0),      # on the island, SE of U5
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
    ("RST", 8.7, 6.35, 0.8, 0),         # S of SW1
    ("BOOT", 16.6, 6.35, 0.8, 0),       # S of SW2
    ("CHG", 26.05, 27.25, 0.8, 90),    # E of D1 (charge LED), in the J1/J3 gap
    ("STATUS", 17.68, 14.4, 0.8, 90),   # W of D3 (status LED)
    # battery connector J1: BAT + polarity over its pads (J1.1 + at x18)
    ("BAT", 15.6, 21.55, 0.8, 0),
    ("+", 18.0, 21.65, 0.9, 0),
    ("-", 20.0, 21.65, 0.9, 0),
    # EPD FPC J4: pin 1 carries the footprint's own silk dot at the north end;
    # "24" marks the south end
    ("24", 37.2, 23.6, 0.8, 90),

    # === BACK (B.SilkS, mirrored) ===
    # Project block, top-left anchored on the bare back under U1: URL, product
    # name, "rev B" (holds the check_pcb "rev " token) and the indoor charge
    # range as one phrase. Stored justify is verbatim (SetMirrored does not
    # flip it), so "R"/top reads left-aligned from x7.5 on the back.
    (f"github.com/antoinecellerier\nLow Power ePaper Thermometer\nrev {REV}\n"
     "CHARGE INDOORS 0-45°C", 7.5, 9.0, 0.8, 0, "B.SilkS", "R", "T"),
    ("3.7V LiPo", 19.0, 22.0, 0.8, 0, "B.SilkS"),   # behind J1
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
import os as _os
HAND_ROUTED = False
if not _os.environ.get("PCB_NO_ROUTES"):
    try:
        import pcb_routes as _routes
        TRACKS = TRACKS + _routes.TRACKS
        VIAS = VIAS + _routes.VIAS
        HAND_ROUTED = getattr(_routes, "HAND_ROUTED", False)
    except ImportError:
        pass
