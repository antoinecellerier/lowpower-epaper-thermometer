# Rev B board reference

Applies to: rev B, which is what the generator and the KiCad files on master
describe. Routed, **not ordered**, so nothing here is measured on rev B
hardware. What is left before the order: [`REV-B-STATUS.md`](REV-B-STATUS.md). For the boards
that exist, read [`REV-A.md`](REV-A.md).

Schematic: [`rev-b-schematic.pdf`](rev-b-schematic.pdf), the circuit as of
`3539021`. After a circuit change, run `make pdf` and copy
`out/thermometer-c6.pdf` over it.

Contents: [pin map](#esp32-c6-pin-map) · [bench pads](#bench-pads) ·
[radio](#868mhz-radio) · [buttons](#buttons) · [bench rules](#bench-rules) ·
[panel socket](#panel-socket-j4) · [parts](#parts) ·
[layout constraints](#layout-constraints)

**Never feed power into 3V3 (TP10).** The RT9080 forbids VOUT above VIN + 0.3V,
and with EN low it discharges its output through about 80Ω. Inject bench power
at the battery connector J1.

## ESP32-C6 pin map

| GPIO | Function | Pad | Notes |
|---|---|---|---|
| 0 / 1 | XTAL_32K_P / N | | FC-135 32.768kHz + 20pF; R9 10M bias resistor DNP |
| 2 | VBAT_ADC (ADC1_CH2) | | switched divider; 0V when the divider is off |
| 3 | RF_DIO (radio DIO0) | TP9 | packet interrupt, driven by the radio; can wake the chip |
| 4 | VBUS_SENSE | | 100k/100k from VBUS; 0V with USB unplugged |
| 5 | BTN (ADC1_CH5) | | three buttons on one resistor ladder, 100k pull-up; can wake the chip |
| 6 / 7 | LP I2C SDA / SCL | TP16 / TP17 | fixed by silicon; BMP581; 4.7k pull-ups to 3V3 |
| 8 | RF_NSS | TP14 | strap; 10k pull-up to 3V3 (R25) |
| 9 | BOOT button | | strap, its intended use; 10k pull-up |
| 12 / 13 | USB D− / D+ | | native USB-Serial-JTAG via USBLC6-2SC6 |
| 14 | VDIV_EN | | 100k pull-down, divider hard-off in deep sleep and at reset |
| 15 | Status LED | TP19 | JTAG_SEL strap ignored at default eFuses |
| 16 | RF_MISO | TP8 | module pin TXD0 |
| 17 | EPD_PWR_EN (P-FET gate) | TP18 | module pin RXD0; 10k pull-up, panel off at reset and sleep |
| 18 / 19 | EPD MOSI / SCK | TP7 / TP6 | shared with the radio; 100k pull-downs R31 / R30 |
| 20 | EPD CS | TP5 | 100k pull-up to EPD_VCC (R32) |
| 21 | EPD DC | TP4 | |
| 22 | EPD RST | TP13 | 10k pull-up to EPD_VCC, the switched panel rail |
| 23 | EPD BUSY (input) | TP3 | |

- **GPIO0, 1.** R9 parallels the crystal. The C6's 32k oscillator runs at very
  low gm, so startup margin depends on crystal ESR spread (≤70kΩ allowed, rises
  when cold) and stray capacitance. R9 gives the inverter a DC feedback path
  (Espressif HDG checklist) if a board or batch won't start.
- **GPIO3.** The track crosses the module's pad column through NC pad 21.
- **GPIO4** tells the firmware that USB is present, which suppresses the
  low-battery shutdown.
- **GPIO8** is held high for download boot
  ([`schematic-verification.md`](archive/rev-a/schematic-verification.md)
  finding 1). The radio's NSS is an input and idles high on the same pull-up.
- **GPIO14** is driven only while the chip is awake, so it needs no low-power
  pin. The track crosses the module's pad row through NC pad 7, open inside the
  module (datasheet v1.5, figure 8-1).
- **GPIO16.** The boot ROM's log on TXD0 meets a radio MISO that is
  high-impedance while NSS is high.
- **GPIO17** is an input at reset and is not in the SDIO strap group, so the 10k
  gate pull-up keeps the panel off. GPIO18 to 23 can toggle during early boot
  (esp-idf #11975); they drive an unpowered panel, which is harmless.
- **GPIO16, 17.** Console and flashing use USB-Serial-JTAG. A serial adapter on
  TP8 and TP18 shares both pins with the functions above
  ([limits](#limits-when-wiring-to-the-pads)).
- **GPIO20.** With R32 a released CS follows the panel's own rail, so radio
  traffic cannot select a back-fed panel controller.

## Bench pads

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

### Limits when wiring to the pads

- TP10 and TP12 are different supplies. TP10 is the board's 3.3V. TP12 is the
  same voltage behind the panel switch Q2, off in sleep.
- TP10 is an output for an add-on: never feed 3V3 in through it (the RT9080
  back-feed limit above).
- TP18 as `CPU RX`: the line is the panel gate, low is on, and R12 pulls it up
  through R24. Data from a serial adapter switches the panel supply on and off.
  Unplug the panel first, and unplug the adapter whenever the board is off,
  because its idle-high output feeds the processor through the pin.
- TP19 as `IO15`: the status LED and its 1k resistor (R8) load the pin.
- TP16 and TP17 are the sensor's bus, held up by 4.7k. Long wires add
  capacitance there, and an add-on needs an address other than the BMP581's.

## 868MHz radio

The radio and the three user buttons turn the thermometer into a thermostat. The
radio is built from parts: an SX1231H (U7), the chip inside the RFM69CW module of
the prototype, with its 32MHz crystal and the antenna network of Semtech's
+13dBm reference design. The wiring is under "Rev B" in `docs/integration-hardware.md` of the
[acova-x2d](https://github.com/antoinecellerier/acova-x2d) repository.
Firmware does not exist yet. Layout state and open items:
[`REV-B-STATUS.md`](REV-B-STATUS.md).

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
| 14, 20, 22, 25 | GND | 25 is the exposed pad, with seven vias |
| 8, 10 to 12, 19, 23 | none | DIO1, DIO3 to DIO5, RXTX and PA_BOOST are unconnected |

The radio has no power switch and no reset line to the processor. Firmware
puts it to sleep over SPI. The chip's power-on reset covers a cold start.

AE1 is a 1.5×3mm bare land on the top side at the north edge, between MODE
and RST. Solder 86mm of insulated wire flat on it so that it leaves over the
edge. The antenna node has no ESD protection, so the insulation is the
protection. A plated 0.9mm hole at the land's inner end can anchor the
wire. Back silk marks it `ANTENNA WIRE 86 mm`, in the `868 MHz RADIO` box.

| Claim | Proof |
|---|---|
| U7 land, pin order and pin 1 | [`archive/proofs/u7-sx1231h-land/`](archive/proofs/u7-sx1231h-land/VERDICT.md) |
| Y2 pads and its fit to the chip | [`archive/proofs/y2-crystal-pads/`](archive/proofs/y2-crystal-pads/VERDICT.md) |
| AE1 side, edge and clearances | [`archive/proofs/ae1-wire-land/`](archive/proofs/ae1-wire-land/VERDICT.md) |

## Buttons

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

MODE goes through R29, 1k, and not straight to ground, so a
pin driven high by mistake sources 3.3mA instead of a short-circuit current.

## Bench rules

- Feed bench power at J1. The reverse-battery FET Q6 and the charger's VBAT-pin
  leakage are then in the measurement, so it reads true battery-terminal
  figures. There is no series break for a battery-current measurement.
- Charge current is set by R3: 10k gives 100mA (0.25C for a 400–500mAh pouch),
  4.99k gives 200mA for a bigger pack.
- C29 is a 10nF reservoir on VBAT_ADC. Enable the divider about 5ms before
  reading (τ = 50k × 10n = 0.5ms).
- The BMP581 INT pin is unconnected. Firmware must configure int_en=1, int_od=0,
  pad_int_drv=0 per the Bosch datasheet.
- Battery thresholds are 3550mV warn and 3500mV shutdown, measured on
  [rev A](REV-A.md#battery-thresholds) and not yet on rev B.
- While charging, the board self-heats and the BMP581 reads high until it cools
  (seen on rev A, unmeasured on rev B). Log accordingly.
- The booster is fixed: L1 10µH and R14 0.47Ω, no jumpers. The circuit is the
  [DESPI-C02 booster](../datasheets/README.md#despi-c02-booster-and-panel-pinout).

## Panel socket J4

**The socket must have contacts on both sides**: XUNPU FPC-05FB-24PH20, LCSC
C2856831. DESPI-C02 §4.5 asks for "contact at up side or both side", and it
became a measured requirement on 2026-08-11. The GDEH0576T81's FPC carries its
contacts on the REAR face (away from the screen). Every other panel bench-tested
here (GDEM0154I61, GDEY0213M21, GDEH0154Z90, GDEW029I6FD) has them on the FRONT.
A single-side socket would have worked on every panel used during bring-up and
failed on the one panel this board is built for.

- The footprint is the hand-drawn `local:XUNPU_FPC-05FB-24PH20`, transcribed from
  the XUNPU FPC-05FB-NPH20 manufacture drawing: pads 0.3×1.2 @0.5mm, tabs
  2.0×1.8 at ±7.3/+1.625 center-to-center. It agrees exactly with the
  EasyEDA/JLC C2856831 land pattern.
- The FPC-05FB is a rear-flip connector. The SMT contact tails and pad row sit at
  the REAR (actuator) face. The mouth and cable entry are on the far side,
  4.95mm from the pad centers.
- Body depth is 5.40 per the XUNPU drawing and a VERTEX_POINT-only STEP bbox
  (`archive/proofs/j3-land/` §7, 2026-07-20). The earlier 6.55 (also quoted as
  6.6) came from bounding-boxing raw CARTESIAN_POINTs, which include
  LINE/AXIS2_PLACEMENT_3D entities that own no geometry.
- Pad 1 is panel circuit 1, at the north end, marked by the silk dot. The pads
  are numbered to keep pin 1 north despite the rear-flip geometry.
- Pin-1 direction is verified against the DESPI-C02 manual photos (P1 silk: "1"
  and "24" end markers, "24" at the P1-refdes end). The DESPI "P1" silk next to
  the pin-24 marker is the connector refdes, not pin 1.

J4 centres on the east edge at rot 90, pads west, mouth east. Rev A's position is
in [`REV-A.md`](REV-A.md#panel-socket-j4).

## Parts

Generated at `bom/thermometer-c6-bom.csv` (JLCPCB columns) from circuit.py.
Re-verify stock at order time for every line. Notable parts:

| Part | LCSC | Note |
|---|---|---|
| ESP32-C6-MINI-1-N4 | C5736265 | |
| RT9080-33GJ5 | C841192 | |
| MCP73831-2 | C424093 | |
| Si1308EDL | C469327 | low stock; fallback Si1304BDL clone C7419947 |
| MBR0530 TWGMC | C5204746 | |
| FPC-05FB-24PH20 dual-contact (J4) | C2856831 | the bottom-contact-only FPC-05F-24PH20 C2856805 must NOT be substituted |
| SWPA4030S100MT | C38117 | |
| FC-135 | C32346 | |
| BMP581 | C5362283 | restocked at LCSC as of 2026-07-17 (3,675 pcs); U5 is the only sensor site, so there is no on-board fallback |
| SX1231HIMLTRT (U7) | C3606792 | 8 in stock at JLC on 2026-12-16; SX1231IMLTRT C2654649, 10 in stock, is the same footprint without the +20dBm amplifier, which this board leaves unconnected |
| X201632MMB4SI 32MHz (Y2) | C383840 | 27680 in stock at LCSC on 2026-12-17 |
| 22k 0402 (R28) | C25768 | LCSC number not verified against the catalogue; check at order |

## Layout constraints

Fab and vendor figures the placement study worked to, looked up 2026-11-12. Each
is quoted from the source named; none is measured. The antenna-placement row is
not met: the antenna stays on the board, 0.3mm inside the edge, because an
overhang was declined as fragile. What was concluded from them:
[design log](archive/rev-b/design-log.md#layout-constraints-for-the-re-layout-looked-up-2026-11-12).

| Constraint | Figure | Source |
|---|---|---|
| Solder mask bridge, white mask, 1oz | 0.13mm minimum | JLC PCB capabilities page |
| Mask opening to neighbouring trace | 0.09mm minimum | same |
| Tented via hole | 0.4mm or less preferred, 0.5mm maximum | JLC via-covering article, updated 2026-11-10 |
| Plugged via to a mask opening | 0.35mm minimum, so plugging is not usable beside pads | same |
| Via hole to track | 0.2mm | JLC PCB capabilities page |
| Non-plated slot width | 1.0mm minimum | same |
| Standard PCBA single board | **70×70mm minimum**, edge rails and fiducials necessary | JLC assembly capabilities page |
| Antenna placement | antenna outside the base board, feed point close to the board edge; not in the board centre with cut-outs on four sides | ESP32-C6 Hardware Design Guidelines, "Positioning a Module on a Base Board" |
| Antenna clearance | at least 15mm in all directions, stated for the housing | same |
| U1 ground pad | soldering it "is not a must"; it improves thermal performance | ESP32-C6-MINI-1 datasheet v1.5 (2026-06-16), section 9 |
| 32k crystal traces | no vias on the clock traces; load capacitors on the two sides of the crystal; no signal trace under it | Hardware Design Guidelines, "Crystal" |
| 32k crystal ESR | 70kΩ maximum | datasheet v1.5, figure 9-1 |
