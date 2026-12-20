#include "HeatConfig.h"
#ifdef USE_HEATER_CONTROL

#include "PiController.h"
#include <math.h>

static float clamp01(float v) { return v < 0 ? 0 : (v > 1 ? 1 : v); }

void PiController::begin_cycle(int64_t now_s, const HeatReading &reading, const HeatTargets &targets)
{
  // Time to credit the integral with. Never more than a cycle: after a long
  // gap the error in between is unknown.
  int64_t elapsed = 0;
  if (_s.running && !_s.cancelled)
    elapsed = now_s - _s.cycle_start_s;
  if (elapsed > _c.cycle_s)
    elapsed = _c.cycle_s;

  if (_s.full)
    _s.full_total_s += (uint32_t)elapsed;

  _s.running = 1;
  _s.cancelled = 0;
  _s.cycle_start_s = now_s;
  _s.target_c = targets.target_c;
  _s.on_s = 0;
  _s.percent = 0;
  if (!reading.ok)
    return;

  // At the target nothing is left to limit. Only the highest one proves that the
  // heat arrives: a room can be above eco with the heater off.
  if (reading.temp_c >= targets.target_c)
  {
    if (reading.temp_c >= targets.top_c)
      _s.stalled = PI_FOLLOWS;
    else if (_s.stalled == PI_HOLDING_ECO)
      _s.stalled = PI_RETRYING;
    _s.full = 0;
    _s.full_total_s = 0;
    _s.whole_wait = 0;
  }
  const bool spent = _s.full_total_s >= _c.max_total_s;
  if (_s.stalled == PI_HOLDING_ECO)
  {
    const bool cooled = !_s.whole_wait && reading.temp_c <= _s.held_from_c - _c.cooled_c;
    if (cooled || now_s - _s.held_since_s >= (int64_t)_c.retry_s)
    {
      if (_s.whole_wait)
        _s.full_total_s = 0;
      _s.stalled = PI_RETRYING;
      _s.full = 0; // a whole new allowance
    }
  }
  else if (!spent && _s.full && reading.temp_c >= _s.full_from_c + _c.progress_c)
  {
    _s.full_since_s = now_s;
    _s.full_from_c = reading.temp_c;
  }
  else if (spent || (_s.full && now_s - _s.full_since_s >= (int64_t)_c.max_full_s))
  {
    _s.whole_wait = spent;
    _s.stalled = PI_HOLDING_ECO;
    _s.held_since_s = now_s;
    _s.held_from_c = reading.temp_c;
  }

  const float target = _s.stalled == PI_HOLDING_ECO ? fminf(targets.eco_c, targets.target_c) : targets.target_c;
  const float limit = _s.stalled == PI_HOLDING_ECO ? _c.eco_percent / 100.0f : 1.0f;
  const float error = target - reading.temp_c;
  const float p = error / _c.band_c;
  float u = p + _s.integral;
  if (u > 0 && u < limit) // frozen at either limit, so it cannot wind up
  {
    _s.integral = clamp01(_s.integral + p * (float)elapsed / _c.integral_s);
    u = p + _s.integral;
  }

  const int percent = (int)lroundf(fminf(clamp01(u), limit) * 100);
  int on_s = percent * _c.cycle_s / 100;
  // Pulses too short for the relay go to the nearer of none and the minimum;
  // the integral makes up the difference over the next cycles.
  if (on_s < _c.min_on_s)
    on_s = on_s * 2 < _c.min_on_s ? 0 : _c.min_on_s;
  const int off_s = _c.cycle_s - on_s;
  if (off_s < _c.min_off_s)
    on_s = off_s * 2 < _c.min_off_s ? _c.cycle_s : _c.cycle_s - _c.min_off_s;

  _s.on_s = (uint16_t)on_s;
  _s.percent = (uint8_t)(on_s * 100 / _c.cycle_s);

  if (on_s * 100 < _c.full_percent * _c.cycle_s)
    _s.full = 0;
  else if (!_s.full)
  {
    _s.full = 1;
    _s.full_since_s = now_s;
    _s.full_from_c = reading.temp_c;
  }
}

HeatRequest PiController::step(int64_t now_s, const HeatReading &reading, const HeatTargets &targets)
{
  if (_s.running && now_s < _s.cycle_start_s)
  {
    // The clock restarted. The cycle's position is lost; how long full demand or
    // the wait at eco has lasted is kept as a duration, or a reset would restart
    // those limits.
    _s.full_since_s = now_s - (_s.cycle_start_s - _s.full_since_s);
    _s.held_since_s = now_s - (_s.cycle_start_s - _s.held_since_s);
    _s.running = 0;
  }
  if (_s.running && fabsf(targets.target_c - _s.target_c) > 0.01f)
  {
    // Tried at once, but what was counted stays: a schedule changes the target
    // twice a day.
    if (_s.stalled == PI_HOLDING_ECO && !_s.whole_wait)
      _s.stalled = PI_RETRYING;
    _s.full = 0;
    _s.cancelled = 1; // a partial cycle toward another target
    begin_cycle(now_s, reading, targets);
  }
  else if (!_s.running || now_s - _s.cycle_start_s >= _c.cycle_s)
    begin_cycle(now_s, reading, targets);

  // Checked on every step, not only at the decision: these cannot wait for the
  // cycle to end. Heat stays off until the next one, so a reading that flaps
  // cannot make the relay follow it.
  if (!reading.ok || reading.temp_c >= targets.max_c)
  {
    _s.on_s = 0;
    _s.percent = 0;
    _s.cancelled = 1;
    _s.full = 0;
  }

  HeatRequest r;
  const bool on = now_s < _s.cycle_start_s + _s.on_s;
  r.demand = on ? HeatDemand::On : HeatDemand::Off;
  r.idle = _s.on_s == 0;
  r.percent = _s.percent;
  r.no_heat = _s.stalled != PI_FOLLOWS;
  r.next_s = _s.cycle_start_s + (on ? _s.on_s : _c.cycle_s);
  return r;
}

#endif // USE_HEATER_CONTROL
