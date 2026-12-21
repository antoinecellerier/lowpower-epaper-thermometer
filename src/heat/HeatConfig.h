#pragma once
// What this build was asked for, and the checks that make a bad request a
// compile error. Every heat source includes this first.
//
// USE_RADIO_SX1231    the radio is fitted. Forces it to sleep at boot even if
//                     nothing else uses it: it powers up drawing 1.25 mA.
// USE_HEATER_CONTROL  regulate a heater through it.

#include "device-config.h"

#if defined(USE_HEATER_CONTROL) && !defined(USE_RADIO_SX1231)
#error "USE_HEATER_CONTROL needs a radio: define USE_RADIO_SX1231 and its pins in the rig header"
#endif

#if defined(USE_RADIO_SX1231) && \
    !(defined(RADIO_SCK) && defined(RADIO_MOSI) && defined(RADIO_MISO) && defined(RADIO_NSS))
#error "USE_RADIO_SX1231 needs RADIO_SCK, RADIO_MOSI, RADIO_MISO and RADIO_NSS in the rig header"
#endif

#ifdef USE_HEATER_CONTROL

// Settings are compile-time for now, read only by heat_settings() in Heat.cpp.
// Moving them to NVS also moves the checks below that make a bad value a build
// error: the hours, and a real address with made-up temperatures.
// The target is HEAT_COMFORT_C from HEAT_COMFORT_START to HEAT_COMFORT_END, in
// minutes after local midnight, and HEAT_ECO_C the rest of the day. The same
// start and end, as here, mean comfort all day.
#ifndef HEAT_COMFORT_C
#define HEAT_COMFORT_C 19.0f
#endif
#ifndef HEAT_COMFORT_START
#define HEAT_COMFORT_START 0
#endif
#ifndef HEAT_COMFORT_END
#define HEAT_COMFORT_END 0
#endif
#ifndef HEAT_ECO_C
#define HEAT_ECO_C 16.0f
#endif
#ifndef HEAT_MAX_C
#define HEAT_MAX_C 25.0f
#endif

// The made-up address no heater answers to. A real one goes in
// local-secrets.h only: the link has no authentication, so a house code in git
// hands the heaters to whoever reads it.
#include "X2dFrame.h" // HEAT_X2D_TEST_HOUSE
#if defined(HEAT_X2D_HOUSE) != defined(HEAT_X2D_SRC)
#error "HEAT_X2D_HOUSE and HEAT_X2D_SRC go together: an address takes both"
#endif
#ifndef HEAT_X2D_HOUSE
#define HEAT_X2D_HOUSE HEAT_X2D_TEST_HOUSE
#endif
#ifndef HEAT_X2D_SRC
#define HEAT_X2D_SRC 0x00
#endif

// Transmit power. The radio layer caps it at 10 dBm whatever is asked here.
// acova-sdr: a real heater decoded single orders at -2 dBm, not at -4
// (docs/integration-battery.md there). The setting is not the power on air: it
// jumps 9 dB between -3 and -2, so -4 is 10 dB below -2 and -2 is 9 dB below 10
// (docs/transmitter.md there). An order costs the radio 1.71 mC at -2
// dBm and 3.0 mC at 10 (docs/heater-control-validation.md, 2026-12-21).
#ifndef HEAT_X2D_POWER_DBM
#define HEAT_X2D_POWER_DBM -2
#endif
#if HEAT_X2D_POWER_DBM < -18 || HEAT_X2D_POWER_DBM > 10
#error "HEAT_X2D_POWER_DBM is -18 to 10 dBm"
#endif

#if HEAT_COMFORT_START < 0 || HEAT_COMFORT_START >= 1440 || HEAT_COMFORT_END < 0 || HEAT_COMFORT_END >= 1440
#error "HEAT_COMFORT_START and HEAT_COMFORT_END are minutes after midnight, 0 to 1439"
#endif

// A fabricated temperature must never drive a real heater.
#if (defined(MOCK_DISPLAY_DATA) || defined(USE_DUMMY_SENSOR)) && HEAT_X2D_HOUSE != HEAT_X2D_TEST_HOUSE
#error "mock or dummy temperatures with a real heater address"
#endif

#endif // USE_HEATER_CONTROL
