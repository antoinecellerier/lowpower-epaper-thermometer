#include "HeatSchedule.h"
#include "heattest.h"
#include <initializer_list>

void test_schedule()
{
  const HeatSchedule day = {17.5f, 14, 11 * 60, 22 * 60}, night = {20, 15, 22 * 60, 6 * 60}, always = {19, 16, 0, 0};
  const struct
  {
    const char *name;
    const HeatSchedule &s;
    int32_t at;
    bool comfort;
    int32_t wait;
  } rows[] = {
      {"midnight", day, 0, false, 11 * 3600},
      {"a second before", day, 11 * 3600 - 1, false, 1},
      {"at the start", day, 11 * 3600, true, 11 * 3600},
      {"last second", day, 22 * 3600 - 1, true, 1},
      {"at the end", day, 22 * 3600, false, 13 * 3600},
      {"over midnight, evening", night, 23 * 3600, true, 7 * 3600},
      {"over midnight, morning", night, 5 * 3600, true, 3600},
      {"over midnight, day", night, 12 * 3600, false, 10 * 3600},
      {"no schedule", always, 5 * 3600, true, 86400},
      {"no schedule, no clock", always, HEAT_NO_CLOCK, true, 86400},
      {"no clock: eco", day, HEAT_NO_CLOCK, false, 86400},
  };
  for (const auto &r : rows)
  {
    CASE(r.name);
    CHECK(heat_schedule_comfort(r.s, r.at) == r.comfort);
    CHECK(heat_schedule_target(r.s, r.at) == (r.comfort ? r.s.comfort_c : r.s.eco_c));
    CHECK(heat_schedule_wait_s(r.s, r.at) == r.wait, "%d", (int)heat_schedule_wait_s(r.s, r.at));
  }
  CASE("the wait always ends on a change");
  for (int32_t t = 0; t < 86400; t += 61)
    for (const HeatSchedule *s : {&day, &night})
    {
      const int32_t w = heat_schedule_wait_s(*s, t);
      CHECK(w > 0 && w <= 86400);
      CHECK(heat_schedule_comfort(*s, (t + w) % 86400) != heat_schedule_comfort(*s, t));
      CHECK(heat_schedule_comfort(*s, (t + w - 1) % 86400) == heat_schedule_comfort(*s, t));
    }
}
