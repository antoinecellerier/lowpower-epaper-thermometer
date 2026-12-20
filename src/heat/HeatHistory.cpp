#include "HeatConfig.h"
#ifdef USE_HEATER_CONTROL

#include "HeatHistory.h"
#include <string.h>

// Settings, with the clock offset and the target, are logged once a day: going back
// this much further than needed finds them.
static const int64_t MARGIN_S = 26 * 3600;
// Decisions are at most a cycle apart, so a longer silence is a gap in the log. It is
// also how long a heater follows an order when no other comes.
static const int64_t HOLDS_S = 3600;
static const uint8_t POWER_ON = 1; // esp_reset_reason_t

void heat_history_clear(HeatChart *out)
{
  for (int i = 0; i < HEAT_CHART_MINUTES; i++)
    out->target_x10[i] = HEAT_NO_TARGET;
  memset(out->on, 0, sizeof(out->on));
  memset(out->day, HEAT_NO_DAY, sizeof(out->day));
}

namespace {

int64_t min64(int64_t a, int64_t b) { return a < b ? a : b; }
int64_t max64(int64_t a, int64_t b) { return a > b ? a : b; }

// The records of the newest sectors in the order they were written. Read in blocks:
// the calls cost more than the bytes.
class Records
{
public:
  Records(LogFlash &flash, HeatLogState &state, int64_t clock_s, int64_t span_s) : _flash(flash)
  {
    uint32_t cursor;
    HeatLogSector h;
    if (!HeatLog(flash, state).newest(&cursor, &h))
      return;
    const uint32_t sectors = flash.size() / HEAT_LOG_SECTOR;
    const uint32_t newest = (cursor - 1) / HEAT_LOG_SECTOR, seq = h.seq;
    _first = newest;
    _count = 1;
    // Time a board was off is not in the clocks, so this goes back too far, if at all.
    int64_t age = 0, after = clock_s;
    while (true)
    {
      HeatLogEvent e; // the clock is at the same place in every record
      if (_flash.read(_first * HEAT_LOG_SECTOR + HEAT_LOG_SLOT, &e, sizeof(e)) && heat_log_good(&e))
      {
        age += (int64_t)e.clock_s <= after ? after - e.clock_s : 0;
        after = e.clock_s;
      }
      const uint32_t before = (_first + sectors - 1) % sectors;
      if (age >= span_s || _count == sectors || !HeatLog(flash, state).sector(before, &h) ||
          h.seq != seq - _count || h.format != HEAT_LOG_FORMAT)
        break;
      _first = before;
      _count++;
    }
    _sectors = sectors;
    _end = (_count - 1) * HEAT_LOG_SECTOR + (cursor - newest * HEAT_LOG_SECTOR);
  }

  // The next good record, or null at the end. Valid until the next call.
  const uint8_t *next()
  {
    while (_at < _end)
    {
      const uint32_t block = _at / sizeof(_buf), at = _at % sizeof(_buf);
      if (block != _block)
      {
        const uint32_t sector = (_first + _at / HEAT_LOG_SECTOR) % _sectors;
        _ok = _flash.read(sector * HEAT_LOG_SECTOR + block * sizeof(_buf) % HEAT_LOG_SECTOR, _buf, sizeof(_buf));
        _block = block;
      }
      _at += HEAT_LOG_SLOT;
      if (_ok && (_buf[at] == HEAT_REC_DECISION || _buf[at] == HEAT_REC_EVENT) && heat_log_good(_buf + at))
        return _buf + at;
    }
    return nullptr;
  }

  // Of the record last returned, to come back to it.
  uint32_t place() const { return _at - HEAT_LOG_SLOT; }
  void go_to(uint32_t place) { _at = place; }

private:
  LogFlash &_flash;
  uint32_t _first = 0, _count = 0, _sectors = 0, _at = 0, _end = 0;
  uint32_t _block = UINT32_MAX;
  bool _ok = false;
  uint8_t _buf[512];
};

class Painter
{
public:
  Painter(time_t now, HeatChart *out) : _now(now), _out(out)
  {
    struct tm today;
    localtime_r(&now, &today);
    for (int i = 0; i <= HEAT_CHART_DAYS; i++)
    {
      struct tm t = {};
      t.tm_year = today.tm_year;
      t.tm_mon = today.tm_mon;
      t.tm_mday = today.tm_mday - (HEAT_CHART_DAYS - 1) + i;
      t.tm_isdst = -1;
      _midnight[i] = mktime(&t);
    }
  }

  // In whole seconds: some of these processors have no floating point.
  void paint(int64_t from, int64_t to, int16_t target_x10, bool on)
  {
    if (to > _now)
      to = _now;
    if (to <= from)
      return;
    for (int i = minute(from), end = minute(to); i < end; i++)
    {
      _out->target_x10[i] = target_x10;
      _out->on[i] = on;
    }
    for (int i = HEAT_CHART_DAYS - 1; i >= 0 && from < _midnight[i + 1]; i--)
    {
      if (to <= _midnight[i])
        continue;
      _known[i] = true;
      if (on)
        _on_s[i] += (int32_t)(min64(to, _midnight[i + 1]) - max64(from, _midnight[i]));
    }
  }

  uint8_t day(int i) const
  {
    return _known[i] ? (uint8_t)min64((_on_s[i] + 180) / 360, HEAT_NO_DAY - 1) : HEAT_NO_DAY;
  }

private:
  const int64_t _now;
  HeatChart *_out;
  int64_t _midnight[HEAT_CHART_DAYS + 1];
  bool _known[HEAT_CHART_DAYS] = {};
  int32_t _on_s[HEAT_CHART_DAYS] = {};

