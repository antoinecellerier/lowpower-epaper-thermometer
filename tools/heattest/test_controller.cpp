#include "PiController.h"
#include "fakes.h"
#include "heattest.h"

static const HeatTargets T19 = {19, 16, 25};

namespace {
// Runs a controller minute by minute against a constant reading.
struct Rig {
  PiState state = {};
  PiController pi{state, frozen_config()};
  int64_t now = 1000;
  HeatRequest step(float temp, const HeatTargets &t = T19) { return pi.step(now, {true, temp}, t); }
  HeatRequest at(int64_t when, float temp, const HeatTargets &t = T19)
  {
    now = when;
    return step(temp, t);
  }
};
} // namespace

static void scenarios()
{
  // First decision from a clean state: proportional only, band 1.5 C.
  const struct
  {
    const char *name;
    float temp;
    int on_s;
    int percent;
  } first[] = {
      {"at target", 19.0f, 0, 0},
      {"above target", 20.5f, 0, 0},
      {"half the band below", 18.25f, 450, 50},
      {"a full band below", 17.5f, 900, 100},
      {"far below", 10.0f, 900, 100},
      {"a third: whole percent", 18.5f, 297, 33},
      {"under half the minimum pulse: none", 18.9f, 0, 0},      // 7 %, 63 s
      {"over half the minimum pulse: the minimum", 18.85f, 153, 17}, // 10 %, 90 s
      {"gap over half the minimum: the minimum", 17.6f, 801, 89},    // 93 %, 63 s off
      {"gap under half the minimum: full", 17.55f, 900, 100},        // 97 %, 27 s off
  };
  for (const auto &c : first)
  {
    CASE(c.name);
    Rig r;
    const HeatRequest q = r.step(c.temp);
    CHECK(r.state.on_s == c.on_s, "%d", r.state.on_s);
    CHECK(q.percent == c.percent, "%d", q.percent);
    CHECK((q.demand == HeatDemand::On) == (c.on_s > 0));
    CHECK(q.idle == (c.on_s == 0));
    CHECK(q.next_s == 1000 + (c.on_s && c.on_s < 900 ? c.on_s : 900), "%lld", (long long)q.next_s);
  }

  {
    CASE("one cycle: on, off at the time, on again");
    Rig r;
    CHECK(r.at(1000, 18.25f).demand == HeatDemand::On);
    CHECK(r.at(1449, 18.25f).demand == HeatDemand::On);
    const HeatRequest off = r.at(1450, 18.25f);
    CHECK(off.demand == HeatDemand::Off && !off.idle && off.next_s == 1900);
    CHECK(r.at(1899, 18.25f).demand == HeatDemand::Off);
    CHECK(r.at(1900, 18.25f).demand == HeatDemand::On);
  }
  {
    CASE("saturated: no edge at the cycle boundary");
    Rig cold, warm;
    for (int64_t t = 1000; t < 1000 + 4 * 3600; t += 30)
    {
      CHECK(cold.at(t, 15).demand == HeatDemand::On);
      CHECK(warm.at(t, 21).demand == HeatDemand::Off);
    }
  }
  {
    CASE("a reading inside the cycle changes nothing");
    Rig r;
    r.at(1000, 18.25f);
    const HeatRequest q = r.at(1200, 17.0f);
    CHECK(q.percent == 50 && q.next_s == 1450);
    const HeatRequest again = r.at(1200, 17.0f);
    CHECK(again.demand == q.demand && again.next_s == q.next_s && again.percent == q.percent);
  }
}

