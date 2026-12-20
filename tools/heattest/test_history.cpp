#include "truth.h"
#include "heattest.h"
#include <random>
#include <stdlib.h>

static const int LAST = HEAT_CHART_MINUTES - 1, TODAY = HEAT_CHART_DAYS - 1;

static void zone(const char *tz)
{
  setenv("TZ", tz, 1);
  tzset();
}

// --- against what a simulated heater did --------------------------------------

void Truth::add(int64_t wall, bool on, double target_c)
{
  if (_ticks.empty())
    _start = wall;
  const size_t i = (size_t)((wall - _start) / 10);
  if (i >= _ticks.size())
    _ticks.resize(i + 1, _ticks.empty() ? Tick() : _ticks.back()); // the clock was put forward
  _ticks[i] = {true, on, (int16_t)lround(target_c * 10)};
}

void Truth::forgotten(int64_t wall) { _restarts.push_back(wall); }

const Truth::Tick *Truth::at(int64_t wall) const
{
  const int64_t i = (wall - _start) / 10;
  return wall < _start || i >= (int64_t)_ticks.size() ? nullptr : &_ticks[i];
}

// Nothing changed near that time: elsewhere a minute may go either way.
bool Truth::steady(int64_t wall, bool target) const
{
  for (int64_t r : _restarts)
    if (wall > r - 960 && wall < r + 90)
      return false;
  const Tick *here = at(wall);
  for (int64_t t = wall - 90; t <= wall + 90; t += 10)
  {
    const Tick *k = at(t);
    if (!here != !k || (k && (target ? k->target_x10 != here->target_x10 : k->on != here->on)))
      return false;
  }
  return true;
}

void Truth::check(LogFlash &flash, HeatLogState &log, int64_t clock_s, time_t now)
{
  CASE("the charts show what the heater did");
  zone("CET-1");
  static HeatChart c, whole;
  const HeatLogState before = log;
  heat_history_read(flash, log, clock_s, now, _cache, &c);
  CHECK(memcmp(&before, &log, sizeof(log)) == 0);
  int wrong = 0, sure = 0, on = 0, really_on = 0;
  for (int i = 0; i < HEAT_CHART_MINUTES; i++)
  {
    const int64_t wall = now - (LAST - i) * 60 - 30;
    const Tick *k = at(wall);
    if (steady(wall, true))
    {
      sure++;
      wrong += c.target_x10[i] != (k ? k->target_x10 : HEAT_NO_TARGET);
    }
    if (steady(wall, false))
    {
      sure++;
      wrong += c.on[i] != (k && k->on);
    }
    on += c.on[i];
    really_on += k && k->on;
  }
  CHECK(wrong == 0, "%d of %d minutes at %lld", wrong, sure, (long long)now);
  CHECK(abs(on - really_on) < 25, "%d minutes, not %d", on, really_on);
  // A month read afresh must say the same as the days remembered.
  if (++_checks % 10 == 0)
  {
    HeatDayCache none = {};
    heat_history_read(flash, log, clock_s, now, none, &whole);
    CHECK(memcmp(&c, &whole, offsetof(HeatChart, day)) == 0);
    if (flash.size() >= 128 * HEAT_LOG_SECTOR)
      CHECK(memcmp(c.day, whole.day, sizeof(c.day)) == 0, "at %lld", (long long)now);
  }
}

