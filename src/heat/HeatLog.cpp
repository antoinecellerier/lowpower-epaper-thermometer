#include "HeatConfig.h"
#ifdef USE_HEATER_CONTROL

#include "HeatLog.h"
#include "HeatLoop.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

#define HEAT_LOG_MAGIC 0x474C5448 // "HTLG"

static_assert(sizeof(HeatLogSector) == HEAT_LOG_SLOT && sizeof(HeatLogDecision) == HEAT_LOG_SLOT &&
                  sizeof(HeatLogEvent) == HEAT_LOG_SLOT,
              "every record is one slot");

// The archive's: a CRC-32 (zlib) folded to 16 bits.
static uint16_t slot_crc(const uint8_t *slot)
{
  uint32_t c = 0xFFFFFFFF;
  for (int i = 0; i < HEAT_LOG_SLOT - 2; i++)
  {
    c ^= slot[i];
    for (int k = 0; k < 8; k++)
      c = c >> 1 ^ (c & 1 ? 0xEDB88320 : 0);
  }
  c = ~c;
  return (uint16_t)(c ^ c >> 16);
}

static bool blank(const uint8_t *slot)
{
  for (int i = 0; i < HEAT_LOG_SLOT; i++)
    if (slot[i] != 0xFF)
      return false;
  return true;
}

bool heat_log_good(const void *slot)
{
  uint16_t crc;
  memcpy(&crc, (const uint8_t *)slot + HEAT_LOG_SLOT - 2, 2);
  return crc == slot_crc((const uint8_t *)slot);
}

bool HeatLog::sector(uint32_t index, HeatLogSector *out)
{
  return _flash.read(index * HEAT_LOG_SECTOR, out, sizeof(*out)) && heat_log_good(out) &&
         out->type == HEAT_REC_SECTOR && out->magic == HEAT_LOG_MAGIC;
}

// On a sector boundary, the sector that starts there has to be opened first.
HeatLog::Place HeatLog::find()
{
  HeatLogSector h;
  uint8_t buf[256];
  static_assert(sizeof(buf) % HEAT_LOG_SLOT == 0 && HEAT_LOG_SECTOR % sizeof(buf) == 0, "whole slots");
  const uint32_t count = _flash.size() / HEAT_LOG_SECTOR;

  // The position kept in RTC memory, if flash agrees that it is the end.
  const uint32_t at = _s.cursor;
  if (at > HEAT_LOG_SLOT && at <= count * HEAT_LOG_SECTOR && at % HEAT_LOG_SLOT == 0 &&
      sector((at - 1) / HEAT_LOG_SECTOR, &h) && h.format == HEAT_LOG_FORMAT)
  {
    const uint32_t seq = h.seq;
    if (at % HEAT_LOG_SECTOR == 0 ? !sector(at / HEAT_LOG_SECTOR % count, &h) || h.seq < seq
                                  : _flash.read(at, buf, HEAT_LOG_SLOT) && blank(buf))
      return {at, seq};
  }

  // Otherwise the newest sector, and in it the first slot with only blank ones
  // after it: a write cut short leaves one that is neither blank nor good.
  Place end = {0, 0};
  uint8_t format = 0;
  for (uint32_t i = 0; i < count; i++)
    if (sector(i, &h) && h.seq > end.seq)
    {
      end = {(i + 1) * HEAT_LOG_SECTOR, h.seq};
      format = h.format;
    }
  // One of another format is left to be overwritten in its turn.
  if (format != HEAT_LOG_FORMAT)
    return end;
  const Place full = end;
  for (int chunk = HEAT_LOG_SECTOR / sizeof(buf); chunk > 0; chunk--)
  {
    if (!_flash.read(end.cursor - sizeof(buf), buf, sizeof(buf)))
      return full;
    for (int i = sizeof(buf) - HEAT_LOG_SLOT; i >= 0; i -= HEAT_LOG_SLOT, end.cursor -= HEAT_LOG_SLOT)
      if (!blank(buf + i))
        return end;
  }
  return end;
}

