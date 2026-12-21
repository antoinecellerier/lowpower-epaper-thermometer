#include "X2dLink.h"
#include "fakes.h"
#include "heattest.h"

static const HeatRequest ON = {HeatDemand::On, false, 50, false, 0};
static const HeatRequest OFF = {HeatDemand::Off, false, 50, false, 0}; // off part of a cycle
static const HeatRequest IDLE = {HeatDemand::Off, true, 0, false, 0};

namespace {
struct Rig {
  X2dState state = {};
  X2dLink link{state, X2dConfig()};
  RecordingRadio radio;
  LinkReport step(int64_t t, const HeatRequest &q)
  {
    radio.now_s = t;
    return link.step(t, q, radio);
  }
  // As the device runs it: step when asked to, until `end`.
  void run(int64_t from, int64_t end, const HeatRequest &q)
  {
    for (int64_t t = from; t < end;)
    {
      const LinkReport r = step(t, q);
      CHECK(r.next_s > t, "stuck at %lld", (long long)t);
      if (r.next_s == HEAT_NEVER)
        return;
      t = r.next_s;
    }
  }
  std::string log() const
  {
    std::string s;
    for (const auto &f : radio.sent)
    {
      const char *name = f.type == X2D_TYPE_LEVEL ? "level" : f.value == X2D_DEMAND_ON ? "on" : "off";
      s += (s.empty() ? "" : " ") + std::string(name) + "@" + std::to_string(f.at_s);
    }
    return s;
  }
};
} // namespace

#define CHECK_LOG(rig, expect) CHECK((rig).log() == (expect), "got: %s", (rig).log().c_str())

