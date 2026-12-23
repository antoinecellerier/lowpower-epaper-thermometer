# thermometer-c6 rev B design review (kicad-happy)

Run 3, on the rev B layout of 2026-11-12, before the radio was added. Runs 1
and 2 are rev A's:
[`../rev-a/review-kicad-happy.md`](../rev-a/review-kicad-happy.md).

# Run 3 — Rev B Layout Review (2026-11-12)

**Commit:** `9c75a3d` (clean tree, verified) · **Tool:** kicad-happy v3.0.1 @
`7d9d4d9`, run from a scratch clone · **Run dir:**
`out/kicad-happy/2026-11-12_2227` (gitignored) · **Prior run diffed
against:** `2026-07-20_0355` (`e567982`).

The local checkout `~/stuff/kicad-happy` sits at v2.1.0 (`f765dc0`), the
version Runs 1 and 2 used. Its upstream was 999 commits ahead on 2026-11-12.
The checkout was fetched and left unmodified. The same suite was also run at
`f765dc0` on the same board, into `2026-11-12_2227/v2.1.0/`, to separate tool
changes from board changes.

What changed since Run 2 (per `design-log.md` scope table): rev B is a full
re-layout. The board is 4 layers: F.Cu signals, In1 and In2 solid GND, B.Cu
second signal layer with a GND pour. The stackup is JLC04161H-7628, 1.6mm. The
outline is 45×32mm. No via sits in a pad except the nine GND vias in U1's
centre pad. U5 sits on a slotted NE island joined by a north bridge. L2, R15,
R16, JP1-JP6, U6, C26, C27, J5, J2 and rev A's TP1-TP11 are deleted. Eight
bare bench pads TP1-TP8 replace the rev A test points. R25 adds a GPIO8
pull-up. D7 and R9 stay DNP and now sit on the top side.

## Analyzers re-run (fresh at 9c75a3d)

Same invocation as Run 2: each analyzer with `--output` into the run dir,
`analyze_pcb.py --full`, `analyze_emc.py` at its default `fcc-class-b`, and
`simulate_subcircuits.py` with `extract_parasitics.py` parasitics and
`--monte-carlo 200`. Gerbers and drill came from the committed board with the
`gerbers4` recipe (`kicad-cli`, 11 layers, `out/4layer/gerbers/`).
`make gerbers4` itself re-renders the board first and left
`thermometer-c6.kicad_pcb` dirty with zone-fill `(xy …)` churn (181 lines), the
instability the `pcb-edit` skill records. The board was restored with
`git checkout` and the gerbers re-exported from the committed file.

| Analyzer | Run 3 (v3.0.1) | Run 2 | v2.1.0 on rev B | Δ vs Run 2 by rule id |
|---|---|---|---|---|
| analyze_schematic.py | 53 findings, 1 error | 63, 1 error | 56, 1 error | SJ-DET 6→0, DI-DET 1→0, PU-001 3→1, VD-004 3→2, EP-AUD 5→3, SI-DET 2→1, VD-DET 1→2, DC-DET 5→6, LC-DET 0→1 |
| analyze_pcb.py --full | 61 findings, 6 error | 182, 28 error | 76, 27 error | KO-001 22→0, VP-001 67→0, CP-002 27→3, CP-003 10→0, PM-002 12→18, TB-001 21→17 |
| analyze_gerbers.py | 0 findings | 1 (GR-004) | 0 | GR-004 1→0; 4 copper layers, 45.1×32.1mm |
| cross_analysis.py | 2 findings, 0 error | 3 | 1 | PS-002 3→0, EG-001 0→1, DA-001 0→1 |
| analyze_emc.py | 24 findings, 1 error | 42, 8 error | 53, 13 error | DP-003 4→0, GP-001 7→1, RP-001 22→15, CK-003 4→3, GP-004 2→1, DC-001 0→1 |
| analyze_thermal.py | 0 findings, skipped | 0, skipped | 0, skipped | unchanged |
| simulate_subcircuits.py (200 MC + parasitics) | 15 subcircuits: 10 pass / 1 warn / 4 info | 13: 11 pass / 1 warn / 1 skip | 16: 13 pass / 3 warn | 2600 MC runs, 0 concerns |
| lifecycle_audit.py | 0 (0 parts checked) | 0 | 0 | unchanged |

