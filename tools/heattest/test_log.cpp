#include "Crc32.h"
#include "fakes.h"
#include "heattest.h"
#include "truth.h"
#include <algorithm>
#include <random>
#include <type_traits>

static HeatLogResult put(RamFlash &f, HeatLogState &s, int64_t t)
{
  HeatLog(f, s).event(t, HeatEvent::Shutdown);
  return (HeatLogResult)s.result;
}

static void ring()
{
  const int per = HEAT_LOG_SECTOR / HEAT_LOG_SLOT - 1;
  {
    CASE("wraps onto its own oldest sector, losing the position at random");
    std::mt19937 rng(1);
    for (uint8_t fill : {(uint8_t)0xFF, (uint8_t)0x00, (uint8_t)0x5A}) // whatever an app left there
    {
      RamFlash f(8, fill);
      HeatLogState s = {};
      const int n = per * 8 * 3 + 17;
      for (int i = 0; i < n; i++)
      {
        if (rng() % 50 == 0)
          s = {};
        CHECK(put(f, s, 1000 + i * 300LL) == HeatLogResult::Ok);
      }
      const auto got = f.clocks();
      CHECK(got.size() == (size_t)(per * 7 + n % per), "%zu", got.size());
      for (size_t i = 0; i < got.size(); i++)
        CHECK(got[i] == 1000 + (n - got.size() + i) * 300);
    }
  }
  {
    CASE("a position in RTC memory that is wrong is not believed");
    RamFlash f(8);
    HeatLogState s = {};
    for (int i = 0; i < 300; i++)
      put(f, s, i * 300);
    const uint32_t right = s.cursor;
    for (uint32_t wrong : {right - 16, right + 1, right + HEAT_LOG_SECTOR, 16u, 4096u, 0xFFFFFFF0u, 7u * 4096 + 160})
    {
      s.cursor = wrong;
      const size_t before = f.clocks().size();
      put(f, s, 100000);
      CHECK(f.clocks().size() == before + 1 && f.clocks().back() == 100000, "from %u", (unsigned)wrong);
    }
  }
  {
    CASE("power lost during any write costs that record only");
    for (int at : {0, per - 1, per, per + 1})
      for (int bytes = 0; bytes <= 16; bytes++)
      {
        RamFlash f(8);
        HeatLogState s = {};
        for (int i = 0; i < at; i++)
          put(f, s, i * 300);
        f.cut_write = bytes;
        put(f, s, 5000000);
        s = {};
        for (int i = 0; i < 5; i++)
          CHECK(put(f, s, 6000000 + i) == HeatLogResult::Ok);
        const auto got = f.clocks();
        CHECK((int)got.size() >= at + 5);
        CHECK(std::equal(got.end() - 5, got.end(), std::vector<uint32_t>{6000000, 6000001, 6000002, 6000003, 6000004}.begin()));
      }
  }
  {
    CASE("another format is left to be overwritten in its turn");
    RamFlash f(8);
    HeatLogState s = {};
    for (int i = 0; i < per + 3; i++)
      put(f, s, i * 300);
    const std::vector<uint8_t> first(f.mem.begin(), f.mem.begin() + HEAT_LOG_SECTOR);
    // The second sector becomes one of format 9, with a good checksum.
    HeatLogSector h;
    {
      memcpy(&h, &f.mem[HEAT_LOG_SECTOR], sizeof(h));
      h.format = 9;
      h.crc = crc16_of(&h, HEAT_LOG_SLOT - 2);
      memcpy(&f.mem[HEAT_LOG_SECTOR], &h, sizeof(h));
    }
    put(f, s, 900000);
    CHECK(s.cursor == 2 * HEAT_LOG_SECTOR + 2 * HEAT_LOG_SLOT, "%u", (unsigned)s.cursor);
    CHECK(std::equal(first.begin(), first.end(), f.mem.begin()));
    CHECK(f.mem[HEAT_LOG_SECTOR + 1] == 9);
  }
  {
    CASE("no area, or a flash that refuses");
    RamFlash none(0), f(8);
    HeatLogState s = {};
    CHECK(put(none, s, 1) == HeatLogResult::NoArea);
    f.fail_writes = 1;
    CHECK(put(f, s, 1) == HeatLogResult::Io);
    CHECK(put(f, s, 2) == HeatLogResult::Ok);
    CHECK(f.clocks().size() == 1);
    f.fail_writes = 1;
    CHECK(put(f, s, 3) == HeatLogResult::Io);
    CHECK(put(f, s, 4) == HeatLogResult::Ok);
    CHECK(f.clocks().size() == 2 && f.clocks().back() == 4);
  }
  {
    CASE("a position already known is cheap to use");
    RamFlash f(128);
    HeatLogState s = {};
    for (int i = 0; i < 3000; i++)
      put(f, s, i * 300);
    f.reads = 0;
    put(f, s, 3000 * 300);
    CHECK(f.reads <= 5, "%u reads", (unsigned)f.reads);
    s = {};
    f.reads = 0;
    put(f, s, 3001 * 300);
    CHECK(f.reads <= 128 + 16 + 5, "%u reads", (unsigned)f.reads);
  }
}

