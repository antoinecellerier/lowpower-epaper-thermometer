#pragma once
// Device side of heater control: the only heat header the firmware includes.
// Everything is behind the rig flags, see HeatConfig.h.

#include "Display.h"
#include "HeatConfig.h"
#include "HeatSchedule.h"

#ifdef USE_RADIO_SX1231
// Puts the radio to sleep. Call on every boot that is not a deep-sleep wake,
// before anything that can fail: it powers up drawing 1.25 mA (datasheet), and a
// crash may have left it transmitting.
void heat_radio_boot_guard();
#endif

#ifdef USE_HEATER_CONTROL
// One control step, sending at most one burst. Must not run during a panel
// refresh: the radio may share the panel's bus.
// `second_of_day`: local time, or HEAT_NO_CLOCK.
void heat_step(bool reading_ok, float temp_c, int32_t second_of_day);
// Sends a last "off" unless the receiver has it. For a device going off for good:
// otherwise the heater runs on until its own timeout.
void heat_shutdown();
// Whether the coprocessor has stopped sampling, so that its last reading must not
// be used. `samples`: its good ones since the last call.
bool heat_sampling_stopped(uint32_t samples);
// Shortens a sleep so that the next cycle edge or burst is not missed.
uint64_t heat_limit_sleep_us(uint64_t sleep_us);
#endif

#ifdef USE_RADIO_SX1231
void heat_fill_display(HeatDisplay *out);
#endif
