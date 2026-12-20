#pragma once
#include "HeatController.h"
#include <stdint.h>

// Two targets a day. Portable: the caller turns its clock into local seconds
// since midnight, or HEAT_NO_CLOCK.

#define HEAT_NO_CLOCK -1

struct HeatSchedule {
  float comfort_c;
  float eco_c;
  uint16_t start_min; // comfort from here, in local minutes since midnight
  uint16_t end_min;   // to here; before start_min it runs over midnight, equal is all day
};

// Without hours the target is comfort all day, clock or not.
inline bool heat_schedule_has_hours(const HeatSchedule &s) { return s.start_min != s.end_min; }

inline bool heat_schedule_comfort(const HeatSchedule &s, int32_t second_of_day)
{
  if (!heat_schedule_has_hours(s))
    return true;
  if (second_of_day < 0)
    return false; // without a clock, the lower target
  const int32_t start = s.start_min * 60, end = s.end_min * 60;
  return start < end ? second_of_day >= start && second_of_day < end
                     : second_of_day >= start || second_of_day < end;
}

inline float heat_schedule_target(const HeatSchedule &s, int32_t second_of_day)
{
  return heat_schedule_comfort(s, second_of_day) ? s.comfort_c : s.eco_c;
}

// Seconds until the target changes next, for the wake. A change of summer time
// makes it an hour wrong once; the wakes in between correct it.
// What the controller is given at this time of day. The highest target proves that
// the heat arrives (HeatTargets::top_c).
inline HeatTargets heat_targets(const HeatSchedule &s, float max_c, int32_t second_of_day)
{
  return {heat_schedule_target(s, second_of_day), s.eco_c, max_c, s.comfort_c > s.eco_c ? s.comfort_c : s.eco_c};
}

inline int32_t heat_schedule_wait_s(const HeatSchedule &s, int32_t second_of_day)
{
  const int32_t day = 86400;
  if (!heat_schedule_has_hours(s) || second_of_day < 0)
    return day;
  int32_t wait = (heat_schedule_comfort(s, second_of_day) ? s.end_min : s.start_min) * 60 - second_of_day;
  return wait <= 0 ? wait + day : wait;
}