void test_link()
{
  {
    CASE("what is handed to the radio");
    Rig r;
    r.step(100, ON);
    CHECK(r.radio.last.freq_hz == 868350000 && r.radio.last.chip_us == 208 && r.radio.last.power_dbm == 10);
    CHECK(r.radio.last.len == 53, "%zu", r.radio.last.len);
  }
  {
    CASE("the power the link is set to reaches the radio");
    X2dState state = {};
    X2dConfig c;
    c.power_dbm = -2;
    X2dLink link{state, c};
    RecordingRadio radio;
    radio.now_s = 100;
    link.step(100, ON, radio);
    CHECK(radio.last.power_dbm == -2, "%d", radio.last.power_dbm);
  }
  {
    CASE("from silence: demand, then the level two minutes later");
    Rig r;
    CHECK(r.step(100, ON).next_s == 220);
    CHECK(!r.step(219, ON).tried);
    CHECK(r.step(220, ON).tried);
    CHECK_LOG(r, "on@100 level@220");
  }
  {
    CASE("the same request again sends nothing");
    Rig r;
    r.step(100, ON);
    r.step(100, ON);
    r.step(101, ON);
    CHECK_LOG(r, "on@100");
  }
  {
    CASE("modulating: one burst per edge, no confirmation, level when stale");
    Rig r;
    for (int c = 0; c < 8; c++)
    {
      r.run(1000 + c * 900, 1450 + c * 900, ON);
      r.run(1450 + c * 900, 1900 + c * 900, OFF);
    }
    CHECK_LOG(r, "on@1000 level@1120 off@1450 on@1900 off@2350 on@2800 off@3250 on@3700 off@4150 "
                 "on@4600 level@4720 off@5050 on@5500 off@5950 on@6400 off@6850 on@7300 off@7750");
  }
  {
    CASE("held on: keep-alive every 25 min, level refreshed when stale");
    Rig r;
    r.run(0, 7300, ON);
    CHECK_LOG(r, "on@0 level@120 on@1620 on@3120 on@4620 level@4740 on@6240");
  }
  {
    CASE("a heating period ends: off, again, two keep-alives, silence");
    Rig r;
    r.step(0, ON);
    r.step(120, ON);
    r.step(450, OFF);
    r.run(900, 100000, IDLE);
    CHECK_LOG(r, "on@0 level@120 off@450 off@900 off@2400 off@3900");
    CHECK(r.step(100000, IDLE).next_s == HEAT_NEVER);
  }
  {
    CASE("ended by the sensor or the ceiling: repeat after 150 s");
    Rig r;
    r.step(0, ON);
    r.run(60, 500, IDLE);
    CHECK_LOG(r, "on@0 off@60 off@210");
  }
  {
    CASE("off during the two minutes: the pending level is dropped");
    Rig r;
    r.step(0, ON);
    r.run(60, 400, OFF);
    r.run(1000, 1200, ON);
    CHECK_LOG(r, "on@0 off@60 on@1000 level@1120");
  }
  {
    CASE("heat again after a silence: demand, then the level");
    Rig r;
    r.step(0, ON);
    r.step(120, ON);
    r.run(900, 20000, IDLE);
    r.radio.sent.clear();
    r.run(20000, 20500, ON);
    CHECK_LOG(r, "on@20000 level@20120");
  }
  {
    CASE("boot with no heat wanted: off, in case the relay was left on");
    Rig r;
    r.run(10, 1000, IDLE);
    CHECK_LOG(r, "off@10 off@160");
  }
  {
    CASE("a refused order is retried with back-off and not counted");
    Rig r;
    for (int i = 0; i < 5; i++)
      r.radio.refuse.push_back(i % 2 ? RadioResult::DutyLimit : RadioResult::NoRadio);
    LinkReport q = r.step(0, ON);
    CHECK(q.tried && q.result == RadioResult::NoRadio && q.next_s == 60);
    CHECK(r.state.bursts == 0 && r.state.sent == 0);
    CHECK(!r.step(30, ON).tried, "wakes in between do not hurry it");
    r.run(60, 1100, ON);
    CHECK(r.radio.attempts >= 6);
    CHECK_LOG(r, "on@900 level@1020");
    CHECK(r.state.bursts == 2 && r.state.failures == 0);
  }
  {
    CASE("an off does not wait for a failed on's back-off");
    Rig r;
    r.step(0, ON);
    r.step(450, OFF);
    r.radio.refuse = {RadioResult::NoRadio};
    r.step(900, ON);
    CHECK(!r.step(910, ON).tried);
    r.step(911, OFF);
    CHECK_LOG(r, "on@0 off@450");
    CHECK(r.state.failures == 0, "off is what the receiver already has");
    r.radio.refuse = {RadioResult::Stuck};
    r.step(1800, ON);
    r.step(1860, ON);
    r.radio.refuse = {RadioResult::Stuck};
    r.step(1900, OFF);
    CHECK(r.step(1960, OFF).tried);
    CHECK_LOG(r, "on@0 off@450 on@1860 off@1960");
  }
  {
    CASE("an order that failed but may have been heard is always countermanded");
    for (RadioResult result : {RadioResult::NotLoaded, RadioResult::NotSent, RadioResult::Stuck})
    {
      const char *name = radio_result_name(result);
      Rig on;
      on.step(0, ON);
      on.step(450, IDLE);
      on.run(460, 8000, IDLE);
      on.radio.sent.clear();
      on.radio.refuse = {result};
      on.step(9000, ON);
      CHECK(on.step(9030, IDLE).tried, "off after an on: %s", name);
      on.run(9031, 9300, IDLE);
      CHECK_LOG(on, "off@9030 off@9180");

      Rig off;
      off.step(0, ON);
      off.radio.refuse = {result};
      off.step(450, OFF);
      CHECK(off.step(460, ON).tried, "on after an off: %s", name);
      CHECK_LOG(off, "on@0 on@460");
    }
    // Never on air: the receiver still has the order before it.
    for (RadioResult result : {RadioResult::NoRadio, RadioResult::BadRequest, RadioResult::BadConfig,
                               RadioResult::DutyLimit})
    {
      Rig r;
      r.step(0, ON);
      r.step(450, OFF);
      r.radio.refuse = {result};
      r.step(900, ON);
      CHECK(!r.step(930, OFF).tried, "%s", radio_result_name(result));
    }
  }
  {
    CASE("a failed repeat of an off does not start the silence over");
    Rig r;
    r.step(0, ON);
    r.step(450, IDLE);
    r.radio.refuse = {RadioResult::Stuck};
    r.step(600, IDLE);
    const int64_t since = r.state.off_since_s;
    r.run(601, 700, IDLE);
    CHECK(since == 450 && r.state.off_since_s == 450);
    CHECK_LOG(r, "on@0 off@450 off@660");
  }
  {
    CASE("a changed order goes out at once, whatever failed before it");
    Rig r;
    r.step(0, ON);
    r.radio.refuse = {RadioResult::NotLoaded};
    r.step(120, ON); // the level
    r.step(125, OFF);
    CHECK_LOG(r, "on@0 off@125");
    Rig boot;
    boot.radio.refuse = {RadioResult::NotLoaded};
    boot.step(0, ON);
    boot.step(5, IDLE);
    CHECK_LOG(boot, "off@5");
  }
  {
    CASE("a lost level is retried without another demand");
    Rig r;
    r.step(0, ON);
    r.radio.refuse = {RadioResult::NotLoaded};
    r.run(120, 400, ON);
    CHECK_LOG(r, "on@0 level@180");
  }
  {
    CASE("the clock restarts: no silence, no flood");
    Rig r;
    r.run(500000, 501000, ON);
    r.radio.sent.clear();
    r.run(5, 4000, ON);
    CHECK_LOG(r, "on@1505 level@1625 on@3125");
  }
  {
    CASE("the receiver is never left over 30 minutes while heating");
    Rig r;
    int64_t t = 0;
    for (int i = 0; i < 400; i++)
    {
      const int on_s = 153 + i * 331 % 748;
      r.run(t, t + on_s, ON);
      if (on_s < 900)
        r.run(t + on_s, t + 900, OFF);
      t += 900;
    }
    int64_t worst = 0;
    for (size_t i = 1; i < r.radio.sent.size(); i++)
      worst = std::max(worst, r.radio.sent[i].at_s - r.radio.sent[i - 1].at_s);
    CHECK(worst <= 1800, "%lld s", (long long)worst);
  }
}
