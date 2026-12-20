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

// Settings are compile-time for now; heat_settings() is the only reader, so
// moving them to NVS touches nothing else.
#ifndef HEAT_TARGET_C
#define HEAT_TARGET_C 19.0f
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
#define HEAT_X2D_TEST_HOUSE 0x1234
#if defined(HEAT_X2D_HOUSE) != defined(HEAT_X2D_SRC)
#error "HEAT_X2D_HOUSE and HEAT_X2D_SRC go together: an address takes both"
#endif
#ifndef HEAT_X2D_HOUSE
#define HEAT_X2D_HOUSE HEAT_X2D_TEST_HOUSE
#endif
#ifndef HEAT_X2D_SRC
#define HEAT_X2D_SRC 0x00
#endif

// A fabricated temperature must never drive a real heater.
#if (defined(MOCK_DISPLAY_DATA) || defined(USE_DUMMY_SENSOR)) && HEAT_X2D_HOUSE != HEAT_X2D_TEST_HOUSE
#error "mock or dummy temperatures with a real heater address"
#endif

#endif // USE_HEATER_CONTROL
