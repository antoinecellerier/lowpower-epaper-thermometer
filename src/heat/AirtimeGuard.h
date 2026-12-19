#pragma once
#include <stdint.h>

// Airtime used over a rolling hour, for the 1 % duty-cycle limit of the
// 868.0-868.6 MHz band.
//
// Kept in minute buckets. The oldest one is counted whole, so the window is an
// hour or slightly more, never less.
#define AIRTIME_BUCKETS 61
#define AIRTIME_LIMIT_MS 36000u
// What an hour starts with when the log cannot be trusted: a crash loop sends
// after every boot, so "unknown" must not mean "nothing used".
#define AIRTIME_UNKNOWN_ALLOWANCE_MS 2000u

// Must live in .rtc_noinit: ordinary RTC variables are cleared by the panic,
// watchdog and brownout resets this has to survive.
struct AirtimeLog {
  uint32_t magic;
  uint32_t minute; // of the newest bucket
  uint16_t ms[AIRTIME_BUCKETS];
  uint16_t reserved;
  uint32_t check;
};

class AirtimeGuard
{
public:
  explicit AirtimeGuard(AirtimeLog &log) : _log(log) {}

  uint32_t used_ms(int64_t now_s);
  // Book a transmission before making it. False, and nothing booked, if it
  // would pass the limit.
  bool book(int64_t now_s, uint32_t ms);
  // Record airtime that already happened, limit or not.
  void add(int64_t now_s, uint32_t ms);

private:
  void advance(int64_t now_s);
  uint32_t total() const;
  void seal();

  AirtimeLog &_log;
};
