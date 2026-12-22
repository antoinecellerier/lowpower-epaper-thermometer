#pragma once

#include "device-config.h"
#include <stdint.h>

// Battery thresholds (mV): the low battery warning, and the shutdown.
#if defined(THERMOMETER_C6_BOARD)
// RT9080 LDO tree, measured on board 1 (docs/notes.md 2026-07-30): total
// droop at the ~425mA refresh peak is ~300mV (BOD probe), the fresh-boot
// cliff 3317-3320mV, the sleep-floor knee 3.34V. At 3500mV the rail still
// holds ~3.2V through the peak on a stiff source; the ~200mV over the C6's
// 3.0V spec floor is what cold dropout and real-cell ESR spend from, and
// the shutdown itself is a render + persist that must complete. Hold the
// conservative end until the cold and real-cell BOD-probe runs report;
// they decide between here and 3450 (~5-8% more pack, OCV estimate).
const uint32_t low_battery_mv = 3550;
const uint32_t no_battery_mv = 3500;
#elif defined(ARDUINO_XIAO_ESP32C6)
// The XIAO's 3V3 rail is a pure buck (SGM6029C): at VBAT ≤3.6V it enters a
// bootstrap-starvation sag band (rail sags ~VTH below VIN; wakes collapse it
// into 0.5-0.9A brownout-restart storms; 30Hz sawtooth at 3.3V). Fine sweep
// 2026-07-05 (docs/notes.md): 3.7V is the lowest verified-healthy point,
// 3.6V is already inside the sag band — so shut down at the electrical
// cliff, not the battery's own limit (~12-15% SoC abandoned per OCV curve).
const uint32_t low_battery_mv = 3800;
const uint32_t no_battery_mv = 3700;
#else
// https://dlnmh9ip6v2uc.cloudfront.net/datasheets/Prototyping/TP4056.pdf
// https://www.best-microcontroller-projects.com/tp4056.html
const uint32_t low_battery_mv = 3200;
const uint32_t no_battery_mv = 3000; // Controller stops delivering current at 2.9V
#endif
