#pragma once
#include "HeatController.h"

// Time-proportioned PI: one decision per cycle, heat on from the start of the
// cycle for a whole percentage of it.
struct PiConfig {
  // Cycle and limits are the thermostat's being replaced (confirmed in the
  // acova-sdr captures). Band and integral time are guesses to tune on a heater.
  uint16_t cycle_s = 900;
  uint16_t min_on_s = 153;
  uint16_t min_off_s = 99;
  float band_c = 1.5f;
  uint16_t integral_s = 3600;
  uint8_t full_percent = 80;      // counts as full demand from here up
  uint32_t max_full_s = 6 * 3600; // without gaining progress_c
  float progress_c = 0.5f;
  uint32_t max_total_s = 24 * 3600; // since the target was last reached, whatever the room does
  uint32_t retry_s = 6 * 3600; // at eco after that, before trying the target again
  float cooled_c = 0.5f;       // or as soon as the room has lost this: the heat was arriving
  uint8_t eco_percent = 50;    // the most it heats meanwhile: the reading itself is in doubt
};

// Every setting by name, for the log and the replay. The log numbers them by their
// place here, and tools/heatlog.py's PI_SETTINGS lists the same names in the same
// order: a new one goes at the end of both. The log holds each as a float, exact up
// to 2^24.
template <class Config, class Visit> void pi_config_fields(Config &c, Visit visit)
{
  visit("cycle_s", c.cycle_s);
  visit("min_on_s", c.min_on_s);
  visit("min_off_s", c.min_off_s);
  visit("band_c", c.band_c);
  visit("integral_s", c.integral_s);
  visit("full_percent", c.full_percent);
  visit("max_full_s", c.max_full_s);
  visit("progress_c", c.progress_c);
  visit("max_total_s", c.max_total_s);
  visit("retry_s", c.retry_s);
  visit("cooled_c", c.cooled_c);
  visit("eco_percent", c.eco_percent);
}

// Whether the room follows the target.
enum : uint8_t {
  PI_FOLLOWS = 0,
  PI_HOLDING_ECO = 1, // full demand ran out of time
  PI_RETRYING = 2,    // at the target again, not reached yet
};

// All-zero is a valid clean state.
struct PiState {
  int64_t cycle_start_s;
  int64_t held_since_s;
  float integral; // 0..1, the on-fraction that holds the room at target
  float target_c; // what the running cycle was computed for
  float held_c;   // what it aims at: target_c, or eco while holding it
  float full_from_c; // the reading when full_s began to count
  float held_from_c; // the reading when the wait at eco began
  uint32_t full_total_s; // at full demand since the target was last reached
  uint32_t full_s;       // of it, without a lesser cycle or progress_c in between
  uint16_t on_s;
  uint8_t percent;
  uint8_t running;
  uint8_t cancelled; // the cycle was cut short; its time is not integrated
  uint8_t full;      // the running cycle counts as full demand, and is not counted yet
  uint8_t stalled;   // PI_FOLLOWS, PI_HOLDING_ECO or PI_RETRYING
  uint8_t whole_wait; // this wait at eco runs its full time
  // No padding: the block is checksummed.
};

// Read by the controller and by the panel, which reads the state directly.
// Whether the running cycle has the heat on at `now_s`.
inline bool pi_on(const PiState &s, int64_t now_s) { return now_s < s.cycle_start_s + s.on_s; }
// Whether the room has stopped following the target: `! NOHEAT`.
inline bool pi_no_heat(const PiState &s) { return s.stalled != PI_FOLLOWS; }

class PiController : public HeatController
{
public:
  explicit PiController(PiState &state, const PiConfig &config = PiConfig())
      : _s(state), _c(config) {}

  HeatRequest step(int64_t now_s, const HeatReading &reading, const HeatTargets &targets) override;

private:
  void count_full(int64_t now_s);
  void begin_cycle(int64_t now_s, const HeatReading &reading, const HeatTargets &targets);
  void hold(const HeatTargets &targets);
  void update_limits(int64_t now_s, const HeatReading &reading, const HeatTargets &targets);
  int on_time(int64_t elapsed, const HeatReading &reading);

  PiState &_s;
  const PiConfig _c;
};
