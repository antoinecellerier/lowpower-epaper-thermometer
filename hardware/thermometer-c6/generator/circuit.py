"""thermometer-c6 design definition — single source of truth.

Every component, net, and no-connect on the board. generate.py renders this
into the .kicad_sch; verify/ scripts check the exported netlist against it.

Conventions:
- Diodes: KiCad Diode:* symbols use pin 1 = K (cathode), pin 2 = A (anode).
- FETs (AO3401A/AO3400A/2N7002/Si1308EDL): pin 1 = G, 2 = S, 3 = D.
- LEDs (Device:LED): pin 1 = K, 2 = A.
- ESP32-C6-MINI-1: module pin numbers (IO0=12, IO1=13, IO2=5, IO3=6, IO4=9,
  IO5=10, IO6=15, IO7=16, IO8=22, IO9=23, IO12=17, IO13=18, IO14=19, IO15=20,
  IO18..23=24..29, RXD0(GPIO17)=30, TXD0(GPIO16)=31, EN=8, 3V3=3).

LCSC C-numbers verified against JLCPCB stock 2026-07-07 unless marked
verified (all jellybean passives re-confirmed via JLCPCB API 2026-07-07).
C25744 10k stocks in and out — in stock 2026-07-20; fallback YAGEO C60490.
"""

# Board revision letter — THE single source of truth. Consumed by
# generate.py (schematic title block), pcb_layout.py (back-silk stamp line),
# pcb.py (FAB_STAMP injection target) and check_fab.py (stamp assertion), so
# cutting a new revision is this one character.
#
# Only the LETTER lives here. The commit hash and date deliberately do NOT:
# a file cannot contain the hash of the commit that contains it. They are
# injected at fab-export time into the throwaway out/fab/board/ copy via
# FAB_STAMP, from a clean tree, which is what makes "rev A 3ed40fe
# 2026-07-20" on a physical board name an exact commit. check_fab asserts the
# COMMITTED board carries no stamp, precisely to keep that guarantee.
#
# Bump only when cutting a respin, and never retroactively: the silk stamp is
# physically on boards already built, and archive/rev-*/order-*/ describes them.
REV = "B"

R0402 = "Resistor_SMD:R_0402_1005Metric"
L0402 = "Inductor_SMD:L_0402_1005Metric"
R0805 = "Resistor_SMD:R_0805_2012Metric"
C0402 = "Capacitor_SMD:C_0402_1005Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
LED0603 = "LED_SMD:LED_0603_1608Metric"
SOT23 = "Package_TO_SOT_SMD:SOT-23"
# KiCad's TestPoint_Pad_D1.5mm with the courtyard 0.2mm outside the pad
# (stock: 0.5mm), so bench pads can sit 2.0mm apart
TP = "local:TestPoint_Pad_D1.5mm_Bare"