static void restart(RamFlash &f, HeatLogState &s, int64_t t, uint8_t reason = 0)
{
  const uint8_t data[8] = {reason};
  s = {}; // not kept over a restart
  HeatLog(f, s).restart(t, data);
}

static void restarts()
{
  for (int power_lost = 0; power_lost < 2; power_lost++)
    for (int start : {0, 30, 247, 248, 250, 255, 256, 5000, 8 * 255 + 1})
    {
      CASE("a board that restarts over and over does not write over the run before");
      RamFlash f(8);
      HeatLogState s = {};
      int64_t t = 0;
      for (int i = 0; i < start; i++, t += 300)
        CHECK(put(f, s, t) == HeatLogResult::Ok);
      const auto before = f.clocks();
      int written = 0;
      for (int boot = 0; boot < 2000; boot++)
      {
        t = power_lost ? 0 : t + 5;
        restart(f, s, t);
        written += s.result == 0;
        for (int i = 0; i < 8; i++)
          written += put(f, s, t + i) == HeatLogResult::Ok;
      }
      CHECK(written == 8 * 9, "%d records written from %d", written, start);
      CASE("and goes on once the board stays up");
      restart(f, s, t);
      CHECK(put(f, s, t + HEAT_LOG_PAUSE_S - 1) == HeatLogResult::Paused);
      CHECK(put(f, s, t + HEAT_LOG_PAUSE_S) == HeatLogResult::Ok);
    }
  {
    CASE("after the pause the log says so, and repeats what reading it takes");
    RamFlash f(8);
    HeatLogState s = {};
    for (int boot = 0; boot < 9; boot++)
      restart(f, s, boot);
    const HeatLogSettings settings = {{{17.5f, 14, 660, 1320}, 25, PiConfig(), false, X2dConfig()}, 60, "0123456"};
    const HeatRequest off = {HeatDemand::Off, true, 0, false, 0};
    HeatRecorder rec(f, s, settings, {1797764400000, 2, 0});
    rec.decided(1000, true, 1800, 17.5f, off, PiState(), true);
    CHECK(f.clocks().size() == 8, "%zu while paused", f.clocks().size());
    rec.decided(4000, true, 1800, 17.5f, off, PiState(), true);
    HeatRecorder later(f, s, settings, {1797764500000, 2, 0});
    later.decided(4100, true, 1800, 17.5f, off, PiState(), true);
    std::vector<int> kinds;
    for (uint32_t i = 9 * HEAT_LOG_SLOT; i < s.cursor; i += HEAT_LOG_SLOT)
      kinds.push_back(f.mem[i] == HEAT_REC_EVENT ? f.mem[i + 1] : 0);
    std::vector<int> want = {10, 2, 3, 4};
    want.insert(want.end(), 12, 5); // a record per setting
    want.insert(want.end(), {6, 7, 0, 0});
    CHECK(kinds == want, "%zu records", kinds.size());
    CHECK(s.result == 0);
  }
  for (uint8_t reason : {HEAT_RESET_USB, HEAT_RESET_JTAG})
  {
    CASE("restarts a host asks for are no loop");
    RamFlash f(8);
    HeatLogState s = {};
    int64_t t = 0;
    int refused = 0;
    for (int boot = 0; boot < 100; boot++, t += 5)
    {
      restart(f, s, t, reason);
      refused += s.result != 0;
      for (int i = 0; i < 8; i++)
        refused += put(f, s, t + i) != HeatLogResult::Ok;
    }
    CHECK(refused == 0, "%d refused", refused);
    CASE("but a loop among them still is");
    for (int boot = 0; boot < HEAT_LOG_LOOP_RESTARTS; boot++)
      restart(f, s, t, HEAT_RESET_POWER_ON);
    restart(f, s, t, HEAT_RESET_POWER_ON);
    CHECK(put(f, s, t + 1) == HeatLogResult::Paused);
  }
  {
    CASE("the clock offset is logged when it moves by 30 s, not by every second");
    RamFlash f(8);
    HeatLogState s = {};
    const HeatLogSettings settings = {{{17.5f, 14, 660, 1320}, 25, PiConfig(), false, X2dConfig()}, 60, "0123456"};
    const HeatRequest off = {HeatDemand::Off, true, 0, false, 0};
    auto clocks = [&] {
      int n = 0;
      for (uint32_t i = 0; i < s.cursor; i += HEAT_LOG_SLOT)
        n += f.mem[i] == HEAT_REC_EVENT && f.mem[i + 1] == (uint8_t)HeatEvent::Clock;
      return n;
    };
    for (int i = 0; i <= 15; i++) // 2 s further apart each step, as awake on USB
      HeatRecorder(f, s, settings, {1797764400000 + i * (60000 + 2000), 2, 0})
          .decided(i * 60, true, 1800, 17.5f, off, PiState(), true);
    CHECK(clocks() == 1, "%d", clocks());
    HeatRecorder(f, s, settings, {1797764400000 + 16 * 62000 + 1000, 2, 0})
        .decided(16 * 60, true, 1800, 17.5f, off, PiState(), true);
    CHECK(clocks() == 2, "%d", clocks());
  }
  {
    const HeatLogSettings same = {{{17.5f, 14, 660, 1320}, 25, PiConfig(), false, X2dConfig()}, 60, "0123456"};
    HeatLogSettings warmer = same, rebuilt = same;
    warmer.heat.schedule.comfort_c = 18;
    rebuilt.build = "abcdef0-dirty";
    const HeatRequest off = {HeatDemand::Off, true, 0, false, 0};
    struct Case {
      const char *name;
      const HeatLogSettings &after;
      int64_t clock; // of the first step after the restart
      int blocks;
      uint8_t reason = 4;
    };
    for (const Case &c : {Case{"a restart with the same settings does not log them again", same, 700, 1},
                          Case{"other settings after a restart are logged", warmer, 700, 2},
                          Case{"another build after a restart is logged", rebuilt, 700, 2},
                          Case{"after a power loss, the clock back at zero, they are logged", same, 5, 2},
                          Case{"after a power loss, the clock already past the last ones, they are logged", same,
                               605, 2, HEAT_RESET_POWER_ON},
                          Case{"a day after the last ones, they are logged", same, 600 + 86400, 2}})
    {
      CASE(c.name);
      RamFlash f(8);
      HeatLogState s = {};
      HeatRecorder(f, s, same, {1797764400000, 2, 0}).decided(600, true, 1800, 17.5f, off, PiState(), true);
      restart(f, s, c.clock, c.reason);
      HeatRecorder(f, s, c.after, {1797764400000 + c.clock * 1000, 2, 0})
          .decided(c.clock, true, 1800, 17.5f, off, PiState(), true);
      int blocks = 0, records = 0;
      for (uint32_t i = 0; i < s.cursor; i += HEAT_LOG_SLOT)
      {
        blocks += f.mem[i] == HEAT_REC_EVENT && f.mem[i + 1] == (uint8_t)HeatEvent::Build;
        records += i % HEAT_LOG_SECTOR != 0;
      }
      CHECK(blocks == c.blocks, "%d blocks", blocks);
      if (c.blocks == 1)
        CHECK(records == 18 + 4, "%d records: the restart, the clock, the target and the step", records);
      CHECK(s.result == 0);
    }
  }
  CASE("a restart a day is no loop");
  RamFlash f(128);
  HeatLogState s = {};
  for (int day = 0; day < 30; day++)
  {
    restart(f, s, 1000);
    for (int i = 0; i < 100; i++)
      CHECK(put(f, s, 1000 + i * 800) == HeatLogResult::Ok);
  }
}

