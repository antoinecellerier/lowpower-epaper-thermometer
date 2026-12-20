#pragma once
#include "HeatHistory.h"
#include "fakes.h"
#include <string>
#include <vector>

// What a simulated heater really did, to hold the charts against.
class Truth
{
public:
  // Ten seconds from `wall` on.
  void add(int64_t wall, bool on, double target_c);
  // The board restarted: what it did since its last record is in no log.
  void forgotten(int64_t wall);
  void check(LogFlash &flash, HeatLogState &log, int64_t clock_s, time_t now);
  // Also writes the days as the firmware read them, for check_log.py.
  void finish(LogFlash &flash, HeatLogState &log, int64_t clock_s, time_t now, const char *path);

private:
  struct Tick {
    bool known, on;
    int16_t target_x10;
  };
  const Tick *at(int64_t wall) const;
  bool steady(int64_t wall, bool target) const;
  int64_t _start = 0;
  std::vector<Tick> _ticks;
  std::vector<int64_t> _restarts;
  HeatDayCache _cache = {};
  int _checks = 0;
};