Structural parity holds: 85 schematic components, 85 footprints and 68 nets.
The board carries 116 vias (68 GND), 578 track segments and 10 zones. Run 2
had 101 footprints, 76 nets and 158 vias.

Comparability with Run 2: gerber, thermal and lifecycle results are
identical under v2.1.0 and v3.0.1 on rev B, so their deltas are board deltas.
EMC is not comparable: v2.1.0 reads In1 and In2 as signal layers (three
SU-001 errors, eight GP-001 errors), and v3.0.1 treats an inner layer with
GND fill over a quarter of the board as a reference plane. The EMC score
moved with the tool too: rev B scores 0 under v2.1.0 and 65.5 under v3.0.1
(Run 2 scored 4.0). PCB is not comparable for
KO-001 (v2.1.0 21, v3.0.1 0, which now honours rule-area allow flags) and for
PM-002 tiering. Cross-analysis (PS-002 dropped, EG-001 and DA-001 added) and
SPICE (SP-WARN 3→1) also moved with the tool. Schematic moved slightly
(PU-001, RC-DET, LC-DET, VD-004). VP-001 67→0, DP-003 4→0 and GR-004 1→0 are
board changes.

## Independent gate cross-checks (project's own tooling)

- Raw kicad-cli DRC on the committed board, all severities with schematic
  parity: 0 violations, 0 unconnected, 0 parity errors.
- `verify/check_pcb.py`: OK.
- `verify/gnd_islands.py`: GND connected = True, with 62 single-via SPOF
  ties and 10 narrow-neck SPOFs.

## Findings & dispositions (Run 3)

Coordinates are board-relative mm (origin top-left, seen from the top).
Figures come from pcbnew on the committed board unless marked as an estimate.

### Errors

