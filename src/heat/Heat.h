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
// Deep sleep lets go of every pin not held, and the radio's SCK and MOSI inputs,
// undriven, draw it over 100 uA where it sleeps at 0.2 uA (2026-12-21). Hold them
// low as the last thing before esp_deep_sleep_start(); release them first thing
// at boot, before the panel or the radio uses the bus.
void heat_radio_pins_hold();
void heat_radio_pins_release();
// Whether the processor may light-sleep while a burst is on air. Off while a USB
// host is attached, as for the panel's busy wait: light sleep gates the USB PHY.
void heat_allow_light_sleep(bool allowed);
#endif

#ifdef USE_HEATER_CONTROL
struct HeatInputs {
  bool reading_ok;
  float temp_c;
  int32_t second_of_day; // local time, or HEAT_NO_CLOCK
  int64_t wall_ms;       // 0: the clock is not set
  uint8_t wake_cause;    // a WakeCode
  uint32_t refreshes;    // of the screen, ever
};

// One control step, sending at most one burst. Must not run during a panel
// refresh: the radio may share the panel's bus.
void heat_step(const HeatInputs &in);
// Sends a last "off" unless the receiver has it. For a device going off for good:
// otherwise the heater runs on until its own timeout.
void heat_shutdown();
// Whether the coprocessor has stopped sampling, so that its last reading must not
// be used. `samples`: its good ones since the last call.
bool heat_sampling_stopped(uint32_t samples);
// For the log: a boot that is not a deep-sleep wake, as early as possible; the
// end of a wake; a chip that gave an identity no known sensor has.
void heat_log_restart(uint8_t reset_reason, uint8_t crash_stage, uint32_t crash_address);
void heat_wake_done();
void heat_log_sensor_id(uint8_t id);
// Shortens a sleep so that the next cycle edge or burst is not missed.
uint64_t heat_limit_sleep_us(uint64_t sleep_us);
#endif

#ifdef USE_RADIO_SX1231
// For a redraw only, after the wake's heat_step(): reads the charts back from the
// heating log.
HeatDisplay heat_read_display(time_t now);
#endif
