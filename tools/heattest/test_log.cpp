#include "fakes.h"
#include "heattest.h"
#include <algorithm>
#include <random>

struct RamFlash : LogFlash {
  std::vector<uint8_t> mem;
  uint32_t reads = 0, erases = 0;
  int fail_writes = 0;
  int cut_write = -1; // power lost after so many bytes of the next write
  explicit RamFlash(int sectors, uint8_t fill = 0xFF) : mem(sectors * HEAT_LOG_SECTOR, fill) {}
  uint32_t size() override { return (uint32_t)mem.size(); }
  bool read(uint32_t off, void *dst, size_t n) override
  {
    reads++;
    CHECK(off + n <= mem.size());
    memcpy(dst, &mem[off], n);
    return true;
  }
  bool write(uint32_t off, const void *src, size_t n) override
  {
    CHECK(off + n <= mem.size() && off % 4 == 0 && n % 4 == 0);
    if (fail_writes && fail_writes--)
      return false;
    for (size_t i = 0; i < n && (cut_write < 0 || (int)i < cut_write); i++)
      mem[off + i] &= ((const uint8_t *)src)[i];
    cut_write = -1;
    return true;
  }
  bool erase_sector(uint32_t off) override
  {
    CHECK(off % HEAT_LOG_SECTOR == 0 && off < mem.size());
    erases++;
    memset(&mem[off], 0xFF, HEAT_LOG_SECTOR);
    return true;
  }
  // Clocks of the events, oldest first.
  std::vector<uint32_t> clocks()
  {
    std::vector<std::pair<uint32_t, uint32_t>> sectors;
    for (uint32_t s = 0; s < mem.size(); s += HEAT_LOG_SECTOR)
    {
      HeatLogSector h;
      memcpy(&h, &mem[s], sizeof(h));
      if (h.type == HEAT_REC_SECTOR && h.format == HEAT_LOG_FORMAT)
        sectors.push_back({(uint32_t)h.seq, s});
    }
    std::sort(sectors.begin(), sectors.end());
    std::vector<uint32_t> out;
    for (auto &s : sectors)
      for (uint32_t i = HEAT_LOG_SLOT; i < HEAT_LOG_SECTOR; i += HEAT_LOG_SLOT)
        if (mem[s.second + i] == HEAT_REC_EVENT)
        {
          uint32_t c;
          memcpy(&c, &mem[s.second + i + 2], 4);
          out.push_back(c);
        }
    return out;
  }
};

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
      RamFlash g(8);
      memcpy(&h, &f.mem[HEAT_LOG_SECTOR], sizeof(h));
      h.format = 9;
      uint32_t c = 0xFFFFFFFF;
      for (int i = 0; i < 14; i++)
      {
        c ^= ((uint8_t *)&h)[i];
        for (int k = 0; k < 8; k++)
          c = c >> 1 ^ (c & 1 ? 0xEDB88320 : 0);
      }
      c = ~c;
      h.crc = (uint16_t)(c ^ c >> 16);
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

static void restart(RamFlash &f, HeatLogState &s, int64_t t)
{
  const uint8_t data[8] = {};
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
    const HeatLogSettings settings = {{17.5f, 14, 660, 1320}, 25, PiConfig(), 60, false, "0123456"};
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
    CHECK(kinds == (std::vector<int>{11, 2, 3, 4, 5, 6, 7, 8, 0, 0}), "%zu records", kinds.size());
    CHECK(s.result == 0);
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
// happened. check_log.py reads both.
static void write_run(const char *image, const char *truth)
{
  CASE("a run of two weeks");
  RamFlash f(128);
  FILE *out = fopen(truth, "w");
  CHECK(out);
  if (!out)
    return;
  const HeatSchedule schedule = {17.5f, 14, 11 * 60, 22 * 60};
  HeatLogSettings settings = {schedule, 25, PiConfig(), 60, false, "0123456-dirty"};
  HeatControlState state;
  memset(&state, 0xA5, sizeof(state));
  HeatLinkState link_state = {};
  HeatLogState log = {};
  RecordingRadio radio;
  Room room;
  room.temp = 13;
  room.full_rise = 22;
  std::mt19937 rng(7);
  const int64_t wall0 = 1797764400; // 2026-12-20 12:20 UTC
  int64_t powered = 0, next = 0;
  double sampled = -99, offset = 0.3;
  bool relay = false, synced = false, boot = true;
  uint8_t cause = 0;
  uint32_t refreshes = 0;
  double shown = -99;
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
    const bool fault = w >= 3 * 86400 && w < 3 * 86400 + 1800;
    const double read = room.temp + (int)(rng() % 5 - 2) * 0.004;
    const bool step = w % 60 == 0 && (fabs(read - sampled) >= 0.1 || fault);
    if (boot || step || t >= next)
    {
      cause = boot ? 0 : t >= next ? 2 : 1;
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
      const HeatTargets targets = {heat_schedule_target(schedule, second), 14, 25, 17.5f};
      if (fault && w % 600 == 0)
        log.sensor_id = 0x3b;
      heat_state_check(state);
      heat_state_check(link_state);
      PiController controller(state.control, settings.control);
      X2dLink link(link_state.link, X2dConfig());
      radio.now_s = t;
      if (rng() % 40 == 0)
        radio.refuse.push_back(RadioResult::NotSent);
      HeatRecorder rec(f, log, settings, {synced ? wall_ms : 0, cause, refreshes});
      const HeatStep s = heat_loop_step(t, {!fault, (float)read}, targets, controller, state, link, radio, &rec);
      CHECK(log.result == 0, "%u at %lld", log.result, (long long)w);
      if (s.link.tried && s.link.result == RadioResult::Ok)
        relay = s.request.demand == HeatDemand::On;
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
      next = std::min<int64_t>(s.next_s, t + 3600) + 1;
      const int32_t wait = heat_schedule_wait_s(schedule, second);
      next = std::min<int64_t>(next, t + wait + 1);
    }
    room.run(10, relay);
  }
  fclose(out);
  FILE *bin = fopen(image, "wb");
  CHECK(bin && fwrite(f.mem.data(), 1, f.mem.size(), bin) == f.mem.size());
  if (bin)
    fclose(bin);
}

void test_log()
{
  ring();
  restarts();
  write_run("build/run.bin", "build/run.csv");
}
