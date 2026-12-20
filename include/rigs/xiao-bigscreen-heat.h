#pragma once
// xiao-bigscreen with an RFM69CW radio on its spare pins, controlling a heater.
// Same board, panel and sensor: see xiao-bigscreen.h. Wiring: docs/wiring.md.
// envs: seeed_xiao_esp32c6_heat_{debug,release}
//
// Spelled out rather than including xiao-bigscreen.h: pre_build.py and
// upload_gate.py find the panel by reading this file's own text.

#define USE_576_T81
#define USE_BMP58x

// DESPI-C02: ungated the panel is dark permanently and the floor collapses.
#define EPD_POWER_GATE

#define USE_RADIO_SX1231
#define RADIO_SCK  19 // D8, shared with the panel
#define RADIO_MOSI 18 // D10, shared with the panel
#define RADIO_MISO 23 // D5
#define RADIO_NSS  22 // D4, 100k pull-up to 3V3

#define USE_HEATER_CONTROL

// Per room, with its address in local-secrets.h under the same flag:
// PLATFORMIO_BUILD_SRC_FLAGS="-DUSE_HEATER_CONTROL_ROOM_B"
#ifdef USE_HEATER_CONTROL_ROOM_B
#define HEAT_COMFORT_C 17.5f
#define HEAT_ECO_C 14.0f
#define HEAT_COMFORT_START (11 * 60)
#define HEAT_COMFORT_END (22 * 60)
#endif

#if !defined(IS_ULP_COCPU)
#if !defined(ARDUINO_XIAO_ESP32C6)
#error "rig 'xiao-bigscreen-heat' needs a seeed_xiao_esp32c6_* env (IDF_TARGET=esp32c6)"
#endif
#if defined(SEEED_XIAO_EPD_BOARD)
#error "rig 'xiao-bigscreen-heat' is on a DESPI-C02, not the Seeed ePaper shield"
#endif
#if defined(THERMOMETER_C6_BOARD)
#error "rig 'xiao-bigscreen-heat' is a stock XIAO, not the custom thermometer-c6 board"
#endif
#endif