COMPONENTS = [
    # ---- A: Battery input ----
    dict(ref="J1", lib_id="Connector_Generic:Conn_01x02", value="JST-PH-2 BAT",
         footprint="Connector_JST:JST_PH_S2B-PH-SM4-TB_1x02-1MP_P2.00mm_Horizontal",
         lcsc="C295747", zone="A: Battery input"),
    dict(ref="Q6", lib_id="Transistor_FET:AO3401A", value="AO3401A", footprint=SOT23,
         lcsc="C15127", zone="A: Battery input"),  # reverse-battery protect

    # ---- B: LDO ----
    dict(ref="U2", lib_id="local:RT9080-33", value="RT9080-33GJ5",
         footprint="Package_TO_SOT_SMD:TSOT-23-5", lcsc="C841192",
         zone="B: 3V3 LDO"),
    dict(ref="C1", lib_id="Device:C", value="10uF", footprint=C0603,
         lcsc="C19702", zone="B: 3V3 LDO"),
    dict(ref="C2", lib_id="Device:C", value="22uF/25V", footprint=C0805,
         lcsc="C45783", zone="B: 3V3 LDO"),
    dict(ref="C3", lib_id="Device:C", value="10uF", footprint=C0603,
         lcsc="C19702", zone="B: 3V3 LDO"),
    dict(ref="C4", lib_id="Device:C", value="100nF", footprint=C0402,
         lcsc="C1525", zone="B: 3V3 LDO"),

    # ---- C: USB-C + charger + load sharing ----
    dict(ref="J3", lib_id="Connector:USB_C_Receptacle_USB2.0_16P", value="USB-C",
         # local fork of the stock KiCad land: SMT row 0.170mm toward the mouth
         # (heel +0.080 -> +0.250) + NPTH 0.65 -> 0.60.
         # See archive/proofs/j3-land/.
         footprint="local:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
         lcsc="C165948", zone="C: USB-C + charger"),
    dict(ref="R1", lib_id="Device:R", value="5.1k", footprint=R0402,
         lcsc="C25905", zone="C: USB-C + charger"),
    dict(ref="R2", lib_id="Device:R", value="5.1k", footprint=R0402,
         lcsc="C25905", zone="C: USB-C + charger"),
    dict(ref="U3", lib_id="Power_Protection:USBLC6-2SC6", value="USBLC6-2SC6",
         footprint="Package_TO_SOT_SMD:SOT-23-6", lcsc="C7519",
         zone="C: USB-C + charger"),
    dict(ref="C5", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="C: USB-C + charger"),
    dict(ref="U4", lib_id="Battery_Management:MCP73831-2-OT", value="MCP73831-2",
         footprint="Package_TO_SOT_SMD:SOT-23-5", lcsc="C424093",
         zone="C: USB-C + charger"),
    dict(ref="R3", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="C: USB-C + charger"),  # PROG: 100mA
    dict(ref="C6", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="C: USB-C + charger"),
    dict(ref="C30", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="C: USB-C + charger"),  # charger VDD input cap, at U4.4
    dict(ref="R4", lib_id="Device:R", value="1k", footprint=R0402,
         lcsc="C11702", zone="C: USB-C + charger"),
    dict(ref="D1", lib_id="Device:LED", value="CHG red", footprint=LED0603,
         lcsc="C2286", zone="C: USB-C + charger"),
    dict(ref="D2", lib_id="Diode:SS14", value="SS14", footprint="Diode_SMD:D_SMA",
         lcsc="C2480", zone="C: USB-C + charger"),
    dict(ref="Q1", lib_id="Transistor_FET:AO3401A", value="AO3401A", footprint=SOT23,
         lcsc="C15127", zone="C: USB-C + charger"),
    dict(ref="R5", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="C: USB-C + charger"),  # Q1 gate pull-down: fast handover
    dict(ref="R22", lib_id="Device:R", value="100k", footprint=R0402,
         lcsc="C25741", zone="C: USB-C + charger"),  # VBUS sense top
    dict(ref="R23", lib_id="Device:R", value="100k", footprint=R0402,
         lcsc="C25741", zone="C: USB-C + charger"),  # VBUS sense bottom
    dict(ref="D7", lib_id="Device:D_Zener", value="SMF5.0A",
         footprint="Diode_SMD:D_SOD-123F", lcsc="", dnp=True,
         zone="C: USB-C + charger"),  # VBUS surge clamp, populate if hot-plug ring proves real; unidirectional TVS (zener symbol): K=pin1=VBUS, matches SOD-123F pad1=cathode band

    # ---- D: MCU ----
    # local symbol: the stock one with its NC pins made visible and passive, so
    # a net may use an NC pad as a track crossing (open inside the module,
    # datasheet v1.5 figure 8-1)
    dict(ref="U1", lib_id="local:ESP32-C6-MINI-1_NCpads", value="ESP32-C6-MINI-1-N4",
         footprint="local:ESP32-C6-MINI-1",  # body-sized courtyard for edge placement (stock keep-out courtyard spans 43x32mm)
         lcsc="C5736265", zone="D: ESP32-C6"),
    dict(ref="C7", lib_id="Device:C", value="10uF", footprint=C0603,
         lcsc="C19702", zone="D: ESP32-C6"),
    dict(ref="C8", lib_id="Device:C", value="100nF", footprint=C0402,
         lcsc="C1525", zone="D: ESP32-C6"),
    dict(ref="R6", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="D: ESP32-C6"),  # EN pull-up
    dict(ref="C9", lib_id="Device:C", value="1uF", footprint=C0402,
         lcsc="C52923", zone="D: ESP32-C6"),  # EN RC
    dict(ref="SW1", lib_id="Switch:SW_Push", value="RESET",
         footprint="local:SW_TS-1187A", lcsc="C318884", zone="D: ESP32-C6"),
    dict(ref="SW2", lib_id="Switch:SW_Push", value="BOOT",
         footprint="local:SW_TS-1187A", lcsc="C318884", zone="D: ESP32-C6"),
    dict(ref="R7", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="D: ESP32-C6"),  # GPIO9 pull-up
    dict(ref="R25", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="D: ESP32-C6"),  # GPIO8 pull-up: strap high for download boot, and the radio's NSS idle level
    dict(ref="D3", lib_id="Device:LED", value="STATUS white", footprint=LED0603,
         lcsc="C2290", zone="D: ESP32-C6"),  # basic part (green 0603 has no basic option)
    dict(ref="R8", lib_id="Device:R", value="1k", footprint=R0402,
         lcsc="C11702", zone="D: ESP32-C6"),
    # 32.768 kHz crystal (GPIO0/1 = XTAL_32K_P/N)
    dict(ref="Y1", lib_id="Device:Crystal", value="32.768kHz FC-135",
         footprint="Crystal:Crystal_SMD_3215-2Pin_3.2x1.5mm", lcsc="C32346",
         zone="D: ESP32-C6"),
    dict(ref="C10", lib_id="Device:C", value="20pF", footprint=C0402,
         lcsc="C1554", zone="D: ESP32-C6"),  # CL=12.5pF -> 2*(CL-Cstray)
    dict(ref="C11", lib_id="Device:C", value="20pF", footprint=C0402,
         lcsc="C1554", zone="D: ESP32-C6"),
    dict(ref="R9", lib_id="Device:R", value="10M", footprint=R0402,
         lcsc="", dnp=True, zone="D: ESP32-C6"),  # crystal bias, populate if startup issues

    # ---- E: BMP581 (LP I2C, sleep-time reads by LP core) ----
    dict(ref="U5", lib_id="local:BMP581", value="BMP581",
         footprint="local:Bosch_LGA-10_2x2mm", lcsc="C5362283",
         zone="E: BMP581"),
    dict(ref="R10", lib_id="Device:R", value="4.7k", footprint=R0402,
         lcsc="C25900", zone="E: BMP581"),  # SDA pull-up
    dict(ref="R11", lib_id="Device:R", value="4.7k", footprint=R0402,
         lcsc="C25900", zone="E: BMP581"),  # SCL pull-up
    dict(ref="C12", lib_id="Device:C", value="100nF", footprint=C0402,
         lcsc="C1525", zone="E: BMP581"),  # VDD
    dict(ref="C13", lib_id="Device:C", value="100nF", footprint=C0402,
         lcsc="C1525", zone="E: BMP581"),  # VDDIO

    # ---- F: EPD power gate ----
    dict(ref="Q2", lib_id="Transistor_FET:AO3401A", value="AO3401A", footprint=SOT23,
         lcsc="C15127", zone="F: EPD power gate"),
    dict(ref="R12", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="F: EPD power gate"),  # gate pull-up: default OFF
    dict(ref="R24", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="F: EPD power gate"),  # gate series: ~100us EPD_VCC ramp
    dict(ref="C28", lib_id="Device:C", value="10nF", footprint=C0402,
         lcsc="C15195", zone="F: EPD power gate"),  # gate-source, sets the ramp
    dict(ref="C14", lib_id="Device:C", value="10uF", footprint=C0603,
         lcsc="C19702", zone="F: EPD power gate"),
    dict(ref="C15", lib_id="Device:C", value="100nF", footprint=C0402,
         lcsc="C1525", zone="F: EPD power gate"),

    # ---- G: EPD booster (DESPI-C02 reference, on gated EPD_VCC) ----
    dict(ref="L1", lib_id="Device:L", value="10uH SWPA4030S",
         footprint="Inductor_SMD:L_Sunlord_SWPA4030S", lcsc="C38117",
         zone="G: EPD booster"),
    dict(ref="Q3", lib_id="local:Si1308EDL", value="Si1308EDL",
         footprint="Package_TO_SOT_SMD:SOT-323_SC-70", lcsc="C469327",
         zone="G: EPD booster"),
    dict(ref="R13", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="G: EPD booster"),  # GDR bleed
    dict(ref="R14", lib_id="Device:R", value="0.47R 1%", footprint=R0805,
         lcsc="C2930220", zone="G: EPD booster"),
    dict(ref="D4", lib_id="Diode:MBR0530", value="MBR0530",
         footprint="Diode_SMD:D_SOD-123", lcsc="C5204746", zone="G: EPD booster"),
    dict(ref="D5", lib_id="Diode:MBR0530", value="MBR0530",
         footprint="Diode_SMD:D_SOD-123", lcsc="C5204746", zone="G: EPD booster"),
    dict(ref="D6", lib_id="Diode:MBR0530", value="MBR0530",
         footprint="Diode_SMD:D_SOD-123", lcsc="C5204746", zone="G: EPD booster"),
    dict(ref="C16", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="G: EPD booster"),  # pump cap (DESPI C3)
    dict(ref="C17", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="G: EPD booster"),  # PREVGH
    dict(ref="C18", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="G: EPD booster"),  # PREVGL

    # ---- H: FPC connector + panel-side caps (DESPI C1/C2/C6..C12 roles) ----
    dict(ref="J4", lib_id="Connector_Generic:Conn_01x24", value="EPD FPC24 0.5mm",
         footprint="local:XUNPU_FPC-05FB-24PH20",
         lcsc="C2856831", zone="H: EPD FPC"),  # dual contact; land from XUNPU FPC-05FB-NPH20 drawing, cross-checked vs EasyEDA C2856831
    dict(ref="C19", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="H: EPD FPC"),  # VGL
    dict(ref="C20", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="H: EPD FPC"),  # VGH
    dict(ref="C21", lib_id="Device:C", value="1uF/50V", footprint=C0805,
         lcsc="C28323", zone="H: EPD FPC"),  # VDD
    dict(ref="C22", lib_id="Device:C", value="1uF/50V", footprint=C0805,
         lcsc="C28323", zone="H: EPD FPC"),  # VPP
    dict(ref="C23", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="H: EPD FPC"),  # VSH
    dict(ref="C24", lib_id="Device:C", value="4.7uF/50V", footprint=C0805,
         lcsc="C98192", zone="H: EPD FPC"),  # VSL
    dict(ref="C25", lib_id="Device:C", value="1uF/50V", footprint=C0805,
         lcsc="C28323", zone="H: EPD FPC"),  # VCOM
    dict(ref="R17", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="H: EPD FPC"),  # panel RST pull-up to EPD_VCC
    # Panel CS pull-up to the switched panel rail. With the rail off, firmware
    # releases EPD_CS and the pin follows the panel's own rail, so radio
    # traffic on the shared SCK/MOSI cannot select a back-fed panel controller.
    dict(ref="R32", lib_id="Device:R", value="100k", footprint=R0402,
         lcsc="C25741", zone="H: EPD FPC"),

    # ---- I: Battery sense (high-side switched divider) ----
    dict(ref="Q4", lib_id="Transistor_FET:AO3401A", value="AO3401A", footprint=SOT23,
         lcsc="C15127", zone="I: Battery sense"),
    dict(ref="Q5", lib_id="Transistor_FET:2N7002", value="2N7002", footprint=SOT23,
         lcsc="C8545", zone="I: Battery sense"),
    dict(ref="R18", lib_id="Device:R", value="100k", footprint=R0402,
         lcsc="C25741", zone="I: Battery sense"),  # P-gate pull-up to VBAT
    dict(ref="R19", lib_id="Device:R", value="100k", footprint=R0402,
         lcsc="C25741", zone="I: Battery sense"),  # VDIV_EN pull-down
    dict(ref="R20", lib_id="Device:R", value="100k 1%", footprint=R0402,
         lcsc="C25741", zone="I: Battery sense"),  # divider top
    dict(ref="R21", lib_id="Device:R", value="100k 1%", footprint=R0402,
         lcsc="C25741", zone="I: Battery sense"),  # divider bottom
    dict(ref="C29", lib_id="Device:C", value="10nF", footprint=C0402,
         lcsc="C15195", dnp=False, zone="I: Battery sense"),  # ADC reservoir, populated; enable divider ~5ms before reading (10nF 0402 X7R, JLC Basic — re-verify stock at order)

    # ---- J: Mounting holes ----
    # M2 mounting holes (NPTH, no pad) — on the schematic so the PCB stays in
    # exact schematic parity (no board-only footprints)
    dict(ref="H1", lib_id="Mechanical:MountingHole", value="M2",
         footprint="MountingHole:MountingHole_2.2mm_M2",
         lcsc="", zone="J: Mounting holes"),
    dict(ref="H2", lib_id="Mechanical:MountingHole", value="M2",
         footprint="MountingHole:MountingHole_2.2mm_M2",
         lcsc="", zone="J: Mounting holes"),

    # ---- K: Bench pads ----
    # Bare 1.5mm pads for a soldered wire or a probe tip (user decision
    # 2026-11-12). Nothing is assembled on them: no LCSC number keeps them out
    # of the BOM, the TP prefix out of the placement file. These nineteen are the
    # board's only test points; check_pcb.py and invariants.py hold the roster.
    dict(ref="TP1", lib_id="Connector:TestPoint", value="GND", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # top, between the panel gate and J4
    dict(ref="TP2", lib_id="Connector:TestPoint", value="GND", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # bottom, beside TP10
    dict(ref="TP3", lib_id="Connector:TestPoint", value="EPD_BUSY", footprint=TP,
         lcsc="", zone="K: Bench pads"),
    dict(ref="TP4", lib_id="Connector:TestPoint", value="EPD_DC", footprint=TP,
         lcsc="", zone="K: Bench pads"),
    dict(ref="TP5", lib_id="Connector:TestPoint", value="EPD_CS", footprint=TP,
         lcsc="", zone="K: Bench pads"),
    dict(ref="TP6", lib_id="Connector:TestPoint", value="EPD_SCK", footprint=TP,
         lcsc="", zone="K: Bench pads"),
    dict(ref="TP7", lib_id="Connector:TestPoint", value="EPD_MOSI", footprint=TP,
         lcsc="", zone="K: Bench pads"),
    dict(ref="TP8", lib_id="Connector:TestPoint", value="RF_MISO", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # GPIO16: radio MISO, and UART0 TXD0 (boot ROM log, console output)
    dict(ref="TP9", lib_id="Connector:TestPoint", value="RF_DIO", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # GPIO3: radio DIO0 (packet interrupt)
    dict(ref="TP10", lib_id="Connector:TestPoint", value="+3V3", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # power for an add-on; never back-feed the LDO
    dict(ref="TP11", lib_id="Connector:TestPoint", value="RF_RESET", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # radio RESET (active high, floating in use)
    dict(ref="TP12", lib_id="Connector:TestPoint", value="EPD_VCC", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # switched panel rail
    dict(ref="TP13", lib_id="Connector:TestPoint", value="EPD_RST", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # panel reset
    dict(ref="TP14", lib_id="Connector:TestPoint", value="RF_NSS", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # radio chip select (GPIO8 strap), on its B.Cu lane
    dict(ref="TP15", lib_id="Connector:TestPoint", value="RF_DIO2", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # radio DIO2 (raw data, burst in progress), no processor pin
    dict(ref="TP16", lib_id="Connector:TestPoint", value="SDA", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # LP I2C data, on U5's bus
    dict(ref="TP17", lib_id="Connector:TestPoint", value="SCL", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # LP I2C clock, on U5's bus
    dict(ref="TP18", lib_id="Connector:TestPoint", value="EPD_PWR_EN", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # GPIO17: panel supply gate (low = on), and UART0 RXD0
    dict(ref="TP19", lib_id="Connector:TestPoint", value="LED_STATUS", footprint=TP,
         lcsc="", zone="K: Bench pads"),  # GPIO15: status LED through R8

    # ---- L: 868MHz radio (optional; acova-x2d docs/integration-hardware.md, Rev B) ----
    # A bare SX1231H, the chip inside the RFM69CW module the bench work used,
    # on Semtech's +13dBm reference design (SX1231H datasheet rev 1, figure 41
    # and table 32, 868MHz column). Designators there map to ours as noted on
    # each part. NSS on GPIO8, MISO on GPIO16, SCK and MOSI shared with the
    # panel bus, DIO0 on GPIO3, DIO2 unconnected. The antenna is 86mm of
    # wire lap-soldered onto AE1, a top-side land at the board edge that the
    # wire leaves over. PA_BOOST is unused: RFIO carries both
    # directions, so there is no RF switch.
    dict(ref="U7", lib_id="RF:SX1231IMLTRT", value="SX1231HIMLTRT",
         footprint="Package_DFN_QFN:QFN-24-1EP_5x5mm_P0.65mm_EP3.25x3.25mm",
         lcsc="C3606792", zone="L: 868MHz radio"),  # 8 in stock at JLC 2026-12-16; SX1231IMLTRT C2654649 (10) is the fallback
    dict(ref="Y2", lib_id="Device:Crystal_GND24", value="32MHz 10pF",
         footprint="Crystal:Crystal_SMD_2016-4Pin_2.0x1.6mm",
         lcsc="C383840", zone="L: 868MHz radio"),  # X201632MMB4SI, 10ppm, ESR 80R (chip allows 140R); archive/proofs/y2-crystal-pads/
    dict(ref="C37", lib_id="Device:C", value="15pF", footprint=C0402,
         lcsc="C106997", zone="L: 868MHz radio"),  # ref C11: XTA foot; 15pF each side is 7.5pF plus stray against the crystal's 10pF
    dict(ref="C38", lib_id="Device:C", value="15pF", footprint=C0402,
         lcsc="C106997", zone="L: 868MHz radio"),  # ref C12: XTB foot
    dict(ref="C31", lib_id="Device:C", value="100nF", footprint=C0402,
         lcsc="C1525", zone="L: 868MHz radio"),  # ref C8: VBAT1
    dict(ref="C33", lib_id="Device:C", value="100nF", footprint=C0402,
         lcsc="C1525", zone="L: 868MHz radio"),  # ref C13: VBAT2
    dict(ref="C34", lib_id="Device:C", value="100nF", footprint=C0402,
         lcsc="C1525", zone="L: 868MHz radio"),  # ref C9: VR_ANA
    dict(ref="C35", lib_id="Device:C", value="100nF", footprint=C0402,
         lcsc="C1525", zone="L: 868MHz radio"),  # ref C10: VR_DIG
    dict(ref="C36", lib_id="Device:C", value="10nF", footprint=C0402,
         lcsc="C327025", zone="L: 868MHz radio"),  # ref C1: VR_PA, at the cold end of the PA choke
    dict(ref="C32", lib_id="Device:C", value="10uF", footprint=C0603,
         lcsc="C19702", zone="L: 868MHz radio"),  # bulk for the 45mA transmit burst, 30mm of track from the LDO
    dict(ref="L3", lib_id="Device:L", value="4.7nH", footprint=L0402,
         lcsc="C86065", zone="L: 868MHz radio"),  # ref L1: series from RFIO; LQG15HS multilayer
    dict(ref="L4", lib_id="Device:L", value="33nH", footprint=L0402,
         lcsc="C86062", zone="L: 868MHz radio"),  # ref L2: PA choke from VR_PA
    dict(ref="C39", lib_id="Device:C", value="5.6pF", footprint=C0402,
         lcsc="C505468", zone="L: 868MHz radio"),  # ref C2: shunt, C0G
    dict(ref="C40", lib_id="Device:C", value="47pF", footprint=C0402,
         lcsc="C60137", zone="L: 868MHz radio"),  # ref C3: DC block, C0G
    dict(ref="L5", lib_id="Device:L", value="6.8nH", footprint=L0402,
         lcsc="C77110", zone="L: 868MHz radio"),  # ref L3: harmonic filter, first series arm
    dict(ref="C41", lib_id="Device:C", value="8.2pF", footprint=C0402,
         lcsc="C327205", zone="L: 868MHz radio"),  # ref C5: harmonic filter, middle shunt
    dict(ref="L6", lib_id="Device:L", value="6.8nH", footprint=L0402,
         lcsc="C77110", zone="L: 868MHz radio"),  # ref L4: harmonic filter, second series arm
    dict(ref="C42", lib_id="Device:C", value="6.8pF", footprint=C0402,
         lcsc="C189470", zone="L: 868MHz radio"),  # ref C7: harmonic filter, antenna-side shunt
    dict(ref="R30", lib_id="Device:R", value="100k", footprint=R0402,
         lcsc="C25741", zone="L: 868MHz radio"),  # SCK pull-down: the shared line floats in deep sleep
    dict(ref="R31", lib_id="Device:R", value="100k", footprint=R0402,
         lcsc="C25741", zone="L: 868MHz radio"),  # MOSI pull-down
    dict(ref="AE1", lib_id="Device:Antenna", value="86mm wire",
         footprint="local:WireLand_1.5x3.0mm_Drill0.9mm",
         lcsc="", zone="L: 868MHz radio"),  # top-side edge land for the quarter-wave wire, hand-soldered; plated anchor hole at its inner end

    # ---- M: Buttons (one ADC ladder on GPIO5, wakes the chip) ----
    # A press pulls BTN from 3.3V to 0.03V (MODE), 0.30V (MINUS) or 0.60V
    # (PLUS), all under the 0.25 x VDD logic-low limit, so any button wakes
    # the chip and ADC1 channel 5 tells which.
    dict(ref="SW3", lib_id="Switch:SW_Push", value="MINUS",
         footprint="local:SW_TS-1187A", lcsc="C318884", zone="M: Buttons"),
    dict(ref="SW4", lib_id="Switch:SW_Push", value="PLUS",
         footprint="local:SW_TS-1187A", lcsc="C318884", zone="M: Buttons"),
    dict(ref="SW5", lib_id="Switch:SW_Push", value="MODE",
         footprint="local:SW_TS-1187A", lcsc="C318884", zone="M: Buttons"),
    dict(ref="R26", lib_id="Device:R", value="100k", footprint=R0402,
         lcsc="C25741", zone="M: Buttons"),  # ladder pull-up
    dict(ref="R27", lib_id="Device:R", value="10k", footprint=R0402,
         lcsc="C25744", zone="M: Buttons"),  # MINUS
    dict(ref="R28", lib_id="Device:R", value="22k", footprint=R0402,
         lcsc="C25768", zone="M: Buttons"),  # PLUS; LCSC number unverified, check at order
    dict(ref="R29", lib_id="Device:R", value="1k", footprint=R0402,
         lcsc="C11702", zone="M: Buttons"),  # MODE; 1k not 0R: bounds the current if GPIO5 is ever driven high
]

# ---------------------------------------------------------------------------

_MINI_GND_PINS = [1, 2, 11, 14] + list(range(36, 54))

NETS = {
    # power tree
    # reverse battery: body diode blocks, Vgs goes positive -> FET off
    "~BAT_IN": [("J1", 1), ("Q6", 3)],
    "VBAT": [("Q6", 2), ("U4", 3), ("C6", 1), ("Q1", 3),
             ("Q4", 2), ("R18", 1)],
    "VSYS": [("D2", 1), ("Q1", 2), ("U2", 1), ("U2", 3), ("C1", 1), ("C2", 1)],
    "+3V3": [("U2", 5), ("C3", 1), ("C4", 1),
             ("U1", 3), ("C7", 1), ("C8", 1), ("R6", 1), ("R7", 1), ("R25", 1),
             ("U7", 1), ("U7", 13), ("C31", 1), ("C32", 1), ("C33", 1),
             ("R26", 1), ("TP10", 1),
             ("U5", 1), ("U5", 10), ("U5", 5), ("U5", 6),
             ("R10", 1), ("R11", 1), ("C12", 1), ("C13", 1),
             ("Q2", 2), ("R12", 1), ("C28", 1)],
    "VBUS": [("J3", "A4"), ("J3", "B4"), ("J3", "A9"), ("J3", "B9"),
             ("U3", 5), ("U4", 4), ("C5", 1), ("C30", 1), ("R4", 1), ("D2", 2),
             ("Q1", 1), ("R5", 1), ("R22", 1), ("D7", 1)],
    "GND": ([("J1", 2),
             ("U2", 2), ("C1", 2), ("C2", 2), ("C3", 2), ("C4", 2),
             ("J3", "A1"), ("J3", "B1"), ("J3", "A12"), ("J3", "B12"), ("J3", "SH"),
             ("R1", 2), ("R2", 2), ("U3", 2), ("C5", 2), ("U4", 2), ("C6", 2),
             ("C30", 2),
             ("R3", 2), ("R5", 2),
             ("C7", 2), ("C8", 2), ("C9", 2), ("SW1", 2), ("SW2", 2),
             ("C10", 2), ("C11", 2), ("D3", 1),
             ("U5", 3), ("U5", 8), ("U5", 9), ("C12", 2), ("C13", 2),
             ("C14", 2), ("C15", 2),
             ("R13", 2), ("R14", 2), ("D5", 1),
             ("C17", 2), ("C18", 2),
             ("J4", 8), ("J4", 17),
             ("C19", 2), ("C20", 2), ("C21", 2), ("C22", 2), ("C23", 2),
             ("C24", 2), ("C25", 2),
             ("Q5", 2), ("R19", 2), ("R21", 2), ("Q6", 1), ("R23", 2),
             ("C29", 2), ("D7", 2), ("TP1", 1), ("TP2", 1),
             ("U7", 14), ("U7", 20), ("U7", 22), ("U7", 25),
             ("C31", 2), ("C32", 2), ("C33", 2), ("C34", 2), ("C35", 2),
             ("C36", 2), ("C37", 2), ("C38", 2), ("C39", 2), ("C41", 2),
             ("C42", 2), ("Y2", 2), ("Y2", 4),
             ("R30", 2), ("R31", 2), ("SW3", 2), ("SW4", 2), ("SW5", 2)]
            + [("U1", n) for n in _MINI_GND_PINS]),

    # USB
    "~USB_CC1": [("J3", "A5"), ("R1", 1)],
    "~USB_CC2": [("J3", "B5"), ("R2", 1)],
    # USBLC6 flow-through: the symbol does not join its two I/O1 (or I/O2)
    # pins, so connector side and MCU side are distinct nets that meet
    # inside the chip — mirrors the recommended flow-through PCB routing.
    "~USB_DM_CONN": [("J3", "A7"), ("J3", "B7"), ("U3", 1)],
    "~USB_DP_CONN": [("J3", "A6"), ("J3", "B6"), ("U3", 3)],
    "USB_D-": [("U3", 6), ("U1", 17)],
    "USB_D+": [("U3", 4), ("U1", 18)],

    # charger
    "CHG_STAT": [("U4", 1), ("D1", 1)],
    "~CHG_LED_A": [("R4", 2), ("D1", 2)],
    "~CHG_PROG": [("U4", 5), ("R3", 1)],

    # MCU support
    "EN": [("U1", 8), ("R6", 2), ("C9", 1), ("SW1", 1)],
    "BOOT": [("U1", 23), ("R7", 2), ("SW2", 1)],
    # GPIO8: boot strap (high for download) and the radio's chip select. R25
    # keeps the radio deselected while the processor sleeps or boots.
    "RF_NSS": [("U1", 22), ("R25", 2), ("U7", 18), ("TP14", 1)],
    "XTAL_32K_P": [("U1", 12), ("Y1", 1), ("C10", 1), ("R9", 1)],
    "XTAL_32K_N": [("U1", 13), ("Y1", 2), ("C11", 1), ("R9", 2)],
    "LED_STATUS": [("U1", 20), ("TP19", 1), ("R8", 1)],
    "~LED_A": [("R8", 2), ("D3", 2)],
    # GPIO16 (UART0 TXD0): radio MISO, which the radio drives only while
    # selected, so the boot ROM log on this pin is harmless. TP8 still gives a
    # serial adapter the ROM and console output.
    "RF_MISO": [("U1", 31), ("TP8", 1), ("U7", 16)],
    # GPIO3: the radio's DIO0 (packet interrupt), probed on TP9. GPIO3 is a
    # low-power pin, so the radio can wake the chip from deep sleep.
    "RF_DIO": [("U1", 6), ("U1", 21), ("TP9", 1), ("U7", 7)],
    # radio RESET: no processor pin is left, so it goes to a bench pad
    "RF_RESET": [("U7", 6), ("TP11", 1)],
    # radio DIO2, the data line of continuous mode: plan V3 runs packet mode
    # only, so it goes to a bench pad and no processor pin
    "RF_DIO2": [("U7", 9), ("TP15", 1)],
    # RF chain, chip to antenna: RFIO, L3, node ~RF_PA (C39 to ground, L4 up
    # to VR_PA), C40, L5, node ~RF_FLT (C41 to ground), L6, RF_ANT (C42 to
    # ground). The three nodes between RF_IO and RF_ANT are anonymous: nothing
    # outside the radio zone names them.
    "RF_IO": [("U7", 21), ("L3", 1)],
    "~RF_PA": [("L3", 2), ("L4", 1), ("C39", 1), ("C40", 1)],
    "RF_VRPA": [("U7", 24), ("L4", 2), ("C36", 1)],
    "~RF_MATCH": [("C40", 2), ("L5", 1)],
    "~RF_FLT": [("L5", 2), ("C41", 1), ("L6", 1)],
    "RF_ANT": [("L6", 2), ("C42", 1), ("AE1", 1)],
    "RF_VRANA": [("U7", 2), ("C34", 1)],
    "RF_VRDIG": [("U7", 3), ("C35", 1)],
    "RF_XTA": [("U7", 4), ("Y2", 3), ("C37", 1)],
    "RF_XTB": [("U7", 5), ("Y2", 1), ("C38", 1)],

    # buttons: one line, GPIO5 (ADC1 channel 5, deep-sleep wake-up pin)
    "BTN": [("U1", 10), ("R26", 2), ("R27", 1), ("R28", 1), ("R29", 1)],
    "~BTN_MINUS": [("SW3", 1), ("R27", 2)],
    "~BTN_PLUS": [("SW4", 1), ("R28", 2)],
    "~BTN_MODE": [("SW5", 1), ("R29", 2)],

    # sensor (LP I2C — GPIO6/7 fixed by silicon)
    "SDA": [("U1", 15), ("TP16", 1), ("U5", 4), ("R10", 2)],
    "SCL": [("U1", 16), ("TP17", 1), ("U5", 2), ("R11", 2)],

    # battery sense
    "VBAT_ADC": [("U1", 5), ("R20", 2), ("R21", 1), ("C29", 1)],
    # GPIO14: driven only while the chip is awake; R19 holds the divider off
    # in deep sleep and at reset, so this needs no low-power pin
    "VDIV_EN": [("U1", 19), ("U1", 7), ("Q5", 1), ("R19", 1)],
    "~VDIV_TOP": [("Q4", 3), ("R20", 1)],
    "~VDIV_PGATE": [("Q4", 1), ("R18", 2), ("Q5", 3)],

    # USB presence
    "VBUS_SENSE": [("U1", 9), ("R22", 2), ("R23", 1)],

    # EPD power gate, on GPIO17 (UART0 RXD0, an input at reset, so R12 holds
    # the panel off through boot)
    "EPD_PWR_EN": [("U1", 30), ("TP18", 1), ("R24", 2)],
    "~EPD_GATE": [("Q2", 1), ("R12", 2), ("C28", 2), ("R24", 1)],
    "EPD_VCC": [("Q2", 3), ("C14", 1), ("C15", 1),
                ("L1", 1), ("J4", 15), ("J4", 16), ("R17", 1), ("R32", 1),
                ("TP12", 1)],

    # EPD booster (DESPI-C02 topology)
    "EPD_SW": [("L1", 2), ("Q3", 3), ("D4", 2), ("C16", 1)],
    "EPD_GDR": [("Q3", 1), ("R13", 1), ("J4", 2)],
    "EPD_RESE": [("Q3", 2), ("J4", 3), ("R14", 1)],
    "~EPD_PUMP": [("C16", 2), ("D5", 2), ("D6", 1)],
    "EPD_PREVGH": [("D4", 1), ("C17", 1), ("J4", 21)],
    "EPD_PREVGL": [("D6", 2), ("C18", 1), ("J4", 23)],

    # EPD control (SPI pins are in the C6 SDIO strap group: they idle on weak
    # pull-ups at reset and may toggle until firmware claims them — panel is
    # unpowered then, gate defaults off via R12)
    "EPD_BUSY": [("U1", 29), ("J4", 9), ("TP3", 1)],
    "EPD_RST": [("U1", 28), ("J4", 10), ("R17", 2), ("TP13", 1)],
    "EPD_DC": [("U1", 27), ("J4", 11), ("TP4", 1)],
    "EPD_CS": [("U1", 26), ("J4", 12), ("TP5", 1), ("R32", 2)],
    # SCK and MOSI also clock the radio (plan V3); the panel is unpowered
    # between refreshes and R30/R31 hold the lines low in deep sleep
    "EPD_SCK": [("U1", 25), ("J4", 13), ("TP6", 1), ("U7", 15), ("R30", 1)],
    "EPD_MOSI": [("U1", 24), ("J4", 14), ("TP7", 1), ("U7", 17), ("R31", 1)],

    # panel-side storage caps
    "~EPD_VGL": [("J4", 4), ("C19", 1)],
    "~EPD_VGH": [("J4", 5), ("C20", 1)],
    "~EPD_VDD": [("J4", 18), ("C21", 1)],
    "~EPD_VPP": [("J4", 19), ("C22", 1)],
    "~EPD_VSH": [("J4", 20), ("C23", 1)],
    "~EPD_VSL": [("J4", 22), ("C24", 1)],
    "~EPD_VCOM": [("J4", 24), ("C25", 1)],
}

NC = [
    # MINI-1 NC pins
    ("U1", 4), ("U1", 32), ("U1", 33), ("U1", 34), ("U1", 35),
    # radio DIO1, DIO3, DIO4, DIO5: unused in packet mode. RXTX would drive an
    # RF switch and PA_BOOST a +17dBm stage; the design has neither.
    ("U7", 8), ("U7", 10), ("U7", 11), ("U7", 12), ("U7", 19), ("U7", 23),
    # BMP58x INT pins unconnected: firmware must set int_en=1, int_od=0,
    # pad_int_drv=0 per datasheet (protects against future int_en=push-pull
    # into a hard short that a grounded pad would have been)
    ("U5", 7),
    # LDO pin 4
    ("U2", 4),
    # USB SBU
    ("J3", "A8"), ("J3", "B8"),
    # FPC: pin 1 NC, pins 6/7 TSCL/TSDA (touch-panel variant only)
    ("J4", 1), ("J4", 6), ("J4", 7),
]

# Nets rendered as power symbols (everything else gets global labels)
POWER_SYMBOLS = {
    "GND": "power:GND",
    "+3V3": "power:+3V3",
    "VBUS": "power:VBUS",
}

# Power-input pins exist on nets driven only by passives -> need PWR_FLAG
# (VBAT needs none: the charger's V_BAT pin is a power output)
PWR_FLAG_NETS = {"GND", "VBUS", "VSYS"}