void Truth::finish(LogFlash &flash, HeatLogState &log, int64_t clock_s, time_t now, const char *path)
{
  CASE("hours of heat per day");
  CHECK(_checks > 200, "%d", _checks);
  static HeatChart c;
  HeatDayCache cache = {};
  heat_history_read(flash, log, clock_s, now, cache, &c);
  struct tm t;
  localtime_r(&now, &t);
  const int64_t midnight = now - t.tm_hour * 3600 - t.tm_min * 60 - t.tm_sec;
  // A small log does not go back to the start.
  const int from = flash.size() < 128 * HEAT_LOG_SECTOR ? TODAY - 6 : 0;
  FILE *out = fopen(path, "w");
  for (int i = from; i <= TODAY; i++)
  {
    const int64_t a = midnight - (TODAY - i) * 86400;
    int s = 0, known = 0, slack = 0;
    for (int64_t w = a; w < a + 86400 && w < now; w += 10)
      if (const Tick *k = at(w))
      {
        known++;
        s += k->on ? 10 : 0;
      }
    for (int64_t r : _restarts)
      slack += r >= a && r < a + 86400 ? 3 : 0;
    if (!known)
      CHECK(c.day[i] == HEAT_NO_DAY, "day %d: %d", i, c.day[i]);
    else
      CHECK(abs(c.day[i] - s / 360) <= 1 + slack, "day %d: %d, not %d", i, c.day[i], s / 360);
    if (c.day[i] != HEAT_NO_DAY)
      fprintf(out, "%d,%d\n", TODAY - i, c.day[i]);
  }
  fclose(out);

  // A redraw reads two days, whatever the size of the log.
  RamFlash &ram = (RamFlash &)flash;
  ram.reads = 0;
  heat_history_read(flash, log, clock_s, now, cache, &c);
  CHECK(ram.reads <= 40, "%u reads", (unsigned)ram.reads);
  const unsigned day = ram.reads;
  cache = {};
  ram.reads = 0;
  heat_history_read(flash, log, clock_s, now, cache, &c);
  printf("history    %d redraws against the simulated heater; flash reads %u, or %u for the whole run\n", _checks, day,
         (unsigned)ram.reads);
}

// --- one thing at a time -------------------------------------------------------

// A log written by hand: what each record says is given, not decided.
struct Board {
  RamFlash flash;
  HeatLogState log = {};
  HeatLogSettings settings = {{{17.5f, 14, 660, 1320}, 25, PiConfig(), false, X2dConfig()}, 60, "0123456"};
  int64_t wall0; // the wall clock when the controller's is zero
  bool clock_set = true;
  float target = 17.5f;
  uint8_t stalled = PI_FOLLOWS;

  explicit Board(int64_t wall, int sectors = 16) : flash(sectors), wall0(wall) { restart(0, 1); }

  void restart(int64_t t, uint8_t reason)
  {
    const uint8_t data[8] = {reason};
    log = {};
    HeatLog(flash, log).restart(t, data);
  }
  void step(int64_t t, bool on, HeatOrder order = HeatOrder::None, RadioResult result = RadioResult::Ok)
  {
    HeatRecorder rec(flash, log, settings, {clock_set ? (wall0 + t) * 1000 : 0, 1, 0});
    PiState control = {};
    control.stalled = stalled;
    control.held_c = stalled == PI_HOLDING_ECO ? fminf(14, target) : target;
    rec.decided(t, true, 1800, target, {on ? HeatDemand::On : HeatDemand::Off, !on, 0, false, 0}, control, true);
    rec.sent({order != HeatOrder::None, order, result, 0});
  }
  const HeatChart &read(int64_t t)
  {
    static HeatChart c;
    HeatDayCache cache = {};
    heat_history_read(flash, log, t, wall0 + t, cache, &c);
    return c;
  }
};

static int count(const HeatChart &c, int from, int to)
{
  int n = 0;
  for (int i = from; i < to; i++)
    n += c.on[i];
  return n;
}
static int unknown(const HeatChart &c)
{
  int n = 0;
  for (int16_t t : c.target_x10)
    n += t == HEAT_NO_TARGET;
  return n;
}

static const int64_t NOON = 1797764400; // 2026-12-20 12:00 in Paris

// Restarts until the log pauses, each run `s` long.
static void restart_loop(Board &b, int64_t t, int64_t s, uint8_t reason)
{
  while (!b.log.paused_until_s)
  {
    if (reason != 1)
      t += s;
    b.restart(reason == 1 ? 0 : t, reason);
    b.step((reason == 1 ? 0 : t) + 1, false);
  }
}

