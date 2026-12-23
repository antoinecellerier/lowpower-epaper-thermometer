# thermometer-c6 — custom ultra-low-power e-paper thermometer board

Custom PCB replacing the XIAO-C6/FireBeetle dev-board rigs. ESP32-C6-MINI-1 +
BMP581 + universal 24-pin EPD interface with on-board gated booster, USB-C
charging, LDO power tree. Design driven by the PPK2 measurement campaign in
[`docs/notes.md`](../../docs/notes.md) (repo root).

![Thermometer C6 rev A board & GDEM0154I61 (2026)](../../docs/photos/revA-GDEM0154I61.jpg)

## Docs in this directory

| Doc | What it is | Status |
|---|---|---|
| [BRINGUP.md](BRINGUP.md) | Bench queue and per-board state for rev A | live |
| [ORDERING.md](ORDERING.md) | Fab and assembly options, the JLCPCB order walk, quote history | procedure |
| [REV-B.md](REV-B.md) | Rev B proposal register: candidate, gate, expected, observed | proposal |
| [HAND-ROUTING.md](HAND-ROUTING.md) | Copper edits in the KiCad GUI, harvested back into the generator | procedure |
| [EE-PRIMER.md](EE-PRIMER.md) | Field guide to the schematic's symbols and idioms, by designator | background |
| [SCHEMATIC-VERIFICATION.md](SCHEMATIC-VERIFICATION.md) | Rev A pre-order schematic sign-off, 2026-07-20 | record |
| [REVIEW-KICAD-HAPPY.md](REVIEW-KICAD-HAPPY.md) | kicad-happy design review runs, 2026-07-17 and 2026-07-20 | record |
| [LAYOUT-PLAN.md](LAYOUT-PLAN.md) | How the layout was planned and decided, up to the 2026-07-20 order | historical |
| [ROUTER-NOTES.md](ROUTER-NOTES.md) | The retired greedy A* router | historical |
| [PATHFINDER-NOTES.md](PATHFINDER-NOTES.md) | Negotiated-congestion router experiment, not adopted | historical |
| [archive/](archive/README.md) | Hand-routed snapshots, the 2026-07-20 order as uploaded, worktree patches | record |
| [archive/proofs/](archive/proofs/README.md) | STEP, drawing and annotated-render proofs behind the J3/J4 respins | record |
| [archive/bringup-rev-a-first-article.md](archive/bringup-rev-a-first-article.md) | Rev A first article on board 1, Phases 0–2 and the Phase 3 items closed since | record |
| [../datasheets/](../datasheets/README.md) | Panel and carrier vendor PDFs, panel readback findings | reference |

