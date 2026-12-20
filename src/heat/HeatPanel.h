#pragma once
#include "Display.h"
#include "HeatSchedule.h"
#include "PacketRadio.h"
#include "PiController.h"

// What the panel says about the heater, judged here so that the renderer only
// draws it. Portable.

// What is known with a radio alone.
inline HeatDisplay heat_panel_radio(RadioResult last)
{
  HeatDisplay d = {};
  d.duty_limited = last == RadioResult::DutyLimit;
  d.radio_fault = last != RadioResult::Ok && !d.duty_limited;
  return d;
}

// The rest, but for the charts and the log. `clock_s` is the controller's clock.
inline void heat_panel_control(HeatDisplay &d, const PiState &s, const HeatSchedule &schedule, int64_t clock_s,
                               bool reading_ok, bool clock_set)
{
  d.enabled = true;
  d.percent = s.percent;
  d.no_heat = s.stalled != PI_FOLLOWS;
  d.target_c = s.running ? s.target_c : schedule.eco_c;
  if (s.stalled == PI_HOLDING_ECO && schedule.eco_c < d.target_c)
    d.target_c = schedule.eco_c;

  // The room is not heated as asked: without a reading the heat stops, and without
  // a clock a schedule with hours stays at eco.
  const bool held_at_eco = !clock_set && heat_schedule_has_hours(schedule);
  if (d.radio_fault || d.duty_limited || d.no_heat || !reading_ok || held_at_eco)
    d.sign = HEAT_SIGN_FAULT;
  else if (!s.percent)
    d.sign = HEAT_SIGN_NONE;
  else
    d.sign = clock_s < s.cycle_start_s + s.on_s ? HEAT_SIGN_ON : HEAT_SIGN_WAITING;
}
