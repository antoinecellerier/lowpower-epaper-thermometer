#include "HeatConfig.h"
#ifdef USE_HEATER_CONTROL

#include "Crc32.h"
#include "HeatLog.h"
#include "HeatLoop.h"
#include <math.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>

#define HEAT_LOG_MAGIC 0x474C5448 // "HTLG"

static_assert(sizeof(HeatLogSector) == HEAT_LOG_SLOT && sizeof(HeatLogDecision) == HEAT_LOG_SLOT &&
                  sizeof(HeatLogEvent) == HEAT_LOG_SLOT,
              "every record is one slot");

// The archive's checksum.
static uint16_t slot_crc(const uint8_t *slot) { return crc16_of(slot, HEAT_LOG_SLOT - 2); }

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
  uint8_t next[HEAT_LOG_SLOT];
  const uint32_t count = _flash.size() / HEAT_LOG_SECTOR;

  // The position kept in RTC memory, if flash agrees that it is the end.
  const uint32_t at = _s.cursor;
  if (at > HEAT_LOG_SLOT && at <= count * HEAT_LOG_SECTOR && at % HEAT_LOG_SLOT == 0 &&
      sector((at - 1) / HEAT_LOG_SECTOR, &h) && h.format == HEAT_LOG_FORMAT)
  {
    const uint32_t seq = h.seq;
    if (at % HEAT_LOG_SECTOR == 0 ? !sector(at / HEAT_LOG_SECTOR % count, &h) || h.seq < seq
                                  : _flash.read(at, next, sizeof(next)) && blank(next))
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
  HeatLogBlocks<256> blocks(_flash);
  for (const uint32_t start = end.cursor - HEAT_LOG_SECTOR; end.cursor > start; end.cursor -= HEAT_LOG_SLOT)
  {
    const uint8_t *slot = blocks.slot(end.cursor - HEAT_LOG_SLOT);
    if (!slot)
      return full;
    if (!blank(slot))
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

// Out of line, so that its buffer is off the stack before the record is written.
__attribute__((noinline)) static int restarts_before(LogFlash &flash, uint32_t end, uint32_t size)
{
  HeatLogBlocks<256> blocks(flash);
  int restarts = 0;
  for (uint32_t back = 1; back <= HEAT_LOG_LOOP_RECORDS; back++)
  {
    const uint8_t *rec = blocks.slot((end + size - back * HEAT_LOG_SLOT) % size);
    if (!rec || !heat_log_good(rec) || rec[0] != HEAT_REC_EVENT || rec[1] != (uint8_t)HeatEvent::Restart)
      continue;
    const uint8_t reason = rec[offsetof(HeatLogEvent, data)];
    restarts += reason != HEAT_RESET_USB && reason != HEAT_RESET_JTAG;
  }
  return restarts;
}

// Judged from the records themselves: a counter in RTC memory would restart with
// the board.
void HeatLog::restart(int64_t now_s, const uint8_t data[8])
{
  const uint32_t size = _flash.size() / HEAT_LOG_SECTOR * HEAT_LOG_SECTOR;
  if (size >= 2 * HEAT_LOG_SECTOR && restarts_before(_flash, find().cursor, size) >= HEAT_LOG_LOOP_RESTARTS)
    _s.paused_until_s = (uint32_t)now_s + HEAT_LOG_PAUSE_S;
  event(now_s, HeatEvent::Restart, data, 8);
}

HeatLogRecords::HeatLogRecords(LogFlash &flash, HeatLogState &state, int64_t clock_s, int64_t span_s)
    : _blocks(flash)
{
  HeatLog log(flash, state);
  uint32_t cursor;
  HeatLogSector h;
  if (!log.newest(&cursor, &h))
    return;
  const uint32_t sectors = flash.size() / HEAT_LOG_SECTOR;
  const uint32_t newest = (cursor - 1) / HEAT_LOG_SECTOR, seq = h.seq;
  uint32_t count = 1;
  _first = newest;
  // Time a board was off is not in the clocks, so this goes back too far, if at all.
  int64_t age = 0, after = clock_s;
  while (true)
  {
    HeatLogEvent e; // the clock is at the same place in every record
    const uint8_t *first = _blocks.slot(_first * HEAT_LOG_SECTOR + HEAT_LOG_SLOT);
    if (first && heat_log_good(first))
    {
      memcpy(&e, first, sizeof(e));
      age += (int64_t)e.clock_s <= after ? after - e.clock_s : 0;
      after = e.clock_s;
    }
    const uint32_t before = (_first + sectors - 1) % sectors;
    if (age >= span_s || count == sectors || !log.sector(before, &h) || h.seq != seq - count ||
        h.format != HEAT_LOG_FORMAT)
      break;
    _first = before;
    count++;
  }
  _sectors = sectors;
  _end = (count - 1) * HEAT_LOG_SECTOR + (cursor - newest * HEAT_LOG_SECTOR);
}

const uint8_t *HeatLogRecords::next()
{
  while (_at < _end)
  {
    const uint8_t *slot = _blocks.slot((_first + _at / HEAT_LOG_SECTOR) % _sectors * HEAT_LOG_SECTOR +
                                       _at % HEAT_LOG_SECTOR);
    _at += HEAT_LOG_SLOT;
    if (slot && (slot[0] == HEAT_REC_DECISION || slot[0] == HEAT_REC_EVENT) && heat_log_good(slot))
      return slot;
  }
  return nullptr;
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

// The block of settings, a record at a time: the firmware version first.
template <typename F> static void settings_events(const HeatLogSettings &c, F &&emit)
{
  char build[8] = {};
  const char *dash = strchr(c.build, '-');
  const size_t len = dash ? (size_t)(dash - c.build) : strlen(c.build);
  memcpy(build, c.build, len < 7 ? len : 7);
  build[7] = dash ? '+' : 0;
  emit(HeatEvent::Build, build, sizeof(build));

  const int16_t targets[4] = {heat_centi(c.heat.schedule.comfort_c), heat_centi(c.heat.schedule.eco_c),
                              heat_centi(c.heat.max_c), (int16_t)c.sample_s};
  emit(HeatEvent::Targets, targets, sizeof(targets));
  uint8_t schedule[8] = {};
  memcpy(schedule, &c.heat.schedule.start_min, 2);
  memcpy(schedule + 2, &c.heat.schedule.end_min, 2);
  schedule[4] = c.heat.real_address;
  emit(HeatEvent::Schedule, schedule, sizeof(schedule));
  uint8_t number = 0;
  pi_config_fields(c.heat.control, [&](const char *, auto value) {
    uint8_t data[8] = {number++};
    const float f = (float)value;
    memcpy(data + 4, &f, sizeof(f));
    emit(HeatEvent::Setting, data, sizeof(data));
  });
}

void HeatRecorder::settings(int64_t now_s)
{
  settings_events(_c, [&](HeatEvent kind, const void *data, size_t n) { _log.event(now_s, kind, data, n); });
}

// The clock of the newest block of settings among the last records, if it is the
// one this build would write, else -1. Out of line: its buffers are on the stack
// only while it runs.
__attribute__((noinline)) static int64_t same_settings(LogFlash &flash, uint32_t end, uint32_t size,
                                                       const HeatLogSettings &c)
{
  HeatLogEvent want[HEAT_LOG_SETTINGS_RECORDS] = {};
  int n = 0;
  settings_events(c, [&](HeatEvent kind, const void *data, size_t len) {
    if (n < HEAT_LOG_SETTINGS_RECORDS)
    {
      want[n].kind = (uint8_t)kind;
      memcpy(want[n].data, data, len);
    }
    n++;
  });
  if (n != HEAT_LOG_SETTINGS_RECORDS)
    return -1;

  HeatLogBlocks<256> blocks(flash);
  uint32_t after = UINT32_MAX; // the clock of the record after this one
  for (uint32_t back = 1; back <= HEAT_LOG_LOOP_RECORDS; back++)
  {
    uint32_t at = (end + size - back * HEAT_LOG_SLOT) % size;
    const uint8_t *rec = blocks.slot(at);
    if (!rec || !heat_log_good(rec) || (rec[0] != HEAT_REC_EVENT && rec[0] != HEAT_REC_DECISION))
      continue;
    // A power loss since: the new run gets its own, as a reader starts a run there.
    uint32_t clock_s;
    memcpy(&clock_s, rec + offsetof(HeatLogEvent, clock_s), sizeof(clock_s));
    if (clock_s > after || (rec[0] == HEAT_REC_EVENT && rec[1] == (uint8_t)HeatEvent::Restart &&
                            rec[offsetof(HeatLogEvent, data)] == HEAT_RESET_POWER_ON))
      return -1;
    after = clock_s;
    if (rec[0] != HEAT_REC_EVENT || rec[1] != (uint8_t)HeatEvent::Build)
      continue;
    HeatLogEvent first;
    memcpy(&first, rec, sizeof(first));
    for (int i = 0; i < n; i++)
    {
      rec = at == end ? nullptr : blocks.slot(at);
      if (!rec || !heat_log_good(rec) || rec[0] != HEAT_REC_EVENT || rec[1] != want[i].kind ||
          memcmp(rec + offsetof(HeatLogEvent, data), want[i].data, sizeof(want[i].data)))
        return -1;
      at = (at + HEAT_LOG_SLOT) % size;
      if (at % HEAT_LOG_SECTOR == 0)
        at += HEAT_LOG_SLOT; // a sector's header
    }
    return first.clock_s;
  }
  return -1;
}

int64_t HeatLog::settings_at(const HeatLogSettings &c)
{
  const uint32_t size = _flash.size() / HEAT_LOG_SECTOR * HEAT_LOG_SECTOR;
  return size >= 2 * HEAT_LOG_SECTOR ? same_settings(_flash, find().cursor, size, c) : -1;
}

void HeatRecorder::decided(int64_t now_s, bool reading_ok, int16_t centi, float target_c,
                           const HeatRequest &request, const PiState &control, bool changed)
{
  const uint32_t clock_s = (uint32_t)now_s;
  if (clock_s < _s.paused_until_s)
    return; // whatever is due stays due
  const bool resumed = _s.paused_until_s != 0;
  if (resumed)
    _log.event(now_s, HeatEvent::Resumed);
  _s.paused_until_s = 0;
  // Once a day, as the ring overwrites the ones before.
  bool due = clock_s >= _s.settings_due_s || _s.settings_due_s - clock_s > HEAT_LOG_SETTINGS_S;
  // A restart forgot when they were logged. The same ones just before, on a clock
  // that went on, are not written again: a crash loop then costs a few records a
  // boot. After a pause they are, for whoever reads from there.
  if (due && !_s.settings_due_s && !resumed)
  {
    const int64_t at = _log.settings_at(_c);
    if (at >= 0 && at <= now_s && now_s - at < HEAT_LOG_SETTINGS_S)
    {
      _s.settings_due_s = (uint32_t)at + HEAT_LOG_SETTINGS_S;
      due = false;
    }
  }
  if (due)
  {
    settings(now_s);
    _s.settings_due_s = clock_s + HEAT_LOG_SETTINGS_S;
  }
  const int64_t offset = _w.wall_ms - now_s * 1000;
  if (_w.wall_ms && (due || llabs(offset - _s.offset_ms) > HEAT_LOG_CLOCK_MS))
  {
    _log.event(now_s, HeatEvent::Clock, &offset, sizeof(offset));
    _s.offset_ms = offset;
  }
  const int16_t target[2] = {heat_centi(target_c), heat_centi(control.held_c)};
  if (due || memcmp(target, _s.target, sizeof(target)))
    _log.event(now_s, HeatEvent::Target, target, sizeof(target));
  memcpy(_s.target, target, sizeof(target));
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