// --- a run, for the decoder and the replay ------------------------------------

// Two weeks with everything that happens to a board, its image and what really
// happened. check_log.py reads both, and test_history.cpp the log as it grows.
static void write_run(const char *image, const char *truth, int sectors)
{
  CASE("a run of two weeks");
  RamFlash f(sectors);
  Truth real;
  FILE *out = fopen(truth, "w");
  CHECK(out);
  if (!out)
    return;
  const HeatSchedule schedule = {17.5f, 14, 11 * 60, 22 * 60};
  HeatLogSettings settings = {{schedule, 25, PiConfig(), false, X2dConfig()}, 60, "0123456-dirty"};
  HeatControlState state;
  memset(&state, 0xA5, sizeof(state));
  X2dState link_state = {};
  HeatLogState log = {};
  RecordingRadio radio;
  Room room;
  room.temp = 13;
  room.full_rise = 22;
  std::mt19937 rng(7);
  const int64_t wall0 = 1797764400; // 2026-12-20 11:00 UTC
  int64_t powered = 0, next = 0;
  double sampled = -99, offset = 0.3;
  bool relay = false, synced = false, boot = true;
  uint8_t cause = 0;
  uint32_t refreshes = 0;
  double shown = -99, held = 14;
  for (int64_t w = 0; w < 14 * 86400; w += 10)
  {
    if (w == 5 * 86400 + 7770) // a panic: the clock and the controller's state stay
    {
      log = {};
      link_state = {};
      boot = true;
    }
    if (w == 9 * 86400 + 33330) // a dead pack: nothing does
    {
      powered = w;
      log = {};
      memset(&state, 0x5A, sizeof(state));
      link_state = {};
      synced = false;
      boot = true;
      refreshes = 0;
      next = 0;
    }
    const int64_t t = w - powered;
    if (w == powered || log.logged_s == 0)
      real.forgotten(wall0 + w + (int64_t)offset);
    const bool fault = w >= 3 * 86400 && w < 3 * 86400 + 1800;
    const double read = room.temp + (int)(rng() % 5 - 2) * 0.004;
    const bool step = w % 60 == 0 && (fabs(read - sampled) >= 0.1 || fault);
    if (boot || step || t >= next)
    {
      cause = boot ? WAKE_RESET : t >= next ? WAKE_TIMER : WAKE_COPROCESSOR;
      if (boot)
      {
        const uint8_t data[8] = {(uint8_t)(w == powered ? 1 : 4), 5, heat_state_check(state), 0, 0x78, 0x56, 0x34, 0x12};
        HeatLog(f, log).restart(t, data);
      }
      boot = false;
      sampled = read;
      if (t > 3000 && !synced) // the first sync fails
        synced = true;
      if (synced && w % 86400 < 10)
        offset += 2.5;
      const int64_t wall_ms = (wall0 + w) * 1000 + (int64_t)(offset * 1000);
      const int32_t second = synced ? (int32_t)((wall_ms / 1000 + 3600) % 86400) : HEAT_NO_CLOCK;
      if (fault && w % 600 == 0)
        log.sensor_id = 0x3b;
      radio.now_s = t;
      if (rng() % 40 == 0)
        radio.refuse.push_back(RadioResult::NotSent);
      HeatRecorder rec(f, log, settings, {synced ? wall_ms : 0, cause, refreshes});
      const HeatWake wake = heat_wake(t, {!fault, (float)read}, second, settings.heat, state, link_state, radio, &rec);
      const HeatStep &s = wake.step;
      CHECK(log.result == 0, "%u at %lld", log.result, (long long)w);
      if (s.link.tried && s.link.result == RadioResult::Ok)
        relay = s.request.demand == HeatDemand::On;
      held = state.control.stalled == PI_HOLDING_ECO ? 14 : wake.targets.target_c;
      if (synced && rng() % 4 == 0)
        real.check(f, log, t, wall_ms / 1000);
      fprintf(out, "%lld,%d,%d,%d,%d,%d,%d,%.6f,%s,%d\n", (long long)t, synced ? (int)(wall_ms / 1000 - wall0) : -1,
              !fault, (int)heat_centi((float)read), s.request.demand == HeatDemand::On, state.control.on_s,
              state.control.stalled, state.control.integral, s.link.tried ? heat_order_name(s.link.order) : "none",
              s.link.tried ? (int)s.link.result : 0);
      if (fabs(read - shown) >= 0.1)
      {
        shown = read;
        refreshes++;
      }
      log.awake = refreshes % 3 ? 4 : 25;
      // As the firmware, but for the wakes the thermometer makes for itself: an
      // hour apart at most here.
      next = t + std::min<int64_t>(heat_wait_s(wake.next_s, t), 3601);
    }
    real.add(wall0 + w + (int64_t)offset, relay, held);
    room.run(10, relay);
  }
  fclose(out);
  real.finish(f, log, 14 * 86400 - powered, wall0 + 14 * 86400 + (int64_t)offset, (std::string(truth) + ".days").c_str());
  f.save(image);
}

