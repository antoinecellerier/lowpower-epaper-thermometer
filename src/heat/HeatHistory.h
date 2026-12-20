#pragma once
#include "Display.h"
#include "HeatLog.h"

// The two charts of the panel, read back from the heating log. Portable. The log is
// the only record: nothing is kept for drawing but the finished days, and those only
// to spare reading a month at every redraw.

// All-zero is a valid clean state, and means reading the month.
struct HeatDayCache {
  uint32_t today; // a number that changes at midnight, 0 unknown
  uint8_t day[HEAT_CHART_DAYS - 1];
};

// `log`: the writer's state, for where the log ends and what the radio did since.
// `clock_s`: the controller's clock; `now`: the wall clock, which must be set.
// Where the log says nothing, for whatever reason, neither does the chart.
void heat_history_read(LogFlash &flash, HeatLogState &log, int64_t clock_s, time_t now,
                       HeatDayCache &cache, HeatChart *out);
// The same before the clock is set: nothing known.
void heat_history_clear(HeatChart *out);
