#pragma once
#include "HeatController.h"
#include "HeatLink.h"
#include "HeatSchedule.h"
#include "PiController.h"
#include "X2dLink.h"

// What the heating did, kept in its own flash area so that a run on battery can be
// reviewed and replayed afterwards. Decoded by tools/heatlog.py, which must change
// with anything here. Portable: the flash is behind LogFlash.
//
// A ring, the oldest sector overwritten first.

#define HEAT_LOG_SECTOR 4096
#define HEAT_LOG_SLOT 16
#define HEAT_LOG_FORMAT 2
// A board on a flat pack restarts over and over, and must not write over the run
// that ended that way: this many restarts in the last so many records, and nothing
// is written until the board has run for the pause. Resets a host asks for do not
// count. A boot writes about 20 with the settings, 4 when the same ones are there.
#define HEAT_LOG_LOOP_RESTARTS 8
#define HEAT_LOG_LOOP_RECORDS 256
#define HEAT_LOG_PAUSE_S 3600

// The settings, the clock offset and the target are logged again this often.
#define HEAT_LOG_SETTINGS_S 86400
// Records in that block: version, targets, schedule and each controller setting.
#define HEAT_LOG_SETTINGS_RECORDS 15
// The clock offset is logged when it moves by more than this. The charts have a
// minute to a column, and on USB the two clocks drift a second apart every few
// minutes.
#define HEAT_LOG_CLOCK_MS 30000

#define HEAT_RESET_POWER_ON 1 // ESP_RST_POWERON, in the data of HeatEvent::Restart
// Resets a host asks for, by flashing or opening the port: no sign of a loop.
// On the XIAO C6 both restart as ESP_RST_USB, boot banner `rst:0x15
// (USB_UART_HPSYS)`: the heat log of 2026-12-20 holds them as reason=usb
// (docs/heater-control-validation.md, overnight on USB).
#define HEAT_RESET_USB 11  // ESP_RST_USB
#define HEAT_RESET_JTAG 12 // ESP_RST_JTAG

class LogFlash
{
public:
  virtual uint32_t size() = 0; // 0: there is no such area
  virtual bool read(uint32_t off, void *dst, size_t n) = 0;
  virtual bool write(uint32_t off, const void *src, size_t n) = 0;
  virtual bool erase_sector(uint32_t off) = 0;
};

enum class HeatLogResult : uint8_t { Ok = 0, NoArea, Io, Paused };

// --- on flash: 16-byte slots, little-endian, a CRC in the last two bytes -------

enum : uint8_t { HEAT_REC_SECTOR = 1, HEAT_REC_DECISION = 2, HEAT_REC_EVENT = 3 }; // never 0xFF

// Slot 0 of every sector. The highest sequence number is the one being written.
struct __attribute__((packed)) HeatLogSector {
  uint8_t type;
  uint8_t format;
  uint32_t magic;
  uint32_t seq;
  uint32_t reserved;
  uint16_t crc;
};

enum : uint8_t {
  HEAT_F_ON = 0x01,
  HEAT_F_CYCLE = 0x02,   // a new cycle starts here
  HEAT_F_READING = 0x04, // the reading was good
  HEAT_F_LIMIT_SHIFT = 3, // two bits, PI_FOLLOWS and so on
  HEAT_F_REDRAW = 0x20,  // the screen was redrawn since the last record
  HEAT_F_WAKE_SHIFT = 6, // two bits, a WakeCode (Display.h)
};

// One controller step, written before the radio is used.
struct __attribute__((packed)) HeatLogDecision {
  uint8_t type;
  uint8_t flags;
  uint32_t clock_s; // the controller's clock, as in every record
  int16_t centi;
  uint16_t on_s;
  uint16_t integral; // of 65535
  uint8_t awake;     // the previous wake, in tenths of a second, 255 and over
  uint8_t order;     // sent since the last record: HeatOrder << 4 | RadioResult
  uint16_t crc;
};

enum class HeatEvent : uint8_t {
  Restart = 1,  // u8 reset reason, u8 crash stage, u8 controller state kept, u8, u32 crash address
  Build = 2,    // 8 characters of the git hash, '+' last if modified
  Targets = 3,  // i16 comfort, eco, max (centi), u16 sample period
  Schedule = 4, // u16 comfort start, end (minutes), u8 a real address
  Setting = 5,  // u8 its place in pi_config_fields(), 3 unused, f32 its value
  Clock = 6,    // i64 wall clock minus controller clock, ms
  Target = 7,   // i16 the target from here on, i16 the one held: eco while waiting (centi)
  Sensor = 8,   // u8 the identity an unknown chip gave
  Shutdown = 9,
  Resumed = 10, // after a pause: the decisions made during it are missing
};

