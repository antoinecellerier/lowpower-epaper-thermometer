// The three real layers together, over days, waking only when asked to.
#include "fakes.h"
#include "heattest.h"

void test_loop()
{
  CASE("three days: heat follows, radio quiet, few bursts");
  FakeSx1231 chip;
  AirtimeLog log;
  memset(&log, 0xFF, sizeof(log));
  AirtimeGuard airtime(log);
  HeatState state;
  memset(&state, 0xFF, sizeof(state));
  const HeatTargets targets = {19, 16, 25};
  Room room;
  bool relay = false;
  int64_t next = 0, wakes = 0;
  double sum = 0;
  int n = 0;
  uint32_t worst_hour = 0;

  for (int64_t t = 0; t < 3 * 86400; t++)
  {
    chip.wall_s = t;
    if (t >= next)
    {
      // Rebuilt on every wake, as after a deep sleep: only the block survives.
      heat_state_check(state);
      Sx1231 radio(chip, airtime);
      PiController controller(state.control);
      X2dLink link(state.link, X2dConfig());
      chip.us += 1000000;
      const int bursts = chip.bursts;
      const HeatStep s = heat_loop_step(t, {true, (float)room.temp}, targets, controller, link, radio);
      CHECK(s.next_s > t);
      CHECK(!s.link.tried || s.link.result == RadioResult::Ok, "%s", radio_result_name(s.link.result));
      CHECK(chip.reg[1] == 0 && !chip.transmitting());
      if (chip.bursts != bursts)
      {
        const auto msgs = x2d_decode(chip.on_air.data(), chip.on_air.size());
        CHECK(msgs.size() == 2);
        if (!msgs.empty() && msgs[0][6] == X2D_TYPE_DEMAND)
          relay = msgs[0][7] == X2D_DEMAND_ON;
        // Right after the boot allowance the log holds 34 s that were never sent.
        if (t > 7200)
          worst_hour = std::max(worst_hour, airtime.used_ms(t));
      }
      CHECK(relay == (s.request.demand == HeatDemand::On));
      next = s.next_s;
      wakes++;
    }
    room.run(1, relay);
    if (t >= 2 * 86400)
    {
      sum += room.temp;
      n++;
    }
  }
  const double mean = sum / n;
  CHECK(fabs(mean - 19) < 0.1, "%.2f", mean);
  CHECK(chip.bursts < 3 * 250, "%d", chip.bursts);
  CHECK(worst_hour < 2000, "%u ms", worst_hour);
  printf("  loop: settled %.2f C, %.0f bursts and %.0f wakes a day, worst hour %u ms on air\n", mean,
         chip.bursts / 3.0, wakes / 3.0, worst_hour);
}