static void pauses()
{
  {
    CASE("an order sent while the log paused heats once it goes on");
    Board b(NOON);
    b.step(0, false);
    restart_loop(b, 0, 60, 4);
    const int64_t end = b.log.paused_until_s;
    b.step(end - 300, true, HeatOrder::On);
    b.step(end, true);
    b.step(end + 900, true);
    CHECK(count(b.read(end + 900), 1440 - 15, 1440) == 15, "%d", count(b.read(end + 900), 1440 - 15, 1440));
    b.flash.save("build/paused.bin");
  }
  {
    CASE("nor is it drawn where the log stopped, when the screen comes first");
    Board b(NOON);
    b.step(0, false);
    restart_loop(b, 0, 60, 4);
    const int64_t end = b.log.paused_until_s;
    b.step(end - 3000, true, HeatOrder::On);
    const HeatChart &c = b.read(end - 2400);
    CHECK(count(c, 0, 1440) == 0, "%d", count(c, 0, 1440));
  }
  for (bool clock_set_later : {false, true})
  {
    CASE("after a loop of power losses nothing is dated by an earlier run");
    Board b(NOON);
    restart_loop(b, 0, 5, 1);
    // The pack holds at last, hours later, with no clock.
    b.wall0 = NOON + 5 * 3600;
    b.clock_set = false;
    b.restart(0, 1);
    for (int64_t t = 0; t < 3 * 3600; t += 900)
      b.step(t, true, HeatOrder::OnKeepAlive);
    b.clock_set = clock_set_later;
    b.step(3 * 3600, true, HeatOrder::OnKeepAlive);
    const HeatChart &c = b.read(3 * 3600 + 900);
    const int from = 1440 - 15 - 120;
    CHECK(count(c, 0, from) == 0, "%d", count(c, 0, from));
    CHECK(count(c, from, 1440) == (clock_set_later ? 135 : 0), "%d", count(c, from, 1440));
    if (clock_set_later)
      b.flash.save("build/lost.bin");
  }
}

static void orders()
{
  {
    CASE("an order that failed heats nothing, and stops nothing");
    Board b(NOON);
    b.step(0, true, HeatOrder::On, RadioResult::NoRadio);
    b.step(600, true, HeatOrder::On, RadioResult::NoRadio);
    CHECK(count(b.read(1200), 0, 1440) == 0);
    b.step(1200, true, HeatOrder::On);
    b.step(1800, false, HeatOrder::Off, RadioResult::NotSent);
    b.step(2400, false, HeatOrder::Off);
    const HeatChart &c = b.read(3000);
    CHECK(count(c, 1440 - 30, 1440 - 10) == 20 && count(c, 0, 1440) == 20, "%d", count(c, 0, 1440));
    CHECK(c.day[TODAY] == 3 && c.day[TODAY - 1] == HEAT_NO_DAY);
  }
  {
    CASE("an order holds for an hour, and so does a record");
    Board b(NOON);
    b.step(0, true, HeatOrder::On);
    const HeatChart &c = b.read(3 * 3600);
    CHECK(count(c, 0, 1440) == 60 && count(c, 1440 - 180, 1440 - 120) == 60, "%d", count(c, 0, 1440));
    CHECK(unknown(c) == 1440 - 60, "%d", unknown(c));
  }
  {
    CASE("an order that is not repeated runs out, whatever is still wanted");
    Board b(NOON);
    for (int64_t t = 0; t < 3 * 3600; t += 900)
      b.step(t, true, t ? HeatOrder::None : HeatOrder::On);
    const HeatChart &c = b.read(3 * 3600);
    CHECK(count(c, 0, 1440) == 60 && unknown(c) == 1440 - 180, "%d, %d", count(c, 0, 1440), unknown(c));
  }
  {
    CASE("decisions missing after a restart loop are a gap");
    Board b(NOON);
    b.step(0, true, HeatOrder::On);
    b.step(900, true);
    b.log = {};
    b.log.paused_until_s = 2700;
    b.step(2700, false, HeatOrder::Off);
    const HeatChart &c = b.read(3600);
    CHECK(count(c, 0, 1440) == 15 && unknown(c) == 1440 - 30, "%d, %d", count(c, 0, 1440), unknown(c));
  }
  {
    CASE("orders that repeat keep the heater on, and a wait at eco shows eco");
    Board b(NOON);
    for (int64_t t = 0; t < 6 * 3600; t += 900)
    {
      b.stalled = t >= 3 * 3600 ? PI_HOLDING_ECO : PI_FOLLOWS;
      b.step(t, true, t ? HeatOrder::OnKeepAlive : HeatOrder::On);
    }
    const HeatChart &c = b.read(6 * 3600);
    CHECK(count(c, 0, 1440) == 360);
    CHECK(c.target_x10[1440 - 181] == 175 && c.target_x10[1440 - 180] == 140 && c.target_x10[LAST] == 140,
          "%d %d %d", c.target_x10[1440 - 181], c.target_x10[1440 - 180], c.target_x10[LAST]);
  }
  {
    CASE("a target is drawn from when it changed");
    Board b(NOON);
    b.step(0, false);
    b.target = 14.3f;
    b.step(1800, false);
    const HeatChart &c = b.read(3600);
    CHECK(c.target_x10[1440 - 31] == 175 && c.target_x10[1440 - 30] == 143 && unknown(c) == 1440 - 60);
  }
}

