# Rev A board reference

Applies to: rev A, boards 1 to 5, ordered 2026-07-20. The hardware is frozen, so
this file only gets corrections. What is left to measure, and where each board
is: [`BRINGUP.md`](BRINGUP.md).

The KiCad files on master are rev B. Rev A's are here:

| What | Where |
|---|---|
| Schematic | [`rev-a-schematic.pdf`](archive/rev-a/rev-a-schematic.pdf) |
| Board, generator and checks | git tag `rev-a` |
| Files the boards were built from | [`order-2026-07-20/`](archive/rev-a/order-2026-07-20/README.md) |
| First bring-up, board 1 | [`first-article.md`](archive/rev-a/first-article.md) |

Contents: [pin map](#esp32-c6-pin-map) · [test points](#test-points) ·
[debug header J5](#debug-header-j5) · [solder jumpers](#booster-solder-jumpers) ·
[flashing](#flashing) · [bench procedures](#bench-procedures) · [battery thresholds](#battery-thresholds)
· [alternate sensor](#alternate-sensor-bmp585-u6-dnp) ·
[panel socket](#panel-socket-j4) · [parts](#parts)

**Never feed power into 3V3 (TP4, J5 pin 2).** The RT9080 forbids VOUT above
VIN + 0.3V, and with EN low it discharges its output through about 80Ω.

## ESP32-C6 pin map

Checked against `generator/circuit.py` at tag `rev-a`, 2026-12-23.

| GPIO | Function | Notes |
|---|---|---|
| 0 / 1 | XTAL_32K_P / N | FC-135 32.768kHz + 20pF; R9 10M bias resistor DNP |
| 2 | VBAT_ADC (ADC1_CH2) | switched divider; 0V when the divider is off |
| 3 | VDIV_EN | 100k pull-down, divider hard-off in deep sleep |
| 4 | VBUS_SENSE | 100k/100k from VBUS; 0V with USB unplugged |
| 5 | spare, on J5 | strap-adjacent (SDIO clock edge only at default eFuses); keep high-Z |
| 6 / 7 | LP I2C SDA / SCL | fixed by silicon; BMP581; 4.7k pull-ups to 3V3 |
| 8 | spare, on J5 | strap: must be free to pull high for download boot |
| 9 | BOOT button | strap, its intended use; 10k pull-up |
| 12 / 13 | USB D− / D+ | native USB-Serial-JTAG via USBLC6-2SC6 |
| 14 | EPD_PWR_EN (P-FET gate) | 10k pull-up, panel off at reset and sleep |
| 15 | Status LED | JTAG_SEL strap ignored at default eFuses |
| 16 / 17 | UART0 TX / RX, on J5 | module pins TXD0 / RXD0 |
| 18 / 19 / 20 / 21 | EPD MOSI / SCK / CS / DC | boot toggles drive an unpowered panel |
| 22 | EPD RST | 10k pull-up to EPD_VCC, the switched panel rail |
| 23 | EPD BUSY (input) | |

- GPIO14 gates the panel because it is not in the SDIO strap group: GPIO18 to 23
  can toggle during early boot (esp-idf #11975).
- GPIO4 tells the firmware that USB is present, which suppresses the low-battery
  shutdown.
- R9 parallels the crystal. The C6's 32k oscillator runs at very low gm, so
  startup margin depends on crystal ESR spread (≤70kΩ allowed, rises when cold)
  and stray capacitance. R9 gives the inverter a DC feedback path (Espressif
  HDG checklist) if a board or batch won't start. The crystal is proven running
  warm on board 1 (no RTC fallback warning). Cold start is still open in
  [`BRINGUP.md`](BRINGUP.md).

## Test points

All on the back. Positions are board-relative in mm, origin at the north-west
corner of the 48×35mm outline seen from the top. Source: the board file at tag
`rev-a`.

| Ref | Net | Position |
|---|---|---|
| TP1 | VBAT | 15.2, 26.1 |
| TP2, TP3 | GND | 21.2, 27.4 and 23.9, 27.4 |
| TP4 | 3V3, probe only | 11.4, 23.3 |
| TP5 | EPD_VCC, the switched panel rail | 21.3, 21.8 |
| TP6 | PREVGH | 38.5, 22.0 |
| TP7 | PREVGL | 35.5, 25.6 |
| TP8 | GDR | 31.3, 14.4 |
| TP9 | RESE; reads about 0.6Ω to GND by design (board 1) | 35.5, 9.8 |
| TP10 | VCOM | 38.3, 25.6 |
| TP11 | VBAT_ADC | 12.1, 27.7 |

VSYS has no test point. Probe D2's cathode pad (band, west), Q1's source, or
C1/C2.

## Debug header J5

2×5, not fitted, GND first, no VBAT. The top silk carries only a `DBG` marker;
the back silk labels the pins. Standard 2×5 numbering, pin 1 = the marked
corner:

| Pin | Signal | | Pin | Signal |
|---|---|---|---|---|
| 1 | GND | | 2 | +3V3 |
| 3 | EN (reset) | | 4 | DBG_TX (UART0 TXD0, GPIO16) |
| 5 | DBG_RX (UART0 RXD0, GPIO17) | | 6 | VBUS_SENSE (GPIO4) |
| 7 | DBG_IO5 (spare GPIO5) | | 8 | DBG_IO8 (spare GPIO8, strap) |
| 9 | GND | | 10 | GND |

Solder a header only for wired debug or UART. BOOT is not on J5, it is the SW2
button only.

## Booster solder jumpers

Two choices, inductor and RESE resistor. Bridge exactly one of each.

| Bridge | Inductor | Pair with |
|---|---|---|
| JP5 (default) | L1 10µH | RESE 0.47Ω or 3Ω; the proven DESPI-C02 config for all six panels |
| JP6 | L2 47µH | RESE 2.2Ω (JP3); the GDEH0576T81 datasheet booster spec |

| Bridge | RESE | Panel family |
|---|---|---|
| JP2 (default) | 0.47Ω | GDEW/GDEY (UC81xx): GDEW0154M09, GDEW0213M21, GDEW029I6FD, GDEM0154I61; proven with GDEH0576T81 too (DESPI-C02 heritage) |
| JP3 | 2.2Ω | GDEH0576T81 per its datasheet (bridge JP6 to select L2 47µH with it) |
| JP4 | 3Ω | GDEH/GDEM SSD16xx: GDEH0154Z90 (tri-color), GDEH0154D67, GDEH0213B73, GDEH029A1 |

The circuit these select parts of is the
[DESPI-C02 booster](../datasheets/README.md#despi-c02-booster-and-panel-pinout).

## Flashing

From the repo root, with the board on USB:

```bash
~/.platformio/penv/bin/pio run -e thermometer_c6_release -t upload
```

That builds for the 920×680 panel. For another panel, or after a panel swap, read
[Environments](../../docs/build-system.md#environments) first: firmware for the
wrong panel leaves a garbled or stale frame, and may blink the status LED as a
panel fault.

A sleeping board has no USB port. Plug it into a computer and wait for `! USB` on
the panel: the port then stays open. If it never appears, hold BOOT, tap RST and
release BOOT.

Flashing keeps the history archive; `esptool erase_flash` destroys it.

## Bench procedures

`tools/ppk2.py` knows the two injection points as rails.

| Task | How | Rail id |
|---|---|---|
| Power at the battery terminals; all published board 1 figures | feed J1 through a Dupont-into-JST harness, JP1 untouched; Q6 and the MCP73831 VBAT-pin leakage are in the measurement | `reva-j1` |
| Power behind the reverse-battery FET | JST empty, JP1 cut open, feed J2 pin 2 + GND; powers the LDO tree and the charger, excludes Q6 | `reva-j2` |
| Battery current in series | cut JP1 open, put a PPK2 or ammeter across J2, battery in the JST as usual | |

- J2 is the 2-pin header silk-labelled `IBAT`, not fitted. Pin 1 is the battery
  side (VBAT_RAW). Pin 2 is VBAT, the charger output node, not VSYS.
- JP1 ships as a factory copper bridge. Knife-cut it the first time and re-close
  it with solder. Wicking only opens a soldered re-bridge.
- `ppk2.py sweep` uses `reva-j1` for the battery-floor regime map.
- Charge current is set by R3: 10k gives 100mA (0.25C for a 400–500mAh pouch),
  4.99k gives 200mA for a bigger pack.
- C29 is a 10nF reservoir on VBAT_ADC. Enable the divider about 5ms before
  reading (τ = 50k × 10n = 0.5ms).
- The BMP58x INT pins are unconnected. Firmware must configure int_en=1,
  int_od=0, pad_int_drv=0 per the Bosch datasheets.
- While charging, the board self-heats slightly and the BMP581 reads high until
  it cools. Log accordingly.

## Battery thresholds

**3550mV warn, 3500mV shutdown**, board-scoped in `include/BatteryLevels.h`, applied
2026-07-31 from the sweep and BOD-probe measurements
([notes.md 2026-07-30](../../docs/notes.md#thermometer-c6-board-1-bod-probe-at-sel_2-3v3-droop-at-the-refresh-peak-2026-07-30)).

Droop at the refresh peak is ≈300mV, so 3500 keeps ~200mV of rail margin over
the C6's 3.0V spec floor. That recovers most of the ~25% of pack capacity the
buck-era 3700mV cutoff stranded. The cold and real-cell BOD-probe runs in
[`BRINGUP.md`](BRINGUP.md) decide whether 3450 (~5-8% more, OCV estimate) is
safe.

## Alternate sensor: BMP585 (U6, DNP)

Rev A carries footprints for both the BMP581 (U5, LGA-10 2×2, fitted) and the
BMP585 (U6, LGA-9 3.25×3.25, LCSC C18184976). **Populate exactly one**: both
strap to address 0x47 (CSB+SDO→VDDIO) on the same LP I2C bus.

- The BMP585 is media-resistant and suits outdoor builds. Its gel-protected port
  is under the metal lid, so the enclosure must keep the Ø2.2mm opening clear.
- The register map is the same. The firmware's BMP58x driver reads the chip ID
  (0x50 = 581, 0x51 = 585) and works with either unchanged.
- Its datasheet asks for a 10Ω supply series resistor only for supply ramps
  under 10µs. That does not apply here: the 3V3 rail is always on, never
  GPIO-gated.

## Panel socket J4

J4 stands at rot 90 with the pad column to the west (x41.45) and the mouth to
the east at x46.40, so the panel cable arrives from the east edge. The mouth
sits 1.60mm inboard of the edge. That is harmless, since the cable bottoms out
inside the housing either way, and it leaves the body fully supported. Pad 1 is
panel circuit 1, at the north end, marked by the silk dot.

The part, its land pattern and the dual-contact requirement are the same on both
revisions: [`REV-B.md`](REV-B.md#panel-socket-j4).

## Parts

The BOM as ordered is
[`thermometer-c6-bom.csv`](archive/rev-a/order-2026-07-20/thermometer-c6-bom.csv).
Parts that rev B no longer has: L2, R15, R16, JP1 to JP6, J2, J5, U6, C26, C27.