static void integral()
{
  {
    CASE("integral grows below target and shrinks above");
    Rig r;
    r.at(1000, 18.5f);
    r.at(1900, 18.5f);
    // A third of the band for a quarter of the integral time.
    CHECK(fabsf(r.state.integral - 0.0833f) < 0.001f, "%f", r.state.integral);
    const float before = r.state.integral;
    r.at(2800, 19.05f);
    CHECK(r.state.integral < before && r.state.integral > 0);
  }
  {
    CASE("frozen at full demand: no wind-up over hours");
    Rig r;
    for (int64_t t = 1000; t < 1000 + 5 * 3600; t += 900)
      r.at(t, 15);
    CHECK(r.state.integral == 0, "%f", r.state.integral);
  }
  {
    CASE("frozen at zero demand: what was learned is kept");
    Rig r;
    for (int64_t t = 1000; t < 1000 + 4 * 3600; t += 900)
      r.at(t, 18.5f);
    const float learned = r.state.integral;
    CHECK(learned > 0.2f);
    for (int64_t t = r.now + 900; t < 200000; t += 900)
      r.at(t, 22);
    CHECK(r.state.integral == learned);
  }
  {
    CASE("a long gap is credited as one cycle at most");
    Rig r;
    r.at(1000, 18.5f);
    r.at(1000 + 8 * 3600, 18.5f);
    CHECK(r.state.integral < 0.09f, "%f", r.state.integral);
  }
}

static void events()
{
  const HeatTargets T20 = {20, 16, 25};
  {
    CASE("a new target restarts the cycle at once");
    Rig r;
    r.at(1000, 19.1f);
    const HeatRequest q = r.at(1300, 19.1f, T20);
    CHECK(q.demand == HeatDemand::On && q.next_s > 1300 && q.next_s < 2200);
    CHECK(r.state.cycle_start_s == 1300);
  }
  {
    CASE("off edge missed by minutes: off as soon as it runs");
    Rig r;
    r.at(1000, 18.25f);
    const HeatRequest q = r.at(1700, 18.25f);
    CHECK(q.demand == HeatDemand::Off && q.next_s == 1900);
  }
  {
    CASE("several cycles missed: a fresh, whole cycle from now");
    Rig r;
    r.at(1000, 18.25f);
    const HeatRequest q = r.at(1000 + 10000, 18.25f);
    CHECK(q.demand == HeatDemand::On && r.state.cycle_start_s == 11000);
    CHECK(q.next_s > 11400 && q.next_s < 11900);
  }
  {
    CASE("the clock restarts at zero");
    Rig r;
    r.at(500000, 18.25f);
    const HeatRequest q = r.at(3, 18.25f);
    CHECK(q.demand == HeatDemand::On && r.state.cycle_start_s == 3);
    CHECK(q.next_s > 3 && q.next_s <= 903, "%lld", (long long)q.next_s);
  }
  {
    CASE("next step is always ahead, whatever the spacing");
    Rig r;
    int64_t t = 0;
    for (int i = 0; i < 5000; i++)
    {
      t += 1 + i * 7919 % 1300;
      const HeatRequest q = r.at(t, 17.0f + (float)(i % 30) * 0.1f);
      CHECK(q.next_s > t && q.next_s <= t + 900);
      CHECK(!(q.idle && q.demand == HeatDemand::On));
    }
  }
}