static void clocks()
{
  {
    CASE("what came before the clock was set gets its date when it is");
    Board b(NOON);
    b.clock_set = false;
    for (int64_t t = 0; t < 5 * 3600; t += 900)
      b.step(t, t < 3600, t < 3600 ? HeatOrder::OnKeepAlive : HeatOrder::Off);
    CHECK(unknown(b.read(5 * 3600)) == 1440);
    b.clock_set = true;
    b.step(5 * 3600, false);
    const HeatChart &c = b.read(5 * 3600 + 60);
    CHECK(unknown(c) == 1440 - 301 && count(c, 0, 1440) == 60, "%d, %d", unknown(c), count(c, 0, 1440));
  }
  {
    CASE("a dead pack leaves a gap as long as it was");
    Board b(NOON);
    for (int64_t t = 0; t <= 3600; t += 900)
      b.step(t, true, HeatOrder::OnKeepAlive);
    b.wall0 = NOON + 7 * 3600;
    b.restart(0, 1);
    b.step(5, false);
    b.step(600, false);
    const HeatChart &c = b.read(1200);
    CHECK(count(c, 0, 1440) == 60, "%d", count(c, 0, 1440));
    CHECK(unknown(c) == 1440 - 60 - 20, "%d", unknown(c));
  }
  {
    CASE("a power loss after which the clock is never set hides only itself");
    Board b(NOON);
    b.step(0, false);
    b.step(900, false);
    b.clock_set = false;
    b.restart(0, 1);
    for (int i = 0; i < 30; i++)
      b.step(5 + i * 900, true, HeatOrder::OnKeepAlive);
    const HeatChart &c = b.read(8 * 3600);
    CHECK(unknown(c) == 1440 - 15 && count(c, 0, 1440) == 0, "%d", unknown(c));
  }
  {
    CASE("a clock put forward or back keeps the order of things");
    for (int by : {-7200, -600, 600, 7200})
    {
      Board b(NOON);
      for (int64_t t = 0; t < 4 * 3600; t += 900)
        b.step(t, false);
      b.wall0 += by;
      for (int64_t t = 4 * 3600; t < 8 * 3600; t += 900)
        b.step(t, true, HeatOrder::OnKeepAlive);
      const HeatChart &c = b.read(8 * 3600);
      CHECK(count(c, 0, 1440) == 240 && count(c, 1200, 1440) == 240, "%d by %d", count(c, 0, 1440), by);
    }
  }
  {
    CASE("days are calendar days, also when one has 23 or 25 hours");
    zone("CET-1CEST,M3.5.0,M10.5.0/3");
    struct { int64_t sunday; int hours; } const changes[] = {{1774738800, 23}, {1792879200, 25}};
    for (const auto &z : changes) // 2026-03-29 and 2026-10-25, at midnight
    {
      const int64_t start = z.sunday - 2 * 86400;
      Board b(start);
      const int64_t end = z.sunday - start + z.hours * 3600 + 5 * 3600;
      for (int64_t t = 0; t < end; t += 900)
        b.step(t, true, HeatOrder::OnKeepAlive);
      const HeatChart &c = b.read(end);
      CHECK(c.day[TODAY] == 50 && c.day[TODAY - 1] == z.hours * 10 && c.day[TODAY - 2] == 240 && c.day[TODAY - 3] == 240 &&
                c.day[TODAY - 4] == HEAT_NO_DAY,
            "%d %d %d", c.day[TODAY], c.day[TODAY - 1], c.day[TODAY - 2]);
    }
    zone("CET-1");
  }
}