| Finding | Location | Disposition |
|---|---|---|
| SS-001 MPN coverage 0/34 | BOM | Overridden (Run 1): LCSC codes are the JLC sourcing identity |
| FD-001 no fiducials on F.Cu | board | Accepted: JLC builds the panel with rails and fiducials (`REV-B.md` layout constraints, `archive/rev-a/ordering.md` §8). Untriaged in Run 2 |
| PM-002 SW1/SW2 0.1mm, U4 0.2mm, R10/R11 0.31mm from edge | north and south edges | Accepted by design, pads pass. These are courtyard or body figures. Nearest pads: SW1/SW2 0.60mm, U4 0.60mm, R10/R11 0.41mm to the north edge. DRC copper-edge minimum is 0.3mm and JLC's routed-edge minimum is 0.2mm. SW1/SW2 are side-actuated (Run 1) |
| EMC RP-001 EPD_SCK layer change without GND via within 1mm | via (15.35,6.90) | Real, negligible: nearest GND via 2.46mm. The far via (41.00,16.55) has one at 0.83mm. Judged at the 4MHz EPD SPI of the time; with the T81 it runs at 13.3MHz since 2026-12-22, re-judged with the same result ([design-log.md](design-log.md#panel-spi-at-133-mhz-2026-12-22)). See the antipad slot below |

### Warnings

| Finding | Location | Disposition |
|---|---|---|
| EMC RP-001 ×11 (SDA, SCL, EPD_MOSI, EPD_CS, EPD_RST, EPD_PWR_EN, LED_STATUS, UART_TX, Net-(Q2-G), PREVGH, PREVGL) | F.Cu↔B.Cu vias | Real, negligible: the return moves In1→In2, both GND. I2C vias sit 2.57-3.33mm from a GND via. I2C runs at 400kHz (`BMP58xSensor.cpp:258`) |
| EMC GP-001 SDA 90.7% reference coverage over 55.7mm | U5 island and via antipads | Accepted: about 2mm of SDA and 1.75mm of SCL run on the island, which has no pour on any layer (`design-log.md` Sensor row). The remainder are via antipads (below) |
| EMC DC-001 U3 nearest decoupling 5.1mm (C5) | U3 (28.10,20.80) | Noise at pad level: C5.1 sits 3.44mm from U3.5, so no change |
| EMC CK-003 EPD_SCK within 1.5mm of J4 | J4 | Noise: J4 is the net's destination |
| EMC CK-003 XTAL_32K_P/N 8.4/9.2mm from J1 | J1 | Noise: 32.768kHz |
| EMC GP-004 B.Cu GND fill 52% | B.Cu | Noise: B.Cu is the second signal layer. In1 fill is 1183mm² and In2 1180mm² of 1440mm² (82%) |
| PCB TV-001 ×9 "U1 1/5 thermal vias" | U1 pad 49 | Noise: the centre pad carries nine GND vias in a 3×3 grid at 1.975mm pitch |
| PCB TE-001 test points cover 6/66 nets | TP1-TP8 | Accepted: eight bench pads by design (`design-log.md` bench copper row, `REV-B.md` bench pads) |
| PCB PM-002 ×8 (C13, C18, D5, J4, Q4, R3, TP1, U5) | edges and slot | Pass: nearest pads sit 0.65-1.08mm from Edge.Cuts. C13 and U5 measure to the island slot |
| PCB DFM-001/002 annular ring 0.1mm | 0.5/0.3 stitch vias | Noise: JLC's multilayer via minimum is 0.15mm hole on 0.25mm diameter. The 0.15mm ring rule is for PTH holes |
| schematic RS-001 EPD_VCC, VBAT_ADC no source | rails | Noise: EPD_VCC is the Q2 switched rail; VBAT_ADC is a divider tap |
| schematic PU-001 U4 STAT | U4 | False positive (Run 1): STAT drives the D1 LED load |
| SPICE SP-WARN C29 | VBAT_ADC | Misclassification (Run 1): ADC sampling cap |

### Info worth a line

- ES-002 single GND via near U3: real, minor. U3.2 reaches its via at
  (26.20,20.80) through 2.72mm of 0.3mm F.Cu. The nearest GND via is 2.21mm
  from the pad.
- DA-001 VBUS 1 cap for 2 ICs: real. See action 1.
- EG-001 J3 4 unprotected pins: noise. The four nets are CC1 and CC2
  (5.1kΩ Rd only) and SBU1 and SBU2 (unconnected).
- LC-DET C16/L1 "LC filter at 23kHz": misclassification. C16 is the
  charge-pump flying cap on EPD_SW.
- PM-002 U1 0.05mm from edge: by design. The antenna end sits at the west
  edge (`design-log.md` Antenna row).
- IO-002 J4 2 GND pins: noise. The panel fixes the FPC pinout.
- VD-004 C5 50V, R5 0402: cosmetic (Run 2).

### Focus areas, measured

| Area | Measured | Verdict |
|---|---|---|
| USB pair | D+ 25.0mm (7.50 + 17.52), D− 25.2mm (9.53 + 15.71), Δ0.2mm, F.Cu only, 0 vias | OK at full speed. D− crosses 1.6mm of SCL/SDA via antipads at (17.15-17.97,14.55). D+ crosses 0.8mm of the VSYS via antipad at (21.6,13.5) |
| Booster | EPD_SW 7.6mm, F.Cu, 0 vias, 0mm off In1. R14.2 reaches a GND via at (37.90,5.69) through 1.6mm. C17.2 has a GND via at 1.10mm | The return plane sits 0.2104mm below (board stackup). On rev A it was the B.Cu pour about 1.5mm below, an estimate |
| 32k crystal | XTAL_32K_P/N 5.80mm each, F.Cu, 0 vias, 0mm off In1. C10.2 GND via at 0.90mm, C11.2 at 1.73mm | Meets the guideline rows in `REV-B.md` |
| Antenna keep-out | rule area x 0-4.85, y 7.45-20.85: 0 tracks, 0 vias, 0.000mm² GND fill on In1, In2 and B.Cu. Margin x 4.85-6.55 carries 22.78mm² fill on In1 and In2 | Clean. The margin pour is allowed by its rule |
| Decoupling | U1: C8 1.67mm, C7 1.98mm (centre to centre). U5: C12 1.14mm, C13 1.16mm. U2: C4 1.53mm, C3 2.25mm. U4 VBAT: C6 3.33mm | Placement OK. C3/C4 GND return is action 3 |
| I2C run | SDA 55.7mm (B.Cu 46.1mm), SCL 53.9mm (B.Cu 45.7mm). They run side by side on B.Cu at 0.20-0.22mm edge gap. 4.7k pull-ups at R10/R11 (35.2-36.2,1.24) | Trace capacitance is an estimate of 5-6pF per line, so rise time stays well inside 300ns. The parallel run is the first suspect if bus errors appear |
| Sensor island | +3V3, SCL and SDA cross the north bridge on F.Cu at y 0.6/1.0/1.4. Island GND is fed by one 0.25mm B.Cu track (40.65,1.60)→(43.50,4.45) | By design (`design-log.md` Sensor row). gnd_islands lists that track as the island's sole tie |
| Bench pads | 1.5mm bare pads. TP1 (F.Cu, GND) sits 0.22mm from a +3V3 track. TP2-TP8 (B.Cu) sit 0.39-0.50mm from other-net copper | No finding from any analyzer. DRC clean |
| DFM vs JLC 4-layer | min track 0.15mm: one GND link (16.30,8.20)→(15.24,9.36), 1.6mm. Drills 0.3mm (116 vias). Vias 0.5/0.3 and 0.6/0.3. J3 shell slots 0.6mm, ring 0.2mm | All inside JLC's multilayer page (read 2026-11-12): track 0.09mm, via 0.15/0.25mm, plated slot 0.35mm, routed edge 0.2mm |

### Plane antipads

The In1, In2 and B.Cu GND zones carry a 0.5mm local clearance.
`generator/pcb.py` `add_zones` does not set one, so this is pcbnew's zone
default. Each 0.6mm signal via therefore cuts a 1.6mm hole in both planes. The
six EPD lane vias at U1, on a 0.8mm pitch from (12.15,6.90) to (16.15,6.95),
merge into one slot of about 5.3×1.4mm on In1 and In2. EPD_SCK runs 1.31mm of
B.Cu inside it. Antipad crossings total at most 3.9mm per net (VBUS). No net has
a contiguous gap longer than 1.6mm outside the sensor island.

## Deltas vs Run 2

**Fixed / gone by board change**
- VP-001 67→0: no signal via in a pad.
- DP-003 4→0: the USB pair has no vias.
- GR-004 1→0: D7 and R9 moved to the top side, so there is no bottom paste.
- SJ-DET 6→0 and DI-DET 1→0: the jumpers and J5 are deleted.
- CP-003 10→0: rev A's test points are gone.
- PS-002 3→0 is partly the tool, since v2.1.0 still reports one on rev B.
- KO-001 22→0 is the tool.

**New**: FD-001 triaged (accepted), DC-001 U3 (noise at pad level), DA-001 VBUS
(real, action 1), EG-001 J3 (noise), LC-DET C16 (misclassification), PM-002
R10/R11/U4 (pass).

**Unchanged**: SS-001, PU-001 STAT, SP-WARN C29, TV-001 U1, DFM-001/002,
thermal skipped. The thermal analyzer skipped in Runs 1, 2 and 3 for lack of
power data. Run 1's "0 findings" line describes that skip. The Run 1
datasheet Deep Review layer was not re-executed.

## Run 3 action list (real items, most important first)

1. U4 VDD has no local bypass. C5 is the only VBUS capacitor, and its pad
   sits 29.4mm in a straight line from U4.4 (3.81,29.15). On rev A the two
   parts were 13.6mm apart, centre to centre (`rev-a` `pcb_layout.py`). The
   MCP73831 typical application puts CIN on VDD. Add a C98192 4.7µF at U4.4
   (same BOM line). The hot-plug ring stays the measurement `design-log.md` D7 row
   names.
2. Plane antipads. Set a zone clearance near the board's 0.15mm minimum
   clearance in `add_zones`. This closes the 5.3×1.4mm slot at U1 and the USB
   antipad crossings. It is optional at 4MHz SPI, 400kHz I2C and full-speed USB
   (done in `30a651b`).
3. LDO output caps hang on one track. C3.2 and C4.2 return through 3.2mm
   and 4.9mm of 0.3mm F.Cu via SW2.2 to the GND via at (19.60,3.58).
   gnd_islands lists (19.60,4.78)→(19.60,3.58) as the sole tie for 3 pads.
   U2.2 reaches its via at (21.30,11.20) through 2.9mm. Add a GND via beside
   C3.2/C4.2.
4. U3 ESD ground. Add a second GND via at U3.2, which answers ES-002.

## Run 3 verdict

No board-killing defect was found. DRC, `check_pcb` and GND connectivity pass on
the committed board. Seven of Run 2's eight EMC errors are gone. The remaining
one, RP-001 EPD_SCK, is negligible at 4MHz. The one item worth a layout change
before order is the missing VDD bypass at U4. The other three are low-cost
improvements.
