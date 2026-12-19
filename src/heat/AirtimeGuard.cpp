#include "HeatConfig.h"
#ifdef USE_RADIO_SX1231

#include "AirtimeGuard.h"
#include <stddef.h>
#include <string.h>

static const uint32_t AIRTIME_MAGIC = 0xA1870001;

// FNV-1a over everything before the check itself.
static uint32_t checksum(const AirtimeLog &log)
{
  const uint8_t *p = (const uint8_t *)&log;
  uint32_t h = 2166136261u;
  for (size_t i = 0; i < offsetof(AirtimeLog, check); i++)
    h = (h ^ p[i]) * 16777619u;
  return h;
}

void AirtimeGuard::seal() { _log.check = checksum(_log); }

uint32_t AirtimeGuard::total() const
{
  uint32_t sum = 0;
  for (int i = 0; i < AIRTIME_BUCKETS; i++)
    sum += _log.ms[i];
  return sum;
}

void AirtimeGuard::advance(int64_t now_s)
{
  const uint32_t minute = now_s > 0 ? (uint32_t)(now_s / 60) : 0;

  if (_log.magic != AIRTIME_MAGIC || _log.check != checksum(_log))
  {
    memset(&_log, 0, sizeof(_log));
    _log.magic = AIRTIME_MAGIC;
    _log.minute = minute;
    _log.ms[minute % AIRTIME_BUCKETS] = AIRTIME_LIMIT_MS - AIRTIME_UNKNOWN_ALLOWANCE_MS;
    seal();
    return;
  }

  if (minute < _log.minute)
  {
    // The clock restarted, so the age of what is logged is unknown. Treat all
    // of it as just sent: it then ages out an hour from now.
    const uint32_t sum = total();
    memset(_log.ms, 0, sizeof(_log.ms));
    _log.ms[minute % AIRTIME_BUCKETS] = (uint16_t)(sum > UINT16_MAX ? UINT16_MAX : sum);
    _log.minute = minute;
    seal();
    return;
  }

  if (minute == _log.minute)
    return;

  const uint32_t passed = minute - _log.minute;
  if (passed >= AIRTIME_BUCKETS)
    memset(_log.ms, 0, sizeof(_log.ms));
  else
    for (uint32_t m = _log.minute + 1; m <= minute; m++)
      _log.ms[m % AIRTIME_BUCKETS] = 0;
  _log.minute = minute;
  seal();
}

uint32_t AirtimeGuard::used_ms(int64_t now_s)
{
  advance(now_s);
  return total();
}

bool AirtimeGuard::book(int64_t now_s, uint32_t ms)
{
  if (ms > AIRTIME_LIMIT_MS || used_ms(now_s) + ms > AIRTIME_LIMIT_MS)
    return false;
  add(now_s, ms);
  return true;
}

void AirtimeGuard::add(int64_t now_s, uint32_t ms)
{
  advance(now_s);
  uint16_t &bucket = _log.ms[_log.minute % AIRTIME_BUCKETS];
  const uint32_t sum = bucket + ms;
  bucket = (uint16_t)(sum > UINT16_MAX ? UINT16_MAX : sum);
  seal();
}

#endif // USE_RADIO_SX1231