static void days()
{
  CASE("finished days are read once, and again after midnight");
  Board b(NOON - 12 * 3600, 64); // midnight
  HeatDayCache cache = {};
  static HeatChart c;
  int64_t t = 0;
  for (int day = 0; day < 40; day++)
    for (int i = 0; i < 96; i++, t += 900)
    {
      const bool on = i < 4 * (day % 5); // 0 to 4 hours
      b.step(t, on, on ? HeatOrder::OnKeepAlive : HeatOrder::Off);
      if (i != 0 && i != 95)
        continue;
      b.flash.reads = 0;
      heat_history_read(b.flash, b.log, t + 1, b.wall0 + t + 1, cache, &c);
      const bool month = i == 0;
      CHECK(month || b.flash.reads <= 40, "%u reads", (unsigned)b.flash.reads);
      for (int k = 1; k < HEAT_CHART_DAYS; k++)
        CHECK(c.day[TODAY - k] == (k <= day ? (day - k) % 5 * 10 : HEAT_NO_DAY), "%d days before %d: %d", k, day, c.day[TODAY - k]);
      if (!month)
        CHECK(c.day[TODAY] == day % 5 * 10, "%d", c.day[TODAY]);
    }
}

static void nonsense()
{
  static HeatChart c;
  {
    CASE("no area, nothing in it, or only something else");
    for (int sectors : {0, 1, 2, 8})
      for (uint8_t fill : {0xFF, 0x00, 0x5A})
      {
        RamFlash f(sectors, fill);
        HeatLogState s = {};
        HeatDayCache cache = {};
        heat_history_read(f, s, 1000, NOON, cache, &c);
        CHECK(unknown(c) == 1440 && c.day[TODAY] == HEAT_NO_DAY);
      }
  }
  {
    CASE("damage costs the damaged records only");
    std::mt19937 rng(3);
    for (int round = 0; round < 50; round++)
    {
      Board b(NOON);
      for (int64_t t = 0; t < 20 * 3600; t += 300)
        b.step(t, true, HeatOrder::OnKeepAlive);
      // Not the clock and the target, without which there is no chart, nor the first
      // decision: the chart starts there.
      uint32_t first = HEAT_LOG_SLOT;
      while (b.flash.mem[first] != HEAT_REC_DECISION)
        first += HEAT_LOG_SLOT;
      first += HEAT_LOG_SLOT;
      for (int i = 0; i < 20; i++)
        b.flash.mem[first + rng() % (b.log.cursor - first)] ^= 1 << rng() % 8;
      b.log.cursor = rng() % 2 ? b.log.cursor : 0;
      const HeatChart &d = b.read(20 * 3600);
      CHECK(count(d, 0, 1440) == 1200, "%d in round %d", count(d, 0, 1440), round);
    }
  }
  {
    CASE("records that make no sense end in a chart all the same");
    std::mt19937 rng(5);
    for (int round = 0; round < 200; round++)
    {
      RamFlash f(4);
      HeatLogState s = {};
      for (int i = 0; i < 900; i++)
      {
        uint8_t data[8];
        for (uint8_t &d : data)
          d = rng();
        const uint32_t clock = rng() % 3 ? rng() % 200000 : rng();
        if (rng() % 2)
          HeatLog(f, s).event(clock, (HeatEvent)(rng() % 13), data, 8);
        else
        {
          HeatLogDecision d = {HEAT_REC_DECISION, data[0], clock, 0, 0, 0, 0, data[1], 0};
          HeatLog(f, s).decision(d);
        }
      }
      s.order = rng();
      HeatDayCache cache = {};
      heat_history_read(f, s, rng(), round % 2 ? NOON : 200000, cache, &c);
      CHECK(cache.today != 0);
    }
  }
}

void test_history()
{
  zone("CET-1");
  orders();
  pauses();
  clocks();
  days();
  nonsense();
}