static void safety()
{
  {
    CASE("no demand at the ceiling, even with a higher target");
    Rig r;
    const HeatTargets hot = {30, 16, 25};
    CHECK(r.at(1000, 24.9f, hot).demand == HeatDemand::On);
    const HeatRequest q = r.at(1060, 25.0f, hot);
    CHECK(q.demand == HeatDemand::Off && q.idle && q.percent == 0);
    CHECK(r.at(1120, 24.5f, hot).demand == HeatDemand::Off, "off for the rest of the cycle");
    CHECK(r.at(1900, 24.5f, hot).demand == HeatDemand::On);
  }
  {
    CASE("sensor fault: off at once, back at the next cycle");
    Rig r;
    r.at(1000, 15);
    r.now = 1100;
    HeatRequest q = r.pi.step(1100, {false, 0}, T19);
    CHECK(q.demand == HeatDemand::Off && q.idle && q.next_s == 1900);
    CHECK(r.at(1160, 15).demand == HeatDemand::Off);
    CHECK(r.at(1900, 15).demand == HeatDemand::On);
  }
  {
    CASE("sensor fault at the decision itself");
    Rig r;
    CHECK(r.pi.step(1000, {false, 0}, T19).demand == HeatDemand::Off);
    CHECK(r.pi.step(1900, {false, -999}, T19).demand == HeatDemand::Off);
  }
  {
    CASE("six hours at full demand: eco and a flag");
    Rig r;
    HeatRequest q = {};
    for (int64_t t = 1000; t < 1000 + 6 * 3600; t += 900)
      q = r.at(t, 17);
    CHECK(!q.no_heat && q.demand == HeatDemand::On);
    q = r.at(1000 + 6 * 3600, 17);
    CHECK(q.no_heat && q.demand == HeatDemand::Off, "17 C is above eco");
    q = r.at(r.now + 900, 16.8f);
    CHECK(q.no_heat && q.demand == HeatDemand::Off, "eco is still held");
    q = r.at(r.now + 900, 19);
    CHECK(!q.no_heat, "reaching the target clears it");
  }
  {
    CASE("six hours at eco, then the target is tried again");
    Rig r;
    int64_t t = 1000;
    for (; t <= 1000 + 6 * 3600; t += 900)
      r.at(t, 17);
    const int64_t held = r.now;
    for (; t < held + 6 * 3600; t += 900)
      CHECK(r.at(t, 17).demand == HeatDemand::Off);
    HeatRequest q = r.at(held + 6 * 3600, 17);
    CHECK(q.demand == HeatDemand::On && q.no_heat, "tried again, not yet proven");
    const int64_t retried = r.now;
    for (t = retried + 900; t < retried + 6 * 3600; t += 900)
      CHECK(r.at(t, 17).demand == HeatDemand::On);
    CHECK(r.at(retried + 6 * 3600, 17).demand == HeatDemand::Off, "a full six hours, then eco again");
    q = r.at(retried + 12 * 3600, 17);
    CHECK(q.demand == HeatDemand::On && q.no_heat, "and again");
    CHECK(!r.at(r.now + 900, 19).no_heat, "reaching the target clears it");
  }
  {
    CASE("heat at eco does not eat into the retry");
    Rig r;
    int64_t t = 1000;
    for (; t < 1000 + 12 * 3600; t += 900)
      r.at(t, 12);
    for (; t < 1000 + 18 * 3600; t += 900)
      r.at(t, 17);
    CHECK(r.state.stalled == PI_RETRYING);
    CHECK(r.at(1000 + 18 * 3600, 17).demand == HeatDemand::Off);
  }
  {
    CASE("a clock restart does not restart the wait at eco");
    Rig r;
    for (int64_t t = 500000; t <= 500000 + 11 * 3600; t += 900)
      r.at(t, 17);
    CHECK(r.state.stalled == PI_HOLDING_ECO);
    for (int64_t t = 10; t < 2 * 3600; t += 900)
      r.at(t, 17);
    CHECK(r.state.stalled == PI_RETRYING);
  }
  {
    CASE("target reached just as the six hours end: no flag");
    Rig r;
    for (int64_t t = 1000; t < 1000 + 6 * 3600; t += 900)
      r.at(t, 17);
    CHECK(!r.at(1000 + 6 * 3600, 19).no_heat);
  }
  {
    CASE("a new target is tried at once, the flag stays until it is reached");
    Rig r;
    for (int64_t t = 1000; t <= 1000 + 6 * 3600; t += 900)
      r.at(t, 17);
    CHECK(r.state.stalled == PI_HOLDING_ECO);
    CHECK(r.state.held_c == 16 && r.state.target_c == 19, "aims at eco");
    const HeatRequest q = r.at(r.now + 60, 17, {18.5f, 16, 25});
    CHECK(r.state.held_c == 18.5f, "and at the new target at once");
    CHECK(q.demand == HeatDemand::On);
    CHECK(q.no_heat, "not reached yet");
    CHECK(!r.at(r.now + 900, 18.5f, {18.5f, 16, 25}).no_heat);
  }
  {
    CASE("a clock restart does not restart the six hours");
    Rig r;
    for (int64_t t = 500000; t <= 500000 + 5 * 3600; t += 900)
      r.at(t, 17);
    r.at(10, 17);
    for (int64_t t = 910; t < 2 * 3600; t += 900)
      r.at(t, 17);
    CHECK(r.state.stalled);
  }
  {
    CASE("eco above the target is not a reason to heat more");
    Rig r;
    const HeatTargets low = {15, 16, 25};
    for (int64_t t = 1000; t <= 1000 + 7 * 3600; t += 900)
      r.at(t, 12, low);
    CHECK(r.state.stalled);
    CHECK(r.at(r.now + 900, 15.5f, low).demand == HeatDemand::Off);
  }
}

