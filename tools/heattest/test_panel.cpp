#include "HeatPanel.h"
#include "fakes.h"
#include "heattest.h"

static const HeatSchedule HOURS = {17.5f, 14, 660, 1320}, ALL_DAY = {19, 16, 0, 0};

static PiState cycle(uint8_t percent)
{
  PiState s = {};
  s.running = 1;
  s.target_c = 17.5f;
  s.cycle_start_s = 1000;
  s.percent = percent;
  s.on_s = 9 * percent;
  return s;
}

static void signs()
{
  PiState stalled = cycle(50), retrying = cycle(100);
  stalled.stalled = PI_HOLDING_ECO;
  retrying.stalled = PI_RETRYING;
  const struct
  {
    const char *name;
    PiState s;
    int64_t at;
    HeatSign want;
    RadioResult radio;
    bool reading, clock;
    const HeatSchedule &schedule;
  } rows[] = {
      {"heating", cycle(40), 1000, HEAT_SIGN_ON, RadioResult::Ok, true, true, HOURS},
      {"last second of it", cycle(40), 1359, HEAT_SIGN_ON, RadioResult::Ok, true, true, HOURS},
      {"waiting from the next", cycle(40), 1360, HEAT_SIGN_WAITING, RadioResult::Ok, true, true, HOURS},
      {"full demand, cycle over", cycle(100), 1900, HEAT_SIGN_WAITING, RadioResult::Ok, true, true, HOURS},
      {"no heat wanted", cycle(0), 1000, HEAT_SIGN_NONE, RadioResult::Ok, true, true, HOURS},
      {"no radio", cycle(40), 1000, HEAT_SIGN_FAULT, RadioResult::NoRadio, true, true, HOURS},
      {"not sent", cycle(40), 1000, HEAT_SIGN_FAULT, RadioResult::NotSent, true, true, HOURS},
      {"airtime used up", cycle(40), 1000, HEAT_SIGN_FAULT, RadioResult::DutyLimit, true, true, HOURS},
      {"a fault counts with no heat wanted", cycle(0), 1000, HEAT_SIGN_FAULT, RadioResult::NoRadio, true, true, HOURS},
      {"room not following", stalled, 1000, HEAT_SIGN_FAULT, RadioResult::Ok, true, true, HOURS},
      {"trying the target again", retrying, 1000, HEAT_SIGN_FAULT, RadioResult::Ok, true, true, HOURS},
      {"no reading", cycle(0), 1000, HEAT_SIGN_FAULT, RadioResult::Ok, false, true, HOURS},
      {"hours and no clock", cycle(40), 1000, HEAT_SIGN_FAULT, RadioResult::Ok, true, false, HOURS},
      {"no clock and no need of one", cycle(40), 1000, HEAT_SIGN_ON, RadioResult::Ok, true, false, ALL_DAY},
      {"before the first step", PiState(), 5, HEAT_SIGN_NONE, RadioResult::Ok, true, true, HOURS},
  };
  for (const auto &r : rows)
  {
    CASE(r.name);
    HeatDisplay d = heat_panel_radio(r.radio);
    heat_panel_control(d, r.s, r.schedule, r.at, r.reading, r.clock);
    CHECK(d.sign == r.want, "%d", d.sign);
    CHECK(d.enabled && d.percent == r.s.percent);
    // Each cause has its own badge.
    CHECK(d.duty_limited == (r.radio == RadioResult::DutyLimit));
    CHECK(d.radio_fault == (r.radio != RadioResult::Ok && r.radio != RadioResult::DutyLimit));
    CHECK(d.no_heat == (r.s.stalled != PI_FOLLOWS));
  }

  CASE("a radio without heating has faults, and no sign");
  const HeatDisplay d = heat_panel_radio(RadioResult::NoRadio);
  CHECK(d.radio_fault && !d.enabled && d.sign == HEAT_SIGN_NONE);
}

static void targets()
{
  CASE("the target shown is the one acted on: eco while waiting");
  const HeatTargets day = {17.5f, 14, 25, 17.5f};
  PiState s = {};
  PiController c(s, frozen_config());
  const auto shown = [&](int64_t t) {
    HeatDisplay d = {};
    heat_panel_control(d, s, HOURS, t, true, true);
    return d.target_c;
  };
  CHECK(shown(1000) == 14, "eco before the first step");
  int64_t t = 1000;
  c.step(t, {true, 12}, day);
  CHECK(shown(t) == 17.5f);
  while (s.stalled != PI_HOLDING_ECO && t < 1000 + 12 * 3600)
    c.step(t += 900, {true, 12}, day);
  CHECK(s.stalled == PI_HOLDING_ECO && shown(t) == 14, "%d %.1f", s.stalled, shown(t));
}

// The sign against what the controller asks for, over a day of cycles.
static void controller()
{
  CASE("waves exactly while the controller wants heat");
  PiState s = {};
  PiController c(s);
  Room room;
  room.temp = 17;
  int seen[4] = {};
  for (int64_t t = 1000; t < 1000 + 86400; t += 60)
  {
    const HeatRequest r = c.step(t, {true, (float)room.temp}, {19, 16, 25});
    HeatDisplay d = {};
    heat_panel_control(d, s, ALL_DAY, t, true, true);
    if (!r.no_heat)
      CHECK((d.sign == HEAT_SIGN_ON) == (r.demand == HeatDemand::On), "at %lld", (long long)t);
    CHECK((d.sign == HEAT_SIGN_NONE) == (r.idle && !r.no_heat), "at %lld: %d", (long long)t, d.sign);
    seen[d.sign]++;
    room.run(60, r.demand == HeatDemand::On);
  }
  CHECK(seen[HEAT_SIGN_ON] > 100 && seen[HEAT_SIGN_WAITING] > 100);
}

void test_panel()
{
  signs();
  targets();
  controller();
}
