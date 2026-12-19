#include "AirtimeGuard.h"
#include "heattest.h"
#include <string.h>
#include <utility>

// A trusted, empty log: a fresh one aged past its first hour.
static AirtimeLog aged(int64_t &now)
{
  AirtimeLog log;
  memset(&log, 0xA5, sizeof(log)); // what .rtc_noinit holds after power-on
  AirtimeGuard g(log);
  g.used_ms(now);
  now += 2 * 3600;
  g.used_ms(now);
  return log;
}

void test_airtime()
{
  {
    CASE("untrusted log leaves 2 s for the first hour");
    AirtimeLog log;
    memset(&log, 0xA5, sizeof(log));
    AirtimeGuard g(log);
    CHECK(g.book(1000, 1500));
    CHECK(!g.book(1001, 600));
    CHECK(g.book(1002, 500));
    CHECK(!g.book(1000 + 3540, 1));
    CHECK(g.book(1000 + 3700, 30000));
  }
  {
    CASE("the limit, exactly");
    int64_t now = 5000;
    AirtimeLog log = aged(now);
    AirtimeGuard g(log);
    CHECK(g.used_ms(now) == 0);
    CHECK(g.book(now, 36000));
    CHECK(!g.book(now, 1));
    CHECK(g.used_ms(now) == 36000, "refusal must book nothing");
    CHECK(!g.book(now + 100000, 36001), "more than an hour allows at once");
    CHECK(!g.book(now + 100000, UINT32_MAX), "no wrap");
  }
  {
    CASE("rolls off after an hour and never before");
    for (int second = 0; second < 60; second += 7)
    {
      int64_t now = 60000;
      AirtimeLog log = aged(now);
      AirtimeGuard g(log);
      const int64_t t = now + second;
      CHECK(g.book(t, 36000));
      CHECK(!g.book(t + 3599, 1), "offset %d", second);
      CHECK(!g.book(t + 3600, 1), "offset %d", second);
      CHECK(g.book(t + 3660, 36000), "offset %d", second);
    }
  }
  {
    CASE("no window of an hour ever exceeds the limit");
    int64_t now = 5000;
    AirtimeLog log = aged(now);
    AirtimeGuard g(log);
    std::pair<int64_t, uint32_t> sent[4000];
    int n = 0;
    uint32_t worst = 0;
    for (int64_t t = now; t < now + 4 * 3600; t += 11)
    {
      const uint32_t ms = 150 + (uint32_t)(t * 37 % 400);
      if (g.book(t, ms))
        sent[n++] = {t, ms};
      uint32_t sum = 0;
      for (int i = n - 1; i >= 0 && t - sent[i].first < 3600; i--)
        sum += sent[i].second;
      if (sum > worst)
        worst = sum;
    }
    CHECK(worst <= AIRTIME_LIMIT_MS && worst > 30000, "worst %u", worst);
  }
  {
    CASE("survives as memory: same answer from a copy");
    int64_t now = 5000;
    AirtimeLog log = aged(now);
    AirtimeGuard(log).book(now, 1234);
    AirtimeLog copy = log;
    CHECK(AirtimeGuard(copy).used_ms(now + 60) == 1234);
  }
  {
    CASE("a flipped bit falls back to the 2 s allowance");
    int64_t now = 5000;
    AirtimeLog log = aged(now);
    AirtimeGuard g(log);
    g.book(now, 1000);
    log.ms[3] ^= 0x10;
    CHECK(g.used_ms(now) == AIRTIME_LIMIT_MS - AIRTIME_UNKNOWN_ALLOWANCE_MS);
  }
  {
    CASE("a clock that restarts keeps what was used");
    int64_t now = 500000;
    AirtimeLog log = aged(now);
    AirtimeGuard g(log);
    g.book(now - 1800, 20000);
    g.book(now, 10000);
    CHECK(g.used_ms(5) == 30000);
    CHECK(!g.book(5 + 3500, 6001));
    CHECK(g.used_ms(5 + 3700) == 0);
  }
  {
    CASE("airtime already spent counts past the limit");
    int64_t now = 5000;
    AirtimeLog log = aged(now);
    AirtimeGuard g(log);
    g.add(now, 35990);
    g.add(now, 40000);
    CHECK(g.used_ms(now) == UINT16_MAX);
    CHECK(!g.book(now, 1));
  }
}
