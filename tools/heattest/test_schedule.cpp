#include "HeatLoop.h"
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
    const HeatTargets t = heat_targets(r.s, 25, r.at);
    CHECK(t.target_c == heat_schedule_target(r.s, r.at) && t.eco_c == r.s.eco_c && t.max_c == 25);
    CHECK(t.top_c == (r.s.comfort_c > r.s.eco_c ? r.s.comfort_c : r.s.eco_c));
  }
  CASE("the higher target is the top, whichever it is");
  CHECK(heat_targets({12, 15, 0, 0}, 25, 0).top_c == 15);

  CASE("the next step: the earlier of the loop's edge and a change of target");
  HeatStep step = {};
  step.next_s = 1000 + 600;
  CHECK(heat_next_s(step, 1000, day, 11 * 3600 - 60) == 1000 + 60, "the target changes first");
  CHECK(heat_next_s(step, 1000, day, 12 * 3600) == 1000 + 600, "the loop first");
  step.next_s = HEAT_NEVER;
  CHECK(heat_next_s(step, 1000, always, HEAT_NO_CLOCK) == 1000 + 86400, "nothing due: a day");
  CASE("a second late, never early, never none");
  CHECK(heat_wait_s(1600, 1000) == 601);
  CHECK(heat_wait_s(1000, 1000) == 1 && heat_wait_s(900, 1000) == 1);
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