struct __attribute__((packed)) HeatLogEvent {
  uint8_t type;
  uint8_t kind;
  uint32_t clock_s;
  uint8_t data[8];
  uint16_t crc;
};

// --- writing -----------------------------------------------------------------

// Survives deep sleep only. All-zero is a valid clean state; the position is then
// found again on flash.
struct HeatLogState {
  int64_t offset_ms;
  uint32_t cursor;         // next slot, 0 unknown
  uint32_t paused_until_s;
  uint32_t settings_due_s; // when to repeat the settings
  uint32_t logged_s;
  uint32_t refreshes;
  int16_t target[2]; // as last logged: asked, held
  int16_t centi;
  uint8_t flags;
  uint8_t awake;
  uint8_t order;
  uint8_t sensor_id; // an unknown one, not logged yet
  uint8_t result;    // HeatLogResult of the last write
};

// Whether the checksum of a slot is right. Everything read back is untrusted.
bool heat_log_good(const void *slot);

// Slots read back a block at a time: the calls cost more than the bytes. The
// buffer is on the main task's stack, so each reader picks its size.
template <size_t N> class HeatLogBlocks
{
  static_assert(N % HEAT_LOG_SLOT == 0 && HEAT_LOG_SECTOR % N == 0, "whole slots");

public:
  explicit HeatLogBlocks(LogFlash &flash) : _flash(flash) {}
  // The slot at `off` in the area, or null if the flash refused. Valid until the
  // next call.
  const uint8_t *slot(uint32_t off)
  {
    if (off / N != _block)
    {
      _block = off / N;
      _ok = _flash.read(_block * N, _buf, N);
    }
    return _ok ? _buf + off % N : nullptr;
  }

private:
  LogFlash &_flash;
  uint32_t _block = UINT32_MAX;
  bool _ok = false;
  uint8_t _buf[N];
};

struct HeatLogSettings;

class HeatLog
{
public:
  HeatLog(LogFlash &flash, HeatLogState &state) : _flash(flash), _s(state) {}

  void restart(int64_t now_s, const uint8_t data[8]); // the data of HeatEvent::Restart
  void event(int64_t now_s, HeatEvent kind, const void *data = nullptr, size_t n = 0);
  void decision(HeatLogDecision &record);
  // The clock of the newest block of settings among the last records, if it holds
  // these, else -1.
  int64_t settings_at(const HeatLogSettings &settings);

private:
  friend class HeatLogRecords;
  // Where the log ends, with the header of the sector that holds its last record.
  // False if there is none.
  bool newest(uint32_t *cursor, HeatLogSector *out);
  bool sector(uint32_t index, HeatLogSector *out);

  struct Place {
    uint32_t cursor; // the next slot
    uint32_t seq;    // of the newest sector, 0 if none
  };
  Place find();
  HeatLogResult append(uint8_t *record);

  LogFlash &_flash;
  HeatLogState &_s;
};

// The good records of the newest sectors, in the order they were written: those of
// about the last `span_s` seconds of the controller's clock before `clock_s`, or
// more. Stops at a sector out of sequence or of another format.
class HeatLogRecords
{
public:
  HeatLogRecords(LogFlash &flash, HeatLogState &state, int64_t clock_s, int64_t span_s);

  // The next good record, or null at the end. Valid until the next call.
  const uint8_t *next();
  // Of the record last returned, to come back to it.
  uint32_t place() const { return _at - HEAT_LOG_SLOT; }
  void go_to(uint32_t place) { _at = place; }

private:
  HeatLogBlocks<512> _blocks; // a redraw reads a day or so
  uint32_t _first = 0, _sectors = 0, _at = 0, _end = 0;
};

// Every setting of a heating build. On the device, heat_settings() is the one place
// that fills it.
struct HeatSettings {
  HeatSchedule schedule;
  float max_c;
  PiConfig control;
  bool real_address; // the link's is a real heater's
  X2dConfig link;
};

struct HeatLogSettings {
  HeatSettings heat;
  uint16_t sample_s;
  const char *build;
};

// What this wake knows besides the controller's inputs.
struct HeatLogWake {
  int64_t wall_ms; // 0: the clock is not set
  uint8_t cause;
  uint32_t refreshes; // of the screen, ever
};

class HeatRecorder
{
public:
  HeatRecorder(LogFlash &flash, HeatLogState &state, const HeatLogSettings &settings, const HeatLogWake &wake)
      : _log(flash, state), _s(state), _c(settings), _w(wake) {}

  // `changed`: the controller's state is not what it was before the step.
  void decided(int64_t now_s, bool reading_ok, int16_t centi, float target_c, const HeatRequest &request,
               const PiState &control, bool changed);
  void sent(const LinkReport &report);

private:
  void settings(int64_t now_s);

  HeatLog _log;
  HeatLogState &_s;
  const HeatLogSettings &_c;
  const HeatLogWake _w;
};