// Settings that fit no byte, for check_log.py to read back whole.
static void write_settings(const char *image, const char *truth)
{
  CASE("every setting is logged whole");
  PiConfig c;
  int i = 0;
  pi_config_fields(c, [&](const char *, auto &field) {
    using T = std::remove_reference_t<decltype(field)>;
    i++;
    if (std::is_floating_point<T>::value)
      field = (T)(3.25 + i);
    else
      field = (T)(sizeof(T) == 1 ? 200 + i : sizeof(T) == 2 ? 60000 + i : 10000000 + i);
  });
  FILE *out = fopen(truth, "w");
  CHECK(out);
  if (!out)
    return;
  pi_config_fields(c, [&](const char *name, auto v) { fprintf(out, "%s %.9g\n", name, (double)v); });
  fclose(out);
  RamFlash f(8);
  HeatLogState s = {};
  const HeatLogSettings settings = {{{17.5f, 14, 660, 1320}, 25, c, false, X2dConfig()}, 60, "0123456"};
  HeatRecorder(f, s, settings, {0, 0, 0}).decided(10, true, 1800, 17.5f, {}, PiState(), true);
  CHECK(s.result == 0);
  f.save(image);
}

void test_log()
{
  ring();
  restarts();
  write_settings("build/settings.bin", "build/settings.txt");
  write_run("build/run.bin", "build/run.csv", 128);
  write_run("build/wrapped.bin", "build/wrapped.csv", 8);
}