static void progress()
{
  {
    CASE("a room that warms slowly is not a failure");
    Rig r;
    int64_t t = 1000;
    float temp = 12;
    for (; t < 1000 + 20 * 3600; t += 900, temp += 0.05f) // 0.2 C an hour
    {
      const HeatRequest q = r.at(t, temp);
      CHECK(q.demand == HeatDemand::On && !q.no_heat, "%.2f C", temp);
    }
    const int64_t stopped = r.now;
    for (; t <= stopped + 900 + 6 * 3600; t += 900)
      r.at(t, temp);
    CHECK(r.state.stalled == PI_HOLDING_ECO, "no gain for six hours");
  }
  {
    CASE("less than the step in six hours is not progress, nor is a dip made good");
    Rig slow, wobbly;
    for (int64_t t = 1000; t <= 1000 + 6 * 3600; t += 900)
    {
      slow.at(t, 12 + (float)(t - 1000) / 3600 * 0.07f);
      wobbly.at(t, (t - 1000) / 900 % 2 ? 11 : 12);
    }
    CHECK(slow.state.stalled == PI_HOLDING_ECO);
    CHECK(wobbly.state.stalled == PI_HOLDING_ECO);
  }
}

static void nearly_full()
{
  {
    CASE("a cycle just under full does not restart the six hours");
    Rig r;
    for (int64_t t = 1000; t <= 1000 + 6 * 3600; t += 900)
    {
      const HeatRequest q = r.at(t, t == 1000 + 3 * 3600 ? 17.9f : 17.45f);
      if (t == 1000 + 3 * 3600)
        CHECK(q.percent >= 80 && q.percent < 100, "%d", q.percent);
    }
    CHECK(r.state.stalled == PI_HOLDING_ECO);
  }
  {
    CASE("three quarters is not full");
    Rig r;
    r.at(1000, 17);
    CHECK(r.state.full);
    CHECK(r.at(1900, 18.1f).percent == 75);
    CHECK(!r.state.full);
  }
}

static void limited_wait()
{
  CASE("a reading stuck below eco: half the heat during the wait");
  Rig r;
  int64_t t = 1000;
  for (; t < 1000 + 6 * 3600; t += 900)
    CHECK(r.at(t, 12).percent == 100);
  for (; t < 1000 + 12 * 3600; t += 900)
  {
    const HeatRequest q = r.at(t, 12);
    CHECK(q.no_heat && q.percent == 50, "%d", q.percent);
  }
  CHECK(r.state.integral == 0, "frozen at this limit too");
  CHECK(r.at(t, 12).percent == 100, "then the target again");
}

static void cooling()
{
  CASE("a room that cools during the wait was being heated: the target again");
  Rig r;
  int64_t t = 1000;
  for (; t <= 1000 + 6 * 3600; t += 900)
    r.at(t, 17);
  CHECK(r.state.stalled == PI_HOLDING_ECO);
  CHECK(r.at(t, 16.6f).demand == HeatDemand::Off, "not yet");
  const HeatRequest q = r.at(t + 900, 16.5f);
  CHECK(q.demand == HeatDemand::On && q.percent == 100);
  CHECK(q.no_heat, "the target has still not been reached");
}

