# thermometer-c6

A battery-powered e-paper thermometer on a single small board. It wakes, reads
the temperature, redraws the panel when the reading has moved, and goes back to
a sleep current under 20µA.

![Rev A board with a GDEM0154I61 panel and its battery](../../docs/photos/revA-GDEM0154I61.jpg)

Rev A is built and in service. Rev B adds a radio and buttons; it is routed and
not yet ordered. **The KiCad files on master are rev B.** If you have a board in
your hands, it is a rev A: start at [`REV-A.md`](REV-A.md).

## At a glance

| | |
|---|---|
| Processor | ESP32-C6-MINI-1, WiFi for clock sync |
| Sensor | Bosch BMP581, read by the low-power core while the main CPU sleeps |
| Display | 24-pin SPI e-paper panels; deployed with the 920×680 GDEH0576T81 |
| Power | single LiPo cell on a JST-PH connector, charged at 100mA over USB-C |
| Sleep current, rev A | **17.30µA** at 4.2V (board 1, [2026-12-22](../../docs/notes.md#board-1--t81-cpu-at-160-mhz-against-80-2026-12-22)) |
| One redraw, rev A | 15.99mC at 4.2V (same board and date) |
| Battery life | 560 to 750 days on 400mAh (estimate, partly from August figures) |
| Cost, rev A | about €68.50 per assembled board, landed, for four ([breakdown](archive/rev-a/ordering.md#8-quote-history)) |

The boards running on battery still have the August firmware, which draws more:
19.05µA asleep and 36.77mC per redraw on board 2
([results](../../docs/notes.md#results)).

## Rev A and rev B

| | Rev A | Rev B |
|---|---|---|
| Top side | <img src="../../docs/photos/revA-render-top.png" width="269" alt="Rev A, top side render"> | <img src="../../docs/photos/revB-render-top.png" width="300" alt="Rev B, top side render"> |
| Status | in service, some measurements open | routed, not ordered |
| Size | 48×35mm, 2 layers | 53.5×32mm, 4 layers |
| 868MHz radio | no | SX1231H, for thermostat use |
| Buttons | RST, BOOT | RST, BOOT, MODE, −, + |
| Panel booster | set by [solder jumpers](REV-A.md#booster-solder-jumpers) | fixed, 0.47Ω / 10µH |
| Bench access | 11 test points, two headers | 19 labelled pads |
| Second sensor site | BMP585 | none |
| Schematic | [PDF](archive/rev-a/rev-a-schematic.pdf) | [PDF](rev-b-schematic.pdf) |
| Reference | [`REV-A.md`](REV-A.md) | [`REV-B.md`](REV-B.md) |
| What is left to do | [`BRINGUP.md`](BRINGUP.md) | [`REV-B-STATUS.md`](REV-B-STATUS.md) |

Pins and test points differ between the two. TP4 is the 3.3V supply on rev A and
a panel signal on rev B, so check the revision letter on the back silk first.

The images are KiCad renders at the same scale, not photos. The rev A boards
built have a white solder mask, and no rev B has been built.

## How it fits together

```mermaid
flowchart TB
  BAT[LiPo cell] <--> Q6[Reverse-battery FET]
  Q6 <--> VBAT[Battery rail]
  USB[USB-C] --> CHG[Charger 100mA]
  CHG --> VBAT
  VBAT --> SW[Battery / USB switch]
  USB --> SW
  SW --> LDO[3.3V LDO]
  LDO --> SENS[BMP581 sensor]
  LDO --> MCU[ESP32-C6]
  LDO --> GATE[Panel power gate]
  SENS <-->|I2C| MCU
  MCU -->|on / off| GATE
  GATE --> BOOST[Panel booster]
  BOOST --> EPD[E-paper panel]
  MCU -->|SPI| EPD
  MCU <-.->|SPI| RF[868MHz radio, rev B]
  MCU -.- BTN[3 buttons, rev B]
```

USB-C also connects straight to the ESP32-C6 for flashing and the console.

## Safety limits

- **Charge indoors only, 0–45°C.** The MCP73831 charger has no thermistor input,
  and charging LiPo below 0°C plates lithium. The back silk says so too.
- Don't leave USB permanently attached. The charger float-cycles the cell between
  ~3.95V and 4.2V indefinitely.
- **Never feed power into the 3V3 rail** (TP4 on rev A, TP10 on rev B). It
  exceeds the regulator's limits. Feed the battery connector J1 instead.
- Check the polarity of any new battery pigtail against the `+` at J1. JST and
  Adafruit conventions differ.

Firmware should also refuse to advertise "charge OK" below 0°C using the BMP58x
temperature (belt and braces; it cannot stop the charger). The charging rule is a
product decision of 2026-07-07.

## Working on the design

```
make check   # generate + ERC + netlist golden check + invariants + footprints
make pdf     # out/thermometer-c6.pdf for review
```

Don't edit the `.kicad_sch`, `.kicad_pcb` or `.kicad_dru` files: they are
generated and the next `make` overwrites them. Parts and nets are in
`generator/circuit.py`, schematic placement and wires in `generator/layout.py`,
part positions in `generator/pcb_layout.py` and copper in
`generator/pcb_routes.py`. Rev B's copper was routed by Claude in that file. To
route in the KiCad GUI, as on rev A, follow [`HAND-ROUTING.md`](HAND-ROUTING.md).

Connectivity is verified three ways: generator geometric checks (cross-net
coincidence = build error), `kicad-cli` ERC at zero tolerance, and exact netlist
matching against `circuit.py` (anonymous `~` nets matched by pin set).

## Documents

| I want to | Read |
|---|---|
| use, probe or measure a board I have | [`REV-A.md`](REV-A.md) |
| flash a board | [`REV-A.md`](REV-A.md#flashing) |
| see what is still to be measured, and where each board is | [`BRINGUP.md`](BRINGUP.md) |
| look up a rev B pin, pad or part | [`REV-B.md`](REV-B.md) |
| know what stands between rev B and an order | [`REV-B-STATUS.md`](REV-B-STATUS.md) |
| change the copper in the KiCad GUI | [`HAND-ROUTING.md`](HAND-ROUTING.md) |
| order boards from JLCPCB | [`ORDERING.md`](ORDERING.md) |
| learn to read the schematic | [`EE-PRIMER.md`](EE-PRIMER.md) |
| look up a panel or carrier, or the booster circuit | [`../datasheets/`](../datasheets/README.md) |
| find power figures, or how they were measured | [`docs/notes.md`](../../docs/notes.md) |
| dig into finished work: orders, reviews, routing history | [`archive/`](archive/README.md) |

## Why it is built this way

The design follows a power-measurement campaign on dev boards, logged in
[`docs/notes.md`](../../docs/notes.md).

| Decision | Measurement behind it |
|---|---|
| LDO (not buck) 3.3V rail | XIAO's SGM6029C buck: razor-sharp dropout cliff at 3.545V → 0.5–0.9A brownout storms; forces 3.70V firmware shutdown, wasting ~12–15% of pack ([notes.md 2026-07-05](../../docs/notes.md)). Rev A slept at 18.3µA at 4.2V with its panel gated ([notes.md 2026-07-29](../../docs/notes.md#budget-as-measured-2026-07-29-thermometer-c6-board-1)). The XIAO with the Seeed ePaper board slept at 21.7µA ([results table](../../docs/notes.md#results)), but that board does not gate its panel, so this is not a regulator-only comparison |
| P-FET-gated EPD booster | DESPI-C02 leaks ~534µA with panel asleep; FDN340P gate mod → ~18µA ([notes.md](../../docs/notes.md)) |
| Switched 100k/100k battery divider | Always-on 200k divider ≈ 10µA (~⅔ of the sleep floor); 1M/1M biases the C6 SAR ADC low (~300ns sample window) ([wiring.md](../../docs/wiring.md)) |
| High-side divider switch | Low-side switch leaves the sense node at VBAT through the top 100k → pin ESD diode clamps into 3V3 above ~3.7V (~5µA at 4.2V) |
| Load-sharing USB path | Without it, no-battery USB operation is limited to the 100mA charge current — an EPD refresh draws 87–138mA (1ms mean, board 2 + T81, [notes.md 2026-08-11](../../docs/notes.md#board-2--t81-battery-floor-sweep-and-the-boot-transients-2026-08-11)) |
| Reverse-battery P-FET (Q6) | JST vs Adafruit pigtail polarity is a real supply-chain trap; MCP73831 abs-max is −0.3V — one AO3401A makes it survivable |
| EPD gate soft-start (R24/C28) | EPD_PWR_EN slamming Q2 on charge-shares 10µF against the rail faster than the LDO loop — ~100µs ramp kills the brownout risk |
| VBUS sense (R22/R23 → GPIO4) | Firmware needs to know USB is present: VBAT_ADC reads the charger CV node while charging, and SoC logic must ignore it; zero draw with USB absent |
| Fixed booster values on rev B (L1 10µH, R14 0.47Ω) | The universal config showed no rail sag under LUT 235 on board 2 + T81 ([notes.md 2026-08-11](../../docs/notes.md#boost-rails-under-the-worst-case-waveform-board-2--t81-2026-08-11)); rev A's jumper-selected alternatives are deleted |
| 32.768kHz crystal | C6 on its internal RC ran 305 to 1322ppm fast, 26 s to 1.9 min a day; the three FC-135 boards measured 6 to 20ppm slow ([clock-drift.md](../../docs/clock-drift.md)) |
