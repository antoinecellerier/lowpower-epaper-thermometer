// Runs the real controller on recorded readings, for tools/heatlog.py. Reads lines
// on stdin: "reset", "config ..." and "step ..."; writes one line per step.
#include "PiController.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

int main()
{
  PiState state = {};
  PiConfig c;
  char word[16];
  while (scanf("%15s", word) == 1)
  {
    if (!strcmp(word, "reset"))
      state = {};
    else if (!strcmp(word, "config"))
    {
      int full, eco, max_full, max_total, retry;
      if (scanf("%hu %hu %hu %f %hu %d %d %f %f %d %d %d", &c.cycle_s, &c.min_on_s, &c.min_off_s, &c.band_c,
                &c.integral_s, &full, &eco, &c.progress_c, &c.cooled_c, &max_full, &max_total, &retry) != 12)
        return 1;
      c.full_percent = (uint8_t)full;
      c.eco_percent = (uint8_t)eco;
      c.max_full_s = max_full * 60;
      c.max_total_s = max_total * 60;
      c.retry_s = retry * 60;
    }
    else if (!strcmp(word, "step"))
    {
      long long now;
      float temp;
      HeatTargets t;
      if (scanf("%lld %f %f %f %f %f", &now, &temp, &t.target_c, &t.eco_c, &t.max_c, &t.top_c) != 6)
        return 1;
      const bool ok = !isnan(temp);
      const HeatRequest r = PiController(state, c).step(now, {ok, ok ? temp : 0}, t);
      printf("%d %d %d %d %.6f\n", r.demand == HeatDemand::On, state.cycle_start_s == now, state.on_s, state.stalled,
             state.integral);
    }
    else
      return 1;
  }
}