Status: rev A built and working. Ordered 2026-07-20
([`archive/order-2026-07-20/`](archive/order-2026-07-20/)), landed at €273.93,
about €68.50 per assembled board ([`ORDERING.md`](ORDERING.md) §8). Where each
board is now: [`BRINGUP.md`](BRINGUP.md#boards-as-of-2026-12-22). Board 1
passed Phases 0–2 on 2026-07-29
([`archive/bringup-rev-a-first-article.md`](archive/bringup-rev-a-first-article.md)).
The deployment configuration is board 2 with a GDEH0576T81, fitted 2026-08-11;
its daily budget is in
[`docs/notes.md`](../../docs/notes.md#budget-as-measured-2026-08-11-thermometer-c6-board-2--t81-the-deployment-config).
Board 1 with the same panel and December's faster firmware sleeps at
**17.30µA** and spends 15.99mC per redraw `@4V2 bat`
([notes.md 2026-12-22](../../docs/notes.md#board-1--t81-cpu-at-160-mhz-against-80-2026-12-22)).
Board 1's 18.3µA deployment-path sleep floor at 4.2V over a full field
interval
([notes.md 2026-07-29](../../docs/notes.md#budget-as-measured-2026-07-29-thermometer-c6-board-1)),
against 21.7µA on the XIAO buck rig at the same voltage
([results table](../../docs/notes.md#results)), is the measurement that
validated the LDO tree. The board is 48×35mm, 2-layer, hand-routed and
DRC-clean at full severity. Fab export is `make fab` (gerbers/drill + CPL/BOM
zip, git-hash+date stamped, gated by `verify/check_fab.py`). Pre-order
schematic sign-off, requirements proven against primary sources, findings with
dispositions: [`SCHEMATIC-VERIFICATION.md`](SCHEMATIC-VERIFICATION.md).

The generator describes the rev B circuit ([`REV-B.md`](REV-B.md) scope).
`thermometer-c6.kicad_pcb` is the routed rev B board, radio included, not yet
ordered. Rev A's files are at tag `rev-a`.

## Why these choices (measurement rationale)

| Decision | Measurement behind it |
|---|---|
| LDO (not buck) 3.3V rail | XIAO's SGM6029C buck: razor-sharp dropout cliff at 3.545V → 0.5–0.9A brownout storms; forces 3.70V firmware shutdown, wasting ~12–15% of pack (notes.md 2026-07-05) |
| P-FET-gated EPD booster | DESPI-C02 leaks ~534µA with panel asleep; FDN340P gate mod → ~18µA (notes.md) |
| Switched 100k/100k battery divider | Always-on 200k divider ≈ 10µA (~⅔ of the sleep floor); 1M/1M biases the C6 SAR ADC low (~300ns sample window) (wiring.md) |
| High-side divider switch | Low-side switch leaves the sense node at VBAT through the top 100k → pin ESD diode clamps into 3V3 above ~3.7V (~5µA at 4.2V) |
| Load-sharing USB path | Without it, no-battery USB operation is limited to the 100mA charge current — EPD refresh peaks at ~465mA |
| Reverse-battery P-FET (Q6) | JST vs Adafruit pigtail polarity is a real supply-chain trap; MCP73831 abs-max is −0.3V — one AO3401A makes it survivable |
| EPD gate soft-start (R24/C28) | EPD_PWR_EN slamming Q2 on charge-shares 10µF against the rail faster than the LDO loop — ~100µs ramp kills the brownout risk |
| VBUS sense (R22/R23 → GPIO4) | Firmware needs to know USB is present: VBAT_ADC reads the charger CV node while charging, and SoC logic must ignore it; zero draw with USB absent |
| Fixed booster values (L1 10µH, R14 0.47Ω) | The universal config showed no rail sag under LUT 235 on board 2 + T81 ([notes.md 2026-08-11](../../docs/notes.md#boost-rails-under-the-worst-case-waveform-board-2--t81-2026-08-11)); rev A's jumper-selected alternatives are deleted |
| 32.768kHz crystal | C6 on internal RC runs hours fast over weeks (memory: project_c6_clock_drift) |

## Reference transcription: DESPI-C02 V1.0 (Good Display, 2018-07-06)

Transcribed from `hardware/datasheets/DESPI-C02_SCH V1.0.pdf` (visual + embedded netlist),
2026-07-07. This is the booster we replicate (with EPD_VCC gating added).

### 24-pin 0.5mm FPC panel pinout (P1, "FPC24(0.5MM)")

| Pin | Name | DESPI connection | Pin | Name | DESPI connection |
|---|---|---|---|---|---|
| 1 | NC | — | 13 | SCLK | host SPI SCK |
| 2 | GDR | Q1 gate + R1 10k→GND | 14 | SDI | host SPI MOSI |
| 3 | RESE | Q1 source + Rsense→GND | 15 | VDDIO | 3.3V |
| 4 | VGL | C1 4.7µF/25V→GND | 16 | VCI | 3.3V |
| 5 | VGH | C2 4.7µF/25V→GND | 17 | VSS | GND |
| 6 | TSCL | — (touch variant only) | 18 | VDD | C7 1µF/50V→GND |
| 7 | TSDA | — (touch variant only) | 19 | VPP | C8 1µF/50V→GND |
| 8 | BS | R4 3Ω→GND (= tied low, 4-wire SPI) | 20 | VSH | C9 4.7µF/25V→GND |
| 9 | BUSY | host | 21 | PREVGH | C5 4.7µF/25V→GND + D3 cathode |
| 10 | RES | host + R5 10k→3.3V pull-up | 22 | VSL | C10 4.7µF/25V→GND |
| 11 | D/C | host | 23 | PREVGL | C11 4.7µF/25V→GND + D1 anode |
| 12 | CS | host | 24 | VCOM | C12 1µF/50V→GND |

### Booster topology (all diodes MBR0530; orientation by function, not pin #)

- L1 10µH/1A: 3.3V → SW node
- Q1 Si1308EDL N-FET: gate=GDR (R1 10k bleed to GND), drain=SW, source=RESE
- RESE → Rsense → GND. DESPI: slide switch selects R3 0.47Ω or R2 3Ω.
  **This board: R14 0.47Ω wired direct.** Rev A selects 0.47Ω / 2.2Ω / 3Ω
  with solder jumpers (tables below).
- D3: anode=SW, cathode=PREVGH (boost rectifier)
- Negative charge pump: SW → C3 4.7µF/25V → X node; D2 anode=X, cathode=GND;
  D1 anode=PREVGL, cathode=X
- 3.3V rail bulk: C4 4.7µF/25V. (On this board the whole block hangs off the
  gated EPD_VCC rail, and the RES pull-up goes to EPD_VCC — never 3V3.)
- There are **no** PREVGH↔PREVGL/VCOM bridge caps in the real reference
  (the abandoned draft in `hardware/kicad/` invented them).

## ESP32-C6 pin map

| GPIO | Function | Notes |
|---|---|---|
| 0 / 1 | XTAL_32K_P / N | FC-135 32.768kHz + 20pF; R9 10M bias resistor DNP (rationale below the table) |
| 2 | VBAT_ADC (ADC1_CH2) | sense node of switched divider; 0V when divider off |
| 3 | RF_DIO (radio DIO0) with bench pad TP9 | the packet interrupt, driven by the radio; a low-power pin, so the radio can wake the chip from deep sleep; its track crosses the module's pad column through NC pad 21; rev A has VDIV_EN here |
| 4 | VBUS_SENSE (100k/100k from VBUS) | USB-presence detect, suppresses the SoC shutdown on USB; divider is dead (0V, zero drain) with USB unplugged |
| 5 | BTN (ADC1_CH5, wake-up pin) | three buttons on one resistor ladder, 100k pull-up ([radio and buttons](#868mhz-radio-and-buttons-rev-b)); rev A routes it to J5 |
| 6 / 7 | LP I2C SDA / SCL | fixed by silicon; BMP581; 4.7k pull-ups to 3V3; bench pads TP16 / TP17 |
| 8 | RF_NSS, 10k pull-up to 3V3 (R25) | STRAP: held high for download boot ([`SCHEMATIC-VERIFICATION.md`](SCHEMATIC-VERIFICATION.md) finding 1); the radio's NSS is an input and idles high on the same pull-up; rev A leaves it floating on J5 |
| 9 | BOOT button | strap, its intended use; 10k pull-up |
| 12 / 13 | USB D− / D+ | native USB-Serial-JTAG via USBLC6-2SC6 |
| 14 | VDIV_EN | 100k pull-down → divider hard-off in deep sleep and at reset; firmware drives it only while awake, so it needs no low-power pin; its track crosses the module's pad row through NC pad 7, open inside the module (datasheet v1.5, figure 8-1); rev A has EPD_PWR_EN here |
| 15 | Status LED with bench pad TP19 | safe: JTAG_SEL strap ignored at default eFuses |
| 16 / 17 | RF_MISO with bench pad TP8 / EPD_PWR_EN (P-FET gate) with bench pad TP18 | module pins TXD0/RXD0; the boot ROM log on TXD0 meets a radio MISO that is high-impedance while NSS is high; RXD0 is an input at reset and is NOT in the SDIO strap group (GPIO18–23 can toggle during early boot, esp-idf #11975), so the 10k gate pull-up keeps the panel off at reset/sleep; console and flashing use USB-Serial-JTAG; a serial adapter on TP8 and TP18 shares both pins with these functions ([bench pads](#bench-pads-rev-b)); rev A routes both to J5 and gates the panel from GPIO14 |
| 18–21 | EPD MOSI/SCK/CS/DC | SDIO-group boot toggles drive an unpowered panel — harmless; MOSI and SCK also go to the radio, each with a 100k pull-down (R31, R30); CS has a 100k pull-up to the switched panel rail (R32), so a released CS follows the panel's own rail and radio traffic cannot select a back-fed panel controller |
| 22 | EPD RST | 10k pull-up to **EPD_VCC** (gated) |
| 23 | EPD BUSY (input) | |

R9 parallels the crystal and is DNP by default. The C6's 32k oscillator
amplifier runs at very low gm, so startup margin depends on crystal ESR spread
(≤70kΩ allowed, rises when cold) and stray C. The bias resistor (Espressif HDG
checklist) gives the inverter a DC feedback path if a given board or batch
won't start.

## Debug header J5 (rev A only; 2×5, DNP, GND-first, no VBAT)

Rev B has no debug header. On rev A the silk carries only a `DBG` marker, so the
pinout lives here. Standard 2×5 numbering, pin 1 = the marked corner:

| Pin | Signal | | Pin | Signal |
|---|---|---|---|---|
| 1 | GND | | 2 | +3V3 |
| 3 | EN (reset) | | 4 | DBG_TX (UART0 TXD0, GPIO16) |
| 5 | DBG_RX (UART0 RXD0, GPIO17) | | 6 | VBUS_SENSE (GPIO4) |
| 7 | DBG_IO5 (spare GPIO5) | | 8 | DBG_IO8 (spare GPIO8, strap) |
| 9 | GND | | 10 | GND |

DNP by default — solder a header only if you need wired debug/UART. **BOOT is
not on J5** (it's the SW2 button only); only EN is exposed here.

## Bench pads (rev B)

Nineteen bare 1.5mm round pads take a soldered wire or a probe tip. Nothing
is assembled on them: they are in neither the BOM nor the placement file. They
are the board's only test points (`verify/check_pcb.py` check 15,
`verify/invariants.py`). The mounting holes are not grounded.

On the back, a box marked `PANEL` holds the panel's own pads and a box marked
`868 MHz RADIO` holds the radio's pads and its antenna land. `SCK` and `MOSI`
serve both and sit between the boxes. A label with two lines gives the board's
own function first, then the bench function.

| Ref | Net | Side | Position (mm) | Silk | Where |
|---|---|---|---|---|---|
| TP1 | GND | top | 39.5, 24.9 | `GND` | south-east, between the panel gate and J4 |
| TP2 | GND | bottom | 38.6, 21.0 | `GND` | 3.8mm east of TP10 |
| TP3 | EPD_BUSY (GPIO23) | bottom | 51.2, 9.0 | `BUSY` | `PANEL` box, north end |
| TP4 | EPD_DC (GPIO21) | bottom | 51.2, 15.3 | `DC` | `PANEL` box |
| TP5 | EPD_CS (GPIO20) | bottom | 51.2, 18.45 | `CS` | `PANEL` box |
| TP6 | EPD_SCK (GPIO19), panel and radio | bottom | 37.3, 10.1 | `SCK` | between the boxes |
| TP7 | EPD_MOSI (GPIO18), panel and radio | bottom | 34.2, 10.1 | `MOSI` | between the boxes |
| TP8 | RF_MISO (GPIO16, TXD0) | bottom | 10.25, 8.85 | `MISO` / `CPU TX` | radio box, under U1's north pin row |
| TP9 | RF_DIO (GPIO3) | bottom | 14.48, 12.8 | `DIO0` | radio box, under U1's east half |
| TP10 | +3V3, always on | bottom | 34.8, 21.0 | `3V3` | 3.8mm west of TP2 |
| TP11 | RF_RESET | bottom | 24.2, 8.85 | `RST` | radio box, behind U7's north edge |
| TP12 | EPD_VCC (switched panel rail) | bottom | 51.2, 21.6 | `3V3` | `PANEL` box, south end |
| TP13 | EPD_RST (GPIO22) | bottom | 51.2, 12.15 | `RST` | `PANEL` box |
| TP14 | RF_NSS (GPIO8, radio chip select) | bottom | 26.45, 12.8 | `CS` | radio box, behind U7's east edge |
| TP15 | RF_DIO2 (radio only, no GPIO) | bottom | 21.95, 12.8 | `DIO2` | radio box, behind U7's west edge |
| TP16 | SDA (GPIO6) | bottom | 43.4, 3.35 | `SDA` | north edge, west of the sensor island |
| TP17 | SCL (GPIO7) | bottom | 40.6, 3.35 | `SCL` | north edge, west of TP16 |
| TP18 | EPD_PWR_EN (GPIO17, RXD0) | bottom | 36.4, 14.55 | `PNL EN` / `CPU RX` | south of TP6 |
| TP19 | LED_STATUS (GPIO15) | bottom | 32.0, 14.55 | `LED` / `IO15` | south of TP7 |

Positions are board-relative, origin at the north-west corner of the
53.5×32mm outline seen from the top. Source: `verify/pads.py` on the generated
board. Pads on one side are 2.0mm or more apart centre to centre. The footprint
is `local:TestPoint_Pad_D1.5mm_Bare`, KiCad's `TestPoint_Pad_D1.5mm` with its
silk ring and the courtyard 0.2mm outside the pad.

Limits when wiring to them:

- TP10 and TP12 are different supplies. TP10 is the board's 3.3V. TP12 is the
  same voltage behind the panel switch Q2, off in sleep.
- TP10 is an output for an add-on: never feed 3V3 in through it (the RT9080
  back-feed limit, [bench procedures](#bench-procedures)).
- TP18 as `CPU RX`: the line is the panel gate, low is on, and R12 pulls it up
  through R24. Data from a serial adapter switches the panel supply on and off.
  Unplug the panel first, and unplug the adapter whenever the board is off,
  because its idle-high output feeds the processor through the pin.
- TP19 as `IO15`: the status LED and its 1k resistor (R8) load the pin.
- TP16 and TP17 are the sensor's bus, held up by 4.7k. Long wires add
  capacitance there, and an add-on needs an address other than the BMP581's.

## 868MHz radio and buttons (rev B)

Rev B carries an 868MHz radio built from parts and three user buttons, which
turn the thermometer into a thermostat. The radio is an SX1231H (U7), the
chip inside the RFM69CW module of the prototype, with its 32MHz crystal and
the antenna network of Semtech's +13dBm reference design. The wiring is under
"Rev B" in `docs/integration-hardware.md` of the
[acova-x2d](https://github.com/antoinecellerier/acova-x2d) repository.
Firmware does not exist yet. Layout state and open items:
[`REV-B.md`](REV-B.md#discrete-radio-and-new-outline-2026-12-17).

| U7 pin | Net | Goes to |
|---|---|---|
| 18 NSS | RF_NSS | GPIO8, with the 10k strap pull-up R25 |
| 15 SCK | EPD_SCK | GPIO19, shared with the panel; 100k pull-down R30 |
| 17 MOSI | EPD_MOSI | GPIO18, shared with the panel; 100k pull-down R31 |
| 16 MISO | RF_MISO | GPIO16, bench pad TP8 |
| 7 DIO0 | RF_DIO | GPIO3, bench pad TP9; the packet interrupt, able to wake the chip from deep sleep |
| 6 RESET | RF_RESET | bench pad TP11 only; active high, left floating in use |
| 9 DIO2 | RF_DIO2 | bench pad TP15 only; the raw data line of continuous mode, or AutoMode, high while a burst is on air |
| 4, 5 XTA, XTB | RF_XTA, RF_XTB | Y2 32MHz with C37 and C38, 15pF each |
| 1, 13 VBAT | +3V3 | always-on rail; C31, C33 100nF and C32 10µF |
| 2, 3 VR_ANA, VR_DIG | RF_VRANA, RF_VRDIG | C34, C35 100nF regulator capacitors |
| 21 RFIO | RF_IO | L3, then C40, L5 and L6 in series to AE1 |
| 24 VR_PA | RF_VRPA | PA choke L4 and C36 10nF |
| 14, 20, 22, 25 | GND | 25 is the exposed pad, with eight vias |
| 8, 10 to 12, 19, 23 | none | DIO1, DIO3 to DIO5, RXTX and PA_BOOST are unconnected |

The radio has no power switch and no reset line to the processor. Firmware
puts it to sleep over SPI. The chip's power-on reset covers a cold start.

AE1 is a 1.5×3mm bare land on the top side at the north edge, between MODE
and RST. Solder 86mm of insulated wire flat on it so that it leaves over the
edge. The antenna node has no ESD protection, so the insulation is the
protection. A plated 0.9mm hole at the land's inner end can anchor the
wire. Back silk marks it `868 MHz ANTENNA` and `WIRE 86 mm`.

| Claim | Proof |
|---|---|
| U7 land, pin order and pin 1 | [`archive/proofs/u7-sx1231h-land/`](archive/proofs/u7-sx1231h-land/VERDICT.md) |
| Y2 pads and its fit to the chip | [`archive/proofs/y2-crystal-pads/`](archive/proofs/y2-crystal-pads/VERDICT.md) |
| AE1 side, edge and clearances | [`archive/proofs/ae1-wire-land/`](archive/proofs/ae1-wire-land/VERDICT.md) |

The five buttons stand in one row along the north edge. From the west they
read `-`, `+`, `MODE`, then the antenna land, then `RST` and `BOOT`.

The buttons share GPIO5. R26 pulls BTN up to 3V3 with 100k, and each button
grounds BTN through its own resistor. All three levels are below the 0.825V
wake-up threshold (0.25 × 3.3V), so any press wakes the chip and one ADC read
names the button.

| Button | Silk | Resistor | BTN when pressed (computed) |
|---|---|---|---|
| SW5 | `MODE` | R29 1k | 0.033V |
| SW3 | `-` | R27 10k | 0.300V |
| SW4 | `+` | R28 22k | 0.595V |

`INTEGRATION.md` draws MODE as a direct short to ground. R29 makes it 1k, so a
pin driven high by mistake sources 3.3mA instead of a short-circuit current.

## Charging rule (product decision, 2026-07-07)

**Charge indoors only (0–45°C).** The MCP73831 has no thermistor input;
charging LiPo below 0°C plates lithium. The board carries this on back silk
(`CHARGE INDOORS 0-45°C`). Related: don't leave USB permanently attached — the
charger float-cycles the cell between ~3.95V and 4.2V indefinitely.
Firmware should also refuse to advertise "charge OK" below 0°C using the
BMP58x temperature (belt and braces; it cannot stop the charger).

## Booster solder jumpers (rev A only)

Rev B wires L1 10µH and R14 0.47Ω direct, with no jumpers. Rev A boards select
both with solder jumpers.

### Inductor solder jumpers (JP5/JP6), bridge exactly one

| Bridge | L | Pair with |
|---|---|---|
| JP5 (default) | L1 10µH | RESE 0.47Ω or 3Ω — the proven DESPI-C02 config for all six panels |
| JP6 | L2 47µH | RESE 2.2Ω (JP3) — the GDEH0576T81 datasheet booster spec |

### RESE solder jumpers (JP2/JP3/JP4), bridge exactly one

| Bridge | Rsense | Panel family |
|---|---|---|
| JP2 (default) | 0.47Ω | GDEW/GDEY (UC81xx): GDEW0154M09, GDEW0213M21, GDEW029I6FD, GDEM0154I61; proven with GDEH0576T81 too (DESPI-C02 heritage) |
| JP3 | 2.2Ω | GDEH0576T81 per its datasheet (bridge JP6 to select L2 47µH with it) |
| JP4 | 3Ω | GDEH/GDEM SSD16xx: GDEH0154Z90 (tri-color), GDEH0154D67, GDEH0213B73, GDEH029A1 |

## Bench procedures

- **PPK2 source-mode power, deployment path (used for all published board-1
  figures)**: feed J1 through a Dupont-into-JST harness (rev A: JP1
  untouched). Q6 and the MCP73831 VBAT-pin leakage are in the measurement by
  construction — true battery-terminal figures. `tools/ppk2.py` rail id:
  `reva-j1` (also what `ppk2.py sweep` sweeps for the battery-floor regime
  map).
- **IBAT break (rev A only) — battery-current (series) measurement**: cut
  JP1 open and insert a PPK2 (or any ammeter) across J2 (the 2-pin header
  silk-labelled `IBAT`, DNP by default — solder one in). Battery in JST as
  usual. JP1 ships as a factory copper bridge: knife-cut it the first time,
  re-close with solder afterwards (wicking only applies to a soldered
  re-bridge).
- **PPK2 source-mode at J2 (rev A only)**: feed J2 pin 2 + GND, JST empty,
  JP1 open. Pin 2 is VBAT — the charger output node, not VSYS (VSYS has no
  TP or header; probe D2's cathode pad). Powers the LDO tree + charger but
  excludes Q6. `tools/ppk2.py` rail id: `reva-j2`.
- **Do NOT back-feed 3V3**: RT9080 abs-max forbids VOUT > VIN + 0.3V, and
  its EN=0 active-discharge (~80Ω) would fight the source.
  3V3 is probe-only: TP4 on rev A, TP10 on rev B.
- Charge current: R3 10k → 100mA (0.25C for a 400–500mAh pouch). 4.99k →
  200mA if a bigger pack is fitted.
- C29 (10nF ADC reservoir on VBAT_ADC) is populated by default: enable the
  divider ~5ms before reading (τ = 50k × 10n = 0.5ms).
- BMP58x INT pins are unconnected: firmware must configure int_en=1,
  int_od=0, pad_int_drv=0 per the Bosch datasheets.
- Battery thresholds are board-scoped in Thermometer.cpp: **3550 warn /
  3500mV shutdown**, applied 2026-07-31 from the sweep and BOD-probe
  measurements
  ([notes.md 2026-07-30](../../docs/notes.md#thermometer-c6-board-1-bod-probe-at-sel_2-3v3-droop-at-the-refresh-peak-2026-07-30)).
  Droop at the refresh peak is ≈300mV, so 3500 keeps ~200mV of rail margin
  over the C6's 3.0V spec floor. That recovers most of the ~25% of pack
  capacity the buck-era 3700mV cutoff stranded; the cold and real-cell
  BOD-probe runs decide whether 3450 (~5-8% more, OCV estimate) is safe.
- Open first-article measurements: [`BRINGUP.md`](BRINGUP.md) Phase 3. The
  32k crystal is proven running warm on board 1 (no RTC fallback warning);
  cold start is still open there.
- While charging, the board self-heats slightly — BMP581 temperature reads
  high until it cools; log accordingly.

## BOM

Generated at `bom/thermometer-c6-bom.csv` (JLCPCB columns) from circuit.py.
Re-verify stock at order time for every line. Notable parts:

| Part | LCSC | Note |
|---|---|---|
| ESP32-C6-MINI-1-N4 | C5736265 | |
| RT9080-33GJ5 | C841192 | |
| MCP73831-2 | C424093 | |
| Si1308EDL | C469327 | low stock; fallback Si1304BDL clone C7419947 |
| MBR0530 TWGMC | C5204746 | |
| FPC-05FB-24PH20 dual-contact | C2856831 | the bottom-contact-only FPC-05F-24PH20 C2856805 must NOT be substituted |
| SWPA4030S100MT | C38117 | |
| FC-135 | C32346 | |
| BMP581 | C5362283 | restocked at LCSC as of 2026-07-17 (3,675 pcs); U5 is the only sensor site, so there is no on-board fallback |
| SX1231HIMLTRT (U7) | C3606792 | 8 in stock at JLC on 2026-12-16; SX1231IMLTRT C2654649, 10 in stock, is the same footprint without the +20dBm amplifier, which this board leaves unconnected |
| X201632MMB4SI 32MHz (Y2) | C383840 | 27680 in stock at LCSC on 2026-12-17 |
| 22k 0402 (R28) | C25768 | LCSC number not verified against the catalogue; check at order |

### FPC socket, a measured requirement

DESPI-C02 §4.5 requires an FPC socket with "contact at up side or both
side", hence the dual-contact FPC-05FB. This became a measured requirement on
2026-08-11, not a paper one. The GDEH0576T81's FPC carries its contacts on the
REAR face (away from the screen); every other panel bench-tested here
(GDEM0154I61, GDEY0213M21, GDEH0154Z90, GDEW029I6FD) has them on the FRONT. A
single-side socket would have worked on every panel used during bring-up and
failed on the one panel this board is built for. This line item is a requirement,
not margin.

### J4 footprint and datum

- J4 uses the hand-drawn `local:XUNPU_FPC-05FB-24PH20` footprint, transcribed
  from the XUNPU FPC-05FB-NPH20 manufacture drawing: pads 0.3×1.2 @0.5mm, tabs
  2.0×1.8 at ±7.3/+1.625 center-to-center. It agrees exactly with the
  EasyEDA/JLC C2856831 land pattern.
- The FPC-05FB is a rear-flip connector. The SMT contact tails and pad row sit
  at the REAR (actuator) face; the mouth and cable entry are on the far side,
  4.95mm from the pad centers. Body depth is 5.40 per the XUNPU drawing and a
  VERTEX_POINT-only STEP bbox (`archive/proofs/j3-land/` §7, 2026-07-20). The
  earlier 6.55 (also quoted as 6.6) came from bounding-boxing raw
  CARTESIAN_POINTs, which include LINE/AXIS2_PLACEMENT_3D entities that own no
  geometry.
- On the board J4 is placed at rot 90 with the tail/pad column WEST (x41.45)
  and the mouth EAST at x46.40, so the panel cable approaches from the east
  edge. The mouth sits 1.60mm inboard of the edge rather than flush. That is
  harmless for an FPC, since the cable bottoms out inside the housing either
  way, and it leaves the body fully supported.
- Pad 1 = panel circuit 1 sits at the NORTH end. The footprint pads are
  numbered to keep pin 1 north despite the rear-flip geometry, and the pin-1
  silk dot marks it. Pin-1 direction is verified against the DESPI-C02 manual
  photos (P1 silk: "1" and "24" end markers, "24" at the P1-refdes end). The
  DESPI "P1" silk next to the pin-24 marker is the connector refdes, not
  pin 1.

## Alternate sensor: BMP585 (rev A only; U6, DNP)

Rev B has no U6 site. Rev A carries footprints for BOTH BMP581 (U5, LGA-10 2×2)
and BMP585 (U6, LGA-9 3.25×3.25, media-resistant — suitable for
outdoor/weather-exposed builds; gel-protected port under the metal lid, keep the
Ø2.2mm opening unobstructed in the enclosure). Same LP I2C bus, same 0x47
strapping (CSB+SDO→VDDIO), same register map — the firmware BMP58x driver reads
the chip-ID (0x50=581, 0x51=585) and works with either unchanged. **Populate
exactly one**: both strap to address 0x47. BMP585 = LCSC C18184976. Its
datasheet requires a 10Ω supply series resistor only for supply ramps <10µs —
not applicable here (always-on 3V3 rail, never GPIO-gated).

## Regenerating

```
make check   # generate + ERC + netlist golden check + invariants + footprints
make pdf     # out/thermometer-c6.pdf for review
```

The `.kicad_sch` is generated by `generator/generate.py` from
`generator/circuit.py` (nets/parts) + `generator/layout.py` (placement and
drawn wire routes) — edit those, never the .kicad_sch. Connectivity is
verified three ways: generator geometric checks (cross-net coincidence =
build error), `kicad-cli` ERC at zero tolerance, and exact netlist matching
against circuit.py (anonymous `~` nets matched by pin set).

## Closed items

Sign-off items and follow-up phases, all dispositioned. The bench queue is
[`BRINGUP.md`](BRINGUP.md); phase numbers below refer to the
[first-article record](archive/bringup-rev-a-first-article.md).

| Item | Disposition | Date |
|---|---|---|
| BMP581 sourcing | Restocked at LCSC (3,675 pcs); the ordered boards populate U5 BMP581. Rev A keeps the BMP585 (C18184976) U6 populate-one alternate site; rev B deletes it | 2026-07-17 |
| Si1308EDL stock thin | Resolved by the order: C469327 is on the boards; the fallback Si1304BDL clone C7419947 was never needed | — |
| Reverse-polarity protection | Q6 AO3401A P-FET at the JST ("Why these choices") blocks a reversed cell; keyed JST + silk stay the first line of defense; body diode 0.4259V diode-mode pass on board 1 (Phase 0) | — |
| EPD SPI/control series resistors omitted | Closed by construction: boards fabbed without them, firmware floats the pins when the panel is gated off (src/Display.cpp), first render passed on board 1 (Phase 2); see SCHEMATIC-VERIFICATION.md | — |
| JST-PH polarity | DMM on the loose plug: red wire / + contact mates with J1's `+`-marked pad (Phase 0). JST vs Adafruit convention still differs; re-check any new pigtail | 2026-07-29 |
| FPC footprint | Hand-drawn `local:XUNPU_FPC-05FB-24PH20` (BOM section), respun 2026-07-19 after a numeric STEP proof (`archive/proofs/j4-proof/`), body depth corrected to 5.40 | 2026-07-20 |
| FPC placement and pin 1 | 75/75 placements verified pre-order ([`archive/order-2026-07-20/`](archive/order-2026-07-20/)); J4 pin-1 north / mouth-east confirmed by continuity on board 1 (Phase 0) | 2026-07-29 |
| 32k crystal populated by default | On the ordered boards and oscillating on board 1 (no RTC fallback warning in the boot log); cold start is a [`BRINGUP.md`](BRINGUP.md) Phase 3 item | — |
| Old Copilot draft | `hardware/kicad/` was never merged and exists only on the unmerged branch `hardware/custom-esp32c6-pcb`. Nothing in the tree to delete; whether to delete that branch is still open | — |
| PCB layout (2-layer) | Booster switch loop tight, RESE sense short, no-copper zone under BMP581, antenna keep-out per Espressif HDG; JLCPCB gerbers/drill + CPL/BOM via `make fab`, order per [`ORDERING.md`](ORDERING.md) | — |
| Firmware | `THERMOMETER_C6_BOARD` variant (`thermometer_c6_*` envs in platformio.ini): pins per the pin map above, 32k crystal via `sdkconfig.defaults.thermometer_c6` | — |
| Fab order | [`archive/order-2026-07-20/`](archive/order-2026-07-20/); landed cost breakdown in [`ORDERING.md`](ORDERING.md) §8 | 2026-07-20 |
| Bring-up Phases 0–2 | Done on board 1 ([archive record](archive/bringup-rev-a-first-article.md)); measured numbers in the [`docs/notes.md`](../../docs/notes.md) power logbook | 2026-07-29 |

## Routed-copper census (rev A final vs the pre-connector-fix board)

`python3 verify/copper_stats.py --vs 9100758` — baseline `9100758` is the last
commit before the J4 mouth-east respin, the J3 datum/land fork and the R2.2
corners. Tracks and vias only; pours are regenerated fill, not authored copper.

```
segments   977 ->  906     -71  (-7.3%)
vias       189 ->  154     -35 (-18.5%)
F.Cu mm  756.1 -> 643.5  -112.5 (-14.9%)
B.Cu mm  840.6 -> 736.2  -104.4 (-12.4%)
total   1596.6 ->1379.7  -216.9 (-13.6%)
nets shorter 40   longer 2   ~unchanged 18   (of 60)

vias by region   FPC/east x>36  36 -> 27      USB/north y<9  51 -> 28
                 west x<20      84 -> 72
```

The USB/north region shed 45% of its vias; CHG_STAT, EPD_SCK, VBUS and VBAT
each lost 12–19mm. About 48% of copper length is off the 45/90 grid:
free-angle routing is the chosen style, not drift.

## Rev B candidates

The proposal register, with the research behind each row, is
[`REV-B.md`](REV-B.md). Nothing there is ordered.