bool HeatLog::newest(uint32_t *cursor, HeatLogSector *out)
{
  if (_flash.size() < 2 * HEAT_LOG_SECTOR)
    return false;
  *cursor = find().cursor;
  return *cursor && sector((*cursor - 1) / HEAT_LOG_SECTOR, out) && out->format == HEAT_LOG_FORMAT;
}

HeatLogResult HeatLog::append(uint8_t *record)
{
  const uint32_t size = _flash.size() / HEAT_LOG_SECTOR * HEAT_LOG_SECTOR;
  if (size < 2 * HEAT_LOG_SECTOR)
    return HeatLogResult::NoArea;
  uint32_t clock_s;
  memcpy(&clock_s, record + offsetof(HeatLogDecision, clock_s), sizeof(clock_s));
  if (clock_s < _s.paused_until_s)
    return HeatLogResult::Paused;
  const uint16_t crc = slot_crc(record);
  memcpy(record + HEAT_LOG_SLOT - 2, &crc, 2);

  Place at = find();
  if (at.cursor % HEAT_LOG_SECTOR == 0)
  {
    at.cursor %= size;
    _s.cursor = 0;
    HeatLogSector h = {HEAT_REC_SECTOR, HEAT_LOG_FORMAT, HEAT_LOG_MAGIC, at.seq + 1, 0, 0};
    h.crc = slot_crc((const uint8_t *)&h);
    if (!_flash.erase_sector(at.cursor) || !_flash.write(at.cursor, &h, sizeof(h)))
      return HeatLogResult::Io;
    at.cursor += HEAT_LOG_SLOT;
  }
  uint8_t back[HEAT_LOG_SLOT];
  const bool ok = _flash.write(at.cursor, record, HEAT_LOG_SLOT) && _flash.read(at.cursor, back, sizeof(back)) &&
                  memcmp(back, record, sizeof(back)) == 0;
  _s.cursor = at.cursor + HEAT_LOG_SLOT;
  return ok ? HeatLogResult::Ok : HeatLogResult::Io;
}

// Judged from the records themselves: a counter in RTC memory would restart with
// the board.
void HeatLog::restart(int64_t now_s, const uint8_t data[8])
{
  const uint32_t size = _flash.size() / HEAT_LOG_SECTOR * HEAT_LOG_SECTOR;
  uint8_t rec[HEAT_LOG_SLOT];
  int restarts = 0;
  if (size >= 2 * HEAT_LOG_SECTOR)
  {
    const uint32_t end = find().cursor + size;
    for (uint32_t back = 1; back <= HEAT_LOG_LOOP_RECORDS; back++)
      restarts += _flash.read((end - back * HEAT_LOG_SLOT) % size, rec, sizeof(rec)) && heat_log_good(rec) &&
                  rec[0] == HEAT_REC_EVENT && rec[1] == (uint8_t)HeatEvent::Restart;
  }
  if (restarts >= HEAT_LOG_LOOP_RESTARTS)
    _s.paused_until_s = (uint32_t)now_s + HEAT_LOG_PAUSE_S;
  event(now_s, HeatEvent::Restart, data, 8);
}

void HeatLog::event(int64_t now_s, HeatEvent kind, const void *data, size_t n)
{
  HeatLogEvent e = {HEAT_REC_EVENT, (uint8_t)kind, (uint32_t)now_s, {}, 0};
  if (n)
    memcpy(e.data, data, n < sizeof(e.data) ? n : sizeof(e.data));
  _s.result = (uint8_t)append((uint8_t *)&e);
}

void HeatLog::decision(HeatLogDecision &record)
{
  _s.result = (uint8_t)append((uint8_t *)&record);
}

