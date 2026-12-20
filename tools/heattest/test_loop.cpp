// The three real layers together, over days, waking only when asked to.
#include "fakes.h"
#include "heattest.h"

// Sees the stored state as a crash during the burst would leave it.
struct CrashingRadio : RecordingRadio {
  const HeatControlState *state = nullptr;
  HeatControlState left = {};
  RadioResult send(const RadioBurst &b) override
  {
    left = *state;
    return RecordingRadio::send(b);
  }
};

static void crashes()
{
  CASE("a crash in every burst does not restart the six hours");
  const HeatTargets targets = {19, 16, 25};
  HeatControlState state = {};
  int64_t stalled_at = -1;
  int ons = 0;
  for (int64_t t = 1000; t < 1000 + 10 * 3600 && stalled_at < 0; t += 600)
  {
    heat_state_check(state);
    HeatLinkState link_state = {}; // cleared by the reset
    heat_state_check(link_state);
    CrashingRadio radio;
    radio.state = &state;
    PiController controller(state.control);
    X2dLink link(link_state.link, X2dConfig());
    const HeatStep s = heat_loop_step(t, {true, 12}, targets, controller, state, link, radio);
    CHECK(s.link.tried, "the order is sent again after every reset");
    ons += s.request.demand == HeatDemand::On;
    state = radio.left;
    if (s.request.no_heat)
      stalled_at = t;
  }
  CHECK(ons > 30);
  CHECK(stalled_at >= 1000 + 6 * 3600 && stalled_at <= 1000 + 6 * 3600 + 1800, "%lld", (long long)stalled_at);
}

static void rounding()
{
  CASE("the controller sees what a log can hold: hundredths of a degree");
  HeatControlState a = {}, b = {};
  HeatLinkState la = {}, lb = {};
  RecordingRadio radio;
  for (int64_t t = 0; t < 12 * 3600; t += 300)
  {
    const int centi = 1800 + (int)(t / 300 * 7 % 90);
    heat_state_check(a);
    heat_state_check(b);
    PiController ca(a.control), cb(b.control);
    X2dLink ka(la.link, X2dConfig()), kb(lb.link, X2dConfig());
    heat_loop_step(t, {true, centi / 100.0f}, {19, 16, 25}, ca, a, ka, radio);
    heat_loop_step(t, {true, centi / 100.0f + 0.004f}, {19, 16, 25}, cb, b, kb, radio);
    CHECK(memcmp(&a.control, &b.control, sizeof(PiState)) == 0, "at %lld", (long long)t);
  }
}

static void stop()
{
  const HeatRequest on = {HeatDemand::On, false, 50, false, 0};
  {
    CASE("shutdown while heating sends the off, trying three times");
    for (int failures = 0; failures < 4; failures++)
    {
      X2dState state = {};
      X2dLink link(state, X2dConfig());
      RecordingRadio radio;
      link.step(1000, on, radio);
      radio.sent.clear();
      radio.attempts = 0;
      radio.refuse.assign(failures, RadioResult::Stuck);
      const LinkReport r = heat_loop_stop(1200, link, radio);
      CHECK(radio.attempts == std::min(failures + 1, 3));
      CHECK((r.result == RadioResult::Ok) == (failures < 3));
      CHECK(radio.sent.size() == (failures < 3 ? 1u : 0u));
      CHECK(radio.sent.empty() || radio.sent[0].value == X2D_DEMAND_OFF);
    }
  }
  {
    CASE("shutdown with the receiver off sends nothing");
    X2dState state = {};
    X2dLink link(state, X2dConfig());
    RecordingRadio radio;
    heat_loop_stop(1000, link, radio);
    CHECK(radio.attempts == 1, "unknown after a boot");
    CHECK(!heat_loop_stop(1010, link, radio).tried && radio.attempts == 1);
  }
}

static void sampling()
{
  CASE("a coprocessor that stops is noticed, one that is merely slow is not");
  int64_t last = 0;
  CHECK(!heat_samples_stopped(last, 5000, 0, 300), "first look");
  CHECK(!heat_samples_stopped(last, 5010, 0, 300), "two wakes within one period");
  CHECK(!heat_samples_stopped(last, 5300, 0, 300));
  CHECK(heat_samples_stopped(last, 5301, 0, 300));
  CHECK(!heat_samples_stopped(last, 5302, 0, 300), "a reload gets time to deliver");
  CHECK(heat_samples_stopped(last, 5602, 0, 300), "still dead");
  CHECK(!heat_samples_stopped(last, 9000, 1, 300), "samples, however late");
  CHECK(!heat_samples_stopped(last, 9300, 0, 300));
  CHECK(!heat_samples_stopped(last, 10, 0, 300), "clock restart");
  CHECK(heat_samples_stopped(last, 311, 0, 300));
}

void test_loop()
{
  crashes();
  rounding();
  stop();
  sampling();
  CASE("three days: heat follows, radio quiet, few bursts");
  FakeSx1231 chip;
  AirtimeLog log;
  memset(&log, 0xFF, sizeof(log));
  AirtimeGuard airtime(log);
  HeatControlState state;
  HeatLinkState link_state;
  memset(&state, 0xFF, sizeof(state));
  memset(&link_state, 0xFF, sizeof(link_state));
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
      heat_state_check(link_state);
      Sx1231 radio(chip, airtime);
      PiController controller(state.control);
      X2dLink link(link_state.link, X2dConfig());
      chip.us += 1000000;
      const int bursts = chip.bursts;
      const HeatStep s = heat_loop_step(t, {true, (float)room.temp}, targets, controller, state, link, radio);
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