  // The first minute whose middle is not before `at`: a minute is what its middle was.
  int minute(int64_t at) const
  {
    const int64_t s = at - (_now - HEAT_CHART_MINUTES * 60 + 30);
    return s <= 0 ? 0 : s > HEAT_CHART_MINUTES * 60 ? HEAT_CHART_MINUTES : ((int)s + 59) / 60;
  }
};

// What the heater was last told and can be expected to follow.
struct Heater {
  bool on = false;
  int64_t told = 0;

  void order(uint8_t packed, int64_t at)
  {
    const HeatOrder o = (HeatOrder)(packed >> 4);
    if (o == HeatOrder::None || (RadioResult)(packed & 15) != RadioResult::Ok)
      return;
    on = o == HeatOrder::On || o == HeatOrder::Level || o == HeatOrder::OnKeepAlive;
    told = at;
  }
};

} // namespace

static void replay(Records &records, Painter &painter, const HeatLogState &log, time_t now)
{
  const uint32_t nowhere = UINT32_MAX;
  bool dated = false;         // the offset is known for this run between power losses
  int64_t offset_ms = 0;      // wall clock minus controller clock
  uint32_t undated = nowhere; // the first record of this run that had to wait for it
  uint32_t last_clock = 0;
  int16_t target = HEAT_NO_TARGET, eco = HEAT_NO_TARGET; // centi
  Heater heater;
  // The last decision: what it was holding, until the next one.
  bool open = false;
  int64_t since = 0;
  int16_t held = HEAT_NO_TARGET;

  // What the radio did at the last decision is known only now.
  auto close = [&](int64_t at, uint8_t order) {
    // Sent during a pause of the log, at `at` at the latest.
    heater.order(order, open ? since : at);
    if (!open)
      return;
    const int64_t to = min64(at, since + HOLDS_S);
    const int64_t on_to = heater.on ? min64(to, heater.told + HOLDS_S) : since;
    painter.paint(since, on_to, held, true);
    painter.paint(max64(since, on_to), to, held, false);
    open = false;
  };

  while (const uint8_t *raw = records.next())
  {
    HeatLogEvent e;
    memcpy(&e, raw, sizeof(e));
    const bool event = e.type == HEAT_REC_EVENT;
    const HeatEvent kind = event ? (HeatEvent)e.kind : HeatEvent::Restart;
    // A pause hides the restarts during it, so it may hide a power loss. The settings
    // and the clock, if set, are logged again after either.
    const bool anew = event && ((kind == HeatEvent::Restart && e.data[0] == POWER_ON) || kind == HeatEvent::Resumed);
    if (e.clock_s < last_clock || anew)
    {
      // The power was lost. How long for is not known until the clock is set.
      open = dated = false;
      undated = nowhere;
      target = HEAT_NO_TARGET;
      heater = Heater();
    }
    last_clock = e.clock_s;
    if (anew)
      continue; // nothing to show, and never to be gone back to

    if (event && kind == HeatEvent::Clock)
    {
      memcpy(&offset_ms, e.data, sizeof(offset_ms));
      dated = true;
      if (undated != nowhere)
      {
        // It holds for the records before it too: once more, with dates.
        records.go_to(undated);
        undated = nowhere;
        last_clock = 0;
        continue;
      }
    }
    if (!dated)
    {
      if (undated == nowhere)
        undated = records.place();
      continue;
    }
    const int64_t at = (e.clock_s * 1000LL + offset_ms) / 1000;

    if (!event)
    {
      HeatLogDecision d;
      memcpy(&d, raw, sizeof(d));
      close(at, d.order);
      const bool holding = (d.flags >> HEAT_F_LIMIT_SHIFT & 3) == PI_HOLDING_ECO;
      held = holding && eco != HEAT_NO_TARGET && target != HEAT_NO_TARGET && eco < target ? eco : target;
      held = held == HEAT_NO_TARGET ? held : (int16_t)((held + (held < 0 ? -5 : 5)) / 10);
      since = at;
      open = true;
      continue;
    }
    switch (kind)
    {
      case HeatEvent::Targets:
        memcpy(&eco, e.data + 2, sizeof(eco));
        break;
      case HeatEvent::Target:
        memcpy(&target, e.data, sizeof(target));
        break;
      case HeatEvent::Restart:  // and the controller decides again at once
      case HeatEvent::Shutdown: // the last decision of this run
        close(at, 0);
        break;
      default:
        break;
    }
  }
  // During a pause the last decision in the log is not the last one made.
  if (dated && !log.paused_until_s)
    close(now, log.order);
}

void heat_history_read(LogFlash &flash, HeatLogState &log, int64_t clock_s, time_t now,
                       HeatDayCache &cache, HeatChart *out)
{
  heat_history_clear(out);
  struct tm t;
  localtime_r(&now, &t);
  const uint32_t today = (uint32_t)(t.tm_year * 400 + t.tm_yday);
  const bool month = cache.today != today;
  const int64_t span_s = month ? (int64_t)HEAT_CHART_DAYS * 86400 : 86400;

  Painter painter(now, out);
  Records records(flash, log, clock_s, span_s + MARGIN_S);
  replay(records, painter, log, now);

  if (month)
  {
    for (int i = 0; i < HEAT_CHART_DAYS - 1; i++)
      cache.day[i] = painter.day(i);
    cache.today = today;
  }
  memcpy(out->day, cache.day, sizeof(cache.day));
  out->day[HEAT_CHART_DAYS - 1] = painter.day(HEAT_CHART_DAYS - 1);
}

#endif // USE_HEATER_CONTROL