void HeatRecorder::settings(int64_t now_s)
{
  char build[8] = {};
  const char *dash = strchr(_c.build, '-');
  const size_t len = dash ? (size_t)(dash - _c.build) : strlen(_c.build);
  memcpy(build, _c.build, len < 7 ? len : 7);
  build[7] = dash ? '+' : 0;
  _log.event(now_s, HeatEvent::Build, build, sizeof(build));

  const PiConfig &p = _c.control;
  const int16_t targets[4] = {heat_centi(_c.schedule.comfort_c), heat_centi(_c.schedule.eco_c),
                              heat_centi(_c.max_c), (int16_t)_c.sample_s};
  _log.event(now_s, HeatEvent::Targets, targets, sizeof(targets));
  const uint16_t hours[4] = {_c.schedule.start_min, _c.schedule.end_min, p.cycle_s,
                             (uint16_t)((uint8_t)p.min_on_s | (uint8_t)p.min_off_s << 8)};
  _log.event(now_s, HeatEvent::Hours, hours, sizeof(hours));
  const uint16_t control[4] = {(uint16_t)heat_centi(p.band_c), p.integral_s,
                               (uint16_t)(p.full_percent | p.eco_percent << 8),
                               (uint16_t)((uint8_t)heat_centi(p.progress_c) | (uint8_t)heat_centi(p.cooled_c) << 8)};
  _log.event(now_s, HeatEvent::Control, control, sizeof(control));
  const uint16_t limits[4] = {(uint16_t)(p.max_full_s / 60), (uint16_t)(p.max_total_s / 60),
                              (uint16_t)(p.retry_s / 60), _c.real_address};
  _log.event(now_s, HeatEvent::Limits, limits, sizeof(limits));
}

void HeatRecorder::decided(int64_t now_s, bool reading_ok, int16_t centi, float target_c,
                           const HeatRequest &request, const PiState &control, bool changed)
{
  const uint32_t clock_s = (uint32_t)now_s;
  if (clock_s < _s.paused_until_s)
    return; // whatever is due stays due
  if (_s.paused_until_s)
    _log.event(now_s, HeatEvent::Resumed);
  _s.paused_until_s = 0;
  // Once a day, as the ring overwrites the ones before.
  const bool due = clock_s >= _s.settings_due_s || _s.settings_due_s - clock_s > HEAT_LOG_SETTINGS_S;
  if (due)
  {
    settings(now_s);
    _s.settings_due_s = clock_s + HEAT_LOG_SETTINGS_S;
  }
  const int64_t offset = _w.wall_ms - now_s * 1000;
  if (_w.wall_ms && (due || llabs(offset - _s.offset_ms) > 1000))
  {
    _log.event(now_s, HeatEvent::Clock, &offset, sizeof(offset));
    _s.offset_ms = offset;
  }
  const int16_t target = heat_centi(target_c);
  if (due || target != _s.target)
    _log.event(now_s, HeatEvent::Target, &target, sizeof(target));
  _s.target = target;
  if (_s.sensor_id)
    _log.event(now_s, HeatEvent::Sensor, &_s.sensor_id, 1);
  _s.sensor_id = 0;

  uint8_t flags = control.stalled << HEAT_F_LIMIT_SHIFT;
  flags |= request.demand == HeatDemand::On ? HEAT_F_ON : 0;
  flags |= reading_ok ? HEAT_F_READING : 0;
  // On USB there is a step every few seconds: one that says nothing new is left
  // out, which does not change a replay.
  if (!due && !changed && !_s.order && flags == _s.flags && abs(centi - _s.centi) < 10 &&
      clock_s >= _s.logged_s && clock_s - _s.logged_s < 60)
    return;
  _s.flags = flags;
  _s.centi = centi;
  _s.logged_s = clock_s;

  flags |= control.cycle_start_s == now_s ? HEAT_F_CYCLE : 0;
  flags |= _s.refreshes != _w.refreshes ? HEAT_F_REDRAW : 0;
  flags |= _w.cause << HEAT_F_WAKE_SHIFT;
  HeatLogDecision d = {HEAT_REC_DECISION, flags, clock_s, centi, control.on_s,
                       (uint16_t)lroundf(control.integral * 65535), _s.awake, _s.order, 0};
  _log.decision(d);
  _s.refreshes = _w.refreshes;
  _s.order = 0;
}

void HeatRecorder::sent(const LinkReport &report)
{
  if (report.tried)
    _s.order = (uint8_t)report.order << 4 | (uint8_t)report.result;
}

#endif // USE_HEATER_CONTROL