static void interrupted()
{
  const struct
  {
    const char *name;
    int bad_minute; // of every cycle
    HeatReading bad;
  } rows[] = {
      {"a read that fails late in every cycle does not hide the heat", 13, {false, 0}},
      {"nor one at the maximum", 13, {true, 26}},
  };
  for (const auto &row : rows)
  {
    CASE(row.name);
    Rig r;
    int on = 0;
    int64_t flagged = -1;
    for (int64_t t = 0; t < 12 * 3600; t += 60)
    {
      PiController c(r.state, frozen_config());
      const bool bad = t / 60 % 15 == row.bad_minute;
      const HeatRequest q = c.step(t, bad ? row.bad : HeatReading{true, 12}, T19);
      on += q.demand == HeatDemand::On;
      if (q.no_heat && flagged < 0)
        flagged = t;
    }
    // 13 minutes of every 15 are at full demand.
    CHECK(flagged >= 6 * 3600 && flagged <= 7 * 3600 + 900, "flagged at %lld", (long long)flagged);
    CHECK(r.state.full_total_s >= 6 * 3600 && (int)r.state.full_total_s <= on * 60 + 900, "%u s counted",
          (unsigned)r.state.full_total_s);
  }
  {
    CASE("hours without a reading are not hours of heat");
    Rig r;
    int64_t t = 0;
    for (; t < 2 * 3600; t += 900)
      CHECK(r.at(t, 12).percent == 100);
    for (; t < 12 * 3600; t += 900)
      CHECK(PiController(r.state, frozen_config()).step(t, {false, 0}, T19).demand == HeatDemand::Off);
    for (const int64_t back = t; t < back + 4 * 3600; t += 900)
      CHECK(!r.at(t, 12).no_heat, "at %lld", (long long)t);
    CHECK(r.at(t, 12).no_heat, "6 hours in all");
  }
  {
    CASE("the heat before a change of target counts in the 24 hours");
    Rig r;
    r.at(0, 12);
    r.at(600, 12, {18, 16, 25});
    CHECK(r.state.full_total_s == 600, "%u", (unsigned)r.state.full_total_s);
  }
}

static void total_limit()
{
  {
    CASE("24 hours without the target: a whole wait, progress or not");
    Rig r;
    int64_t t = 1000;
    float temp = 10;
    for (; t < 1000 + 24 * 3600; t += 900, temp += 0.05f)
      CHECK(r.at(t, temp).percent == 100);
    const int64_t held = t;
    for (; t < held + 6 * 3600; t += 900)
      CHECK(r.at(t, temp - 3).percent == 50, "cooling does not end this one");
    const int64_t retried = t;
    for (temp = 10; t < retried + 24 * 3600; t += 900, temp += 0.05f)
      CHECK(r.at(t, temp).percent == 100, "then a new 24 hours");
    CHECK(r.at(t, temp).percent == 50);
  }
  {
    CASE("shortened waits do not stretch the 24 hours");
    Rig r;
    int full = 0, held = 0, longest = 0;
    for (int64_t t = 1000; t < 1000 + 40 * 3600; t += 900)
    {
      const bool holding = r.state.stalled == PI_HOLDING_ECO;
      const HeatRequest q = r.at(t, holding ? 11 : 12);
      held = r.state.stalled == PI_HOLDING_ECO ? held + 1 : 0;
      longest = held > longest ? held : longest;
      if (longest < 3)
        full += q.percent == 100;
    }
    CHECK(full == 24 * 4, "%d cycles at full", full);
    CHECK(longest == 6 * 4, "%d cycles of wait", longest);
  }
  {
    CASE("reaching the target starts the 24 hours again");
    Rig r;
    float temp = 10;
    for (int64_t t = 1000; t < 1000 + 40 * 3600; t += 900, temp += 0.05f)
    {
      const bool reached = t == 1000 + 20 * 3600;
      CHECK(!r.at(t, reached ? 19 : temp).no_heat);
      if (reached)
        temp = 10;
    }
  }
  {
    CASE("a schedule does not start the 24 hours again, nor end their wait");
    Rig r;
    const HeatTargets eco = {14, 14, 25, 17.5f}, comfort = {17.5f, 14, 25, 17.5f};
    float temp = 5;
    int full = 0, waited = 0;
    for (int64_t t = 0; t < 33 * 3600; t += 900, temp += 0.05f) // always some progress
    {
      const int hour = (int)(t / 3600 % 24);
      const HeatRequest q = r.at(t, temp, hour >= 11 && hour < 22 ? comfort : eco);
      full += q.percent == 100;
      waited += q.no_heat && q.percent <= 50;
    }
    CHECK(full == 24 * 4 + 3 * 4, "%d cycles at full", full);
    CHECK(waited == 6 * 4, "%d cycles of wait", waited);
  }
  {
    CASE("nor does a room that stays above eco all night");
    Rig r;
    const HeatTargets eco = {14, 14, 25, 17.5f}, comfort = {17.5f, 14, 25, 17.5f};
    int full = 0, waited = 0;
    for (int64_t t = 11 * 3600; t < 4 * 86400; t += 900)
    {
      const int second = (int)(t % 86400);
      const bool day = second >= 11 * 3600 && second < 22 * 3600;
      // Warms by 1.1 C over the comfort hours, so the 6 hours never run out.
      const float temp = day ? 15 + (second - 11 * 3600) * 0.1f / 3600 : 15;
      const HeatRequest q = r.at(t, temp, day ? comfort : eco);
      full += q.percent == 100;
      waited += day && q.no_heat && q.percent == 0;
    }
    CHECK(full == 152 && waited == 24, "%d cycles at full, %d of wait", full, waited);
  }
  {
    CASE("a comfort target missed is still flagged through the eco hours");
    Rig r;
    const HeatTargets eco = {14, 14, 25, 17.5f}, comfort = {17.5f, 14, 25, 17.5f};
    int64_t t = 0;
    for (; t <= 7 * 3600; t += 900)
      r.at(t, 15.5f, comfort);
    CHECK(r.state.stalled);
    for (; t < 20 * 3600; t += 900)
    {
      const HeatRequest q = r.at(t, 15.5f, eco);
      CHECK(q.no_heat && q.demand == HeatDemand::Off);
    }
    CHECK(r.at(t, 15.5f, comfort).demand == HeatDemand::On, "tried again at once");
    CHECK(!r.at(t + 900, 17.5f, comfort).no_heat);
  }
}

static void persistence()
{
  CASE("state copied mid-cycle gives the same decisions");
  Rig a;
  for (int64_t t = 1000; t < 10000; t += 450)
    a.at(t, 18.4f);
  HeatControlState block = {};
  heat_state_check(block);
  block.control = a.state;
  heat_state_seal(block);
  HeatControlState copy;
  memcpy(&copy, &block, sizeof(copy));
  heat_state_check(copy);
  PiController b(copy.control, frozen_config());
  for (int64_t t = 10000; t < 20000; t += 77)
  {
    const HeatRequest x = a.at(t, 18.6f), y = b.step(t, {true, 18.6f}, T19);
    CHECK(x.demand == y.demand && x.percent == y.percent && x.next_s == y.next_s);
  }

  CASE("a block from another version or a power-on starts clean, demand off");
  memset(&copy, 0x5A, sizeof(copy));
  heat_state_check(copy);
  CHECK(copy.magic == HEAT_STATE_MAGIC && !copy.control.running);
  CHECK(PiController(copy.control, frozen_config()).step(50, {true, 19.5f}, T19).demand == HeatDemand::Off);
  memcpy(&copy, &block, sizeof(copy));
  copy.size++;
  heat_state_seal(copy);
  heat_state_check(copy);
  CHECK(!copy.control.running, "same magic, other layout");
  for (size_t i = 0; i < sizeof(PiState); i++)
  {
    memcpy(&copy, &block, sizeof(copy));
    ((uint8_t *)&copy.control)[i] ^= 0x10;
    heat_state_check(copy);
    CHECK(!copy.control.running, "bit flipped in byte %u", (unsigned)i);
  }
}

// On the defaults, which this reports on: docs/heater-control.md quotes the failures.
static void closed_loop()
{
  const struct
  {
    const char *name;
    double outside, start, eco, full_rise;
    double settles; // daily mean, once settled
    double tolerance;
    double peak;
    int min_edges, max_edges; // per day, once settled
  } rooms[] = {
      {"cold day", 0, 15, 10, 30, 19, 0.1, 19.6, 100, 192},
      {"mild day", 10, 16, 10, 30, 19, 0.1, 19.6, 100, 192},
      {"barely any heat", 17, 18, 10, 30, 19, 0.2, 19.6, 2, 192},
      {"no heat needed", 22, 22, 10, 30, 22, 0.1, 22.1, 0, 0},
      // Over six hours to warm up.
      {"slow warm-up", 5, 10, 16, 20, 19, 0.1, 19.6, 100, 192},
      // Full heat ends at 15 C, so it alternates between full heat and eco. Where the
      // last day falls in that is chance; it only has to stay well above eco.
      {"not enough heater", -15, 10, 10, 30, 12.5, 2, 15, 0, 192},
  };
  for (const auto &c : rooms)
  {
    CASE(c.name);
    Room room;
    room.outside = c.outside;
    room.temp = c.start;
    room.full_rise = c.full_rise;
    PiState state = {};
    PiController pi(state);
    const HeatTargets targets = {19, (float)c.eco, 25};
    bool on = false;
    int edges = 0;
    double peak = -99, sum = 0;
    const int day = 86400, days = 4;
    for (int64_t t = 0; t < days * day; t += 10)
    {
      // What the device sees: a minute-old reading in steps of 0.01 C.
      if (t % 60 == 0)
      {
        const bool want = pi.step(t, {true, (float)(round(room.temp * 100) / 100)}, targets).demand == HeatDemand::On;
        if (want != on && t >= (days - 1) * day)
          edges++;
        on = want;
      }
      room.run(10, on);
      if (room.temp > peak)
        peak = room.temp;
      if (t >= (days - 1) * day)
        sum += room.temp;
    }
    const double mean = sum / (day / 10);
    CHECK(fabs(mean - c.settles) < c.tolerance, "settled at %.2f", mean);
    CHECK(peak < c.peak, "peak %.2f", peak);
    CHECK(edges >= c.min_edges && edges <= c.max_edges, "%d edges", edges);
    printf("  room: %-18s settled %.2f C, peak %.2f C, %d edges a day\n", c.name, mean, peak, edges);
  }
}

// Seven days of a heater or a sensor that fails. No controller can heat the room
// right on these; it can limit the harm and say so.
static void failures()
{
  const struct
  {
    const char *name;
    bool deaf;
    double stuck;  // what the sensor reads whatever the room does, or 0
    double offset; // what it reads too much
    double outside, full_rise;
    bool reaches;      // the target, never flagged on the way
    double min, max;   // of the real room over the last two days
    int max_on;        // percent of the time, over the same two days
  } rows[] = {
      {"heater far above", false, 0, 0, 5, 20, true, 18.8, 19.2, 75},
      {"heater just above", false, 0, 0, 5, 15, true, 18.8, 19.2, 97},
      {"heater just below", false, 0, 0, 5, 13, false, 13.5, 18, 95},
      {"deaf heater", true, 0, 0, 5, 20, false, 4.9, 5.1, 80},
      {"stuck below eco", false, 12, 0, 5, 20, false, 15, 22, 80},
      {"stuck above eco", false, 17, 0, 5, 20, false, 11, 19, 55},
      {"reads 8 C low", false, 0, -8, 5, 20, false, 19, 25, 95},
  };
  for (const auto &c : rows)
  {
    CASE(c.name);
    Room room;
    room.outside = c.outside;
    room.full_rise = c.full_rise;
    room.temp = 10;
    PiState state = {};
    PiController pi(state);
    double low = 99, high = -99;
    int on_s = 0;
    bool flagged = false;
    const int64_t end = 7 * 86400, late = end - 2 * 86400;
    bool on = false;
    for (int64_t t = 0; t < end; t += 10)
    {
      if (t % 60 == 0)
      {
        const double reading = c.stuck != 0 ? c.stuck : room.temp + c.offset;
        const HeatRequest q = pi.step(t, {true, (float)(round(reading * 100) / 100)}, T19);
        on = q.demand == HeatDemand::On;
        flagged |= q.no_heat;
      }
      room.run(10, on && !c.deaf);
      if (t < late)
        continue;
      low = fmin(low, room.temp);
      high = fmax(high, room.temp);
      on_s += on ? 10 : 0;
    }
    const int on_percent = (int)(100LL * on_s / (end - late));
    CHECK(low >= c.min && high <= c.max, "%.1f to %.1f C", low, high);
    CHECK(on_percent <= c.max_on, "%d %%", on_percent);
    CHECK(flagged == !c.reaches);
    printf("  failure: %-18s %4.1f to %4.1f C, heat on %d %%%s\n", c.name, low, high, on_percent,
           flagged ? ", NOHEAT" : "");
  }
}

void test_controller()
{
  scenarios();
  integral();
  events();
  safety();
  progress();
  nearly_full();
  limited_wait();
  cooling();
  interrupted();
  total_limit();
  persistence();
  closed_loop();
  failures();
}
