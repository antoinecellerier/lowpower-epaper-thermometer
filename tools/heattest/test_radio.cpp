#include "fakes.h"
#include "heattest.h"

namespace {
struct Rig {
  FakeSx1231 chip;
  AirtimeLog log = {};
  AirtimeGuard airtime{log};
  Sx1231 radio{chip, airtime};
  std::vector<uint8_t> data;

  Rig()
  {
    airtime.used_ms(chip.wall_s - 7200); // age out the first-hour allowance
    for (int i = 0; i < 53; i++)
      data.push_back((uint8_t)(0x11 + i));
  }
  RadioBurst burst() { return {data.data(), data.size(), 868350000, 208, 10}; }
  RadioResult send() { return radio.send(burst()); }
  bool off() { return !chip.transmitting() && chip.reg[0x01] == 0 && chip.reg[0x3B] == 0; }
};
} // namespace

void test_radio()
{
  {
    CASE("boot guard puts a powered-up radio to sleep");
    Rig r;
    CHECK(r.chip.reg[1] == 0x04);
    CHECK(r.radio.sleep() == RadioResult::Ok && r.off());
  }
  {
    CASE("boot guard stops a radio left in transmit by a crash");
    Rig r;
    r.chip.reg[0x3B] = 0x3B;
    r.chip.reg[1] = 0;
    r.chip.reg[0x38] = 255;
    r.chip.stuck = true;
    const uint8_t frame[3] = {0x80, 1, 2};
    r.chip.transfer(frame, nullptr, 3);
    CHECK(r.chip.transmitting());
    CHECK(r.radio.sleep() == RadioResult::Ok && r.off());
  }
  {
    CASE("a burst goes out whole and the radio ends asleep");
    Rig r;
    CHECK(r.send() == RadioResult::Ok);
    CHECK(r.chip.bursts == 1 && r.chip.on_air == r.data && r.off());
    CHECK(r.airtime.used_ms(r.chip.wall_s) == 89, "%u", r.airtime.used_ms(r.chip.wall_s));
    CHECK(r.chip.max_frame <= 64);
    // Reads while on air disturb the carrier: the check right after the load,
    // then nothing until the end is near.
    CHECK(r.chip.transfers_on_air < 25, "%d", r.chip.transfers_on_air);
  }
  {
    CASE("the processor may sleep through the burst, up to just before its end");
    Rig r;
    CHECK(r.send() == RadioResult::Ok && r.off());
    const int64_t total_us = 53 * 8 * 208;
    CHECK(r.chip.sleeps == 1, "%d", r.chip.sleeps);
    CHECK(r.chip.slept_us > total_us - 5000 && r.chip.slept_us < total_us, "%lld",
          (long long)r.chip.slept_us);
  }
  {
    CASE("the settings on the chip");
    Rig r;
    r.send();
    const struct
    {
      uint8_t reg, value;
    } expect[] = {{0x02, 0x08}, {0x03, 0x1A}, {0x04, 0x00}, {0x07, 0xD9}, {0x08, 0x16}, {0x09, 0x66},
                  {0x11, 0x9C}, {0x13, 0x1A}, {0x25, 0x08}, {0x26, 0x07}, {0x2C, 0x00}, {0x2D, 0x00},
                  {0x2E, 0x00}, {0x37, 0x00}, {0x38, 53},   {0x3C, 0x8F}, {0x3D, 0x02}};
    for (const auto &e : expect)
      CHECK(r.chip.reg[e.reg] == e.value, "reg %02x is %02x", e.reg, r.chip.reg[e.reg]);
  }
  {
    CASE("any setting that does not stick stops the burst");
    for (int reg : {0x02, 0x03, 0x04, 0x07, 0x08, 0x09, 0x11, 0x13, 0x25, 0x26, 0x2C, 0x2D, 0x2E, 0x37, 0x3C, 0x3D})
    {
      Rig r;
      r.chip.corrupt_reg = reg;
      r.chip.corrupt_value = 0x55;
      CHECK(r.send() == RadioResult::BadConfig, "reg %02x", reg);
      CHECK(r.chip.bursts == 0 && r.off(), "reg %02x", reg);
      CHECK(r.airtime.used_ms(r.chip.wall_s) == 0);
    }
  }
  {
    CASE("band: both edges in, one step outside refused");
    const struct
    {
      uint32_t hz;
      bool ok;
    } f[] = {{868000000, true}, {868600000, true}, {867999999, false}, {868600001, false}, {915000000, false}, {0, false}};
    for (const auto &c : f)
    {
      Rig r;
      RadioBurst b = r.burst();
      b.freq_hz = c.hz;
      CHECK((r.radio.send(b) == RadioResult::Ok) == c.ok, "%u", c.hz);
      CHECK(r.chip.bursts == (c.ok ? 1 : 0), "%u", c.hz);
    }
  }
  {
    CASE("power is capped at 10 dBm and floored at -18");
    const struct
    {
      int8_t dbm;
      uint8_t reg;
    } p[] = {{10, 0x9C}, {11, 0x9C}, {127, 0x9C}, {0, 0x92}, {-18, 0x80}, {-128, 0x80}};
    for (const auto &c : p)
    {
      Rig r;
      RadioBurst b = r.burst();
      b.power_dbm = c.dbm;
      CHECK(r.radio.send(b) == RadioResult::Ok && r.chip.reg[0x11] == c.reg, "%d", c.dbm);
    }
  }
  {
    CASE("length: what the buffer holds, no more");
    for (size_t n : {(size_t)1, (size_t)15, (size_t)17, (size_t)18, (size_t)63, (size_t)64, (size_t)66})
    {
      Rig r;
      r.data.assign(n, 0xAA);
      CHECK(r.send() == RadioResult::Ok && r.chip.on_air.size() == n, "%zu", n);
      CHECK(r.chip.max_frame <= 64, "%zu", n);
    }
    Rig r;
    r.data.assign(67, 0xAA);
    CHECK(r.send() == RadioResult::BadRequest);
    r.data.clear();
    CHECK(r.send() == RadioResult::BadRequest);
    r.data.assign(10, 0xAA);
    RadioBurst b = r.burst();
    b.chip_us = 0;
    CHECK(r.radio.send(b) == RadioResult::BadRequest);
    b.chip_us = 3000;
    CHECK(r.radio.send(b) == RadioResult::BadRequest);
    CHECK(r.chip.bursts == 0);
  }
  {
    CASE("no radio: says so, sends nothing");
    Rig r;
    r.chip.absent = true;
    CHECK(r.radio.sleep() == RadioResult::NoRadio);
    CHECK(r.send() == RadioResult::NoRadio);
    r.chip.absent = false;
    r.chip.reg[0x10] = 0x23;
    CHECK(r.send() == RadioResult::NoRadio);
    r.chip.reg[0x10] = 0x24;
    CHECK(r.send() == RadioResult::Ok, "and recovers");
  }
  {
    CASE("stuck in transmit: stopped, reported, extra airtime booked");
    Rig r;
    r.chip.stuck = true;
    const int64_t start = r.chip.us;
    CHECK(r.send() == RadioResult::Stuck && r.off());
    CHECK(r.chip.us - start < 120000, "%lld us", (long long)(r.chip.us - start));
    CHECK(r.airtime.used_ms(r.chip.wall_s) >= 108, "%u", r.airtime.used_ms(r.chip.wall_s));
    r.chip.stuck = false;
    CHECK(r.send() == RadioResult::Ok);
  }
  {
    CASE("never enters transmit");
    Rig r;
    r.chip.never_starts = true;
    CHECK(r.send() == RadioResult::NotSent && r.off());
  }
  {
    CASE("buffer write lands in the registers");
    for (int first = 0; first < 128; first++)
    {
      Rig r;
      r.chip.disturb_load = true;
      r.data[0] = (uint8_t)first;
      const RadioResult q = r.send();
      CHECK(q == RadioResult::NotLoaded, "%s from %02x", radio_result_name(q), first);
      CHECK(r.off(), "from %02x", first);
      r.chip.disturb_load = false;
      r.data[0] = 0x11;
      // 0x10 is the version register; a garbled one cannot happen on the chip.
      CHECK(r.send() == RadioResult::Ok && r.chip.on_air == r.data, "recovers from %02x", first);
    }
  }
  {
    CASE("flag down but the mode register never reaches sleep: stuck");
    Rig r;
    r.chip.ramp_us = 50000;
    CHECK(r.send() == RadioResult::Stuck);
  }
  {
    CASE("second buffer frame lands in the registers, the first on air");
    for (uint8_t first : {0x02, 0x07, 0x08, 0x37})
    {
      Rig r;
      r.data.assign(66, 0xAA);
      r.data[63] = first; // an address, then two settings
      r.data[64] = r.data[65] = 0x55;
      r.chip.disturb_load = true;
      r.chip.disturb_after = 1;
      CHECK(r.send() == RadioResult::NotLoaded && r.off(), "from %02x", first);
      CHECK(r.chip.bursts == 1);
    }
  }
  {
    CASE("a leftover in the buffer is not sent");
    Rig r;
    r.chip.fifo = {1, 2, 3};
    CHECK(r.send() == RadioResult::Ok && r.chip.on_air == r.data);
  }
  {
    CASE("the hourly limit holds in the driver");
    Rig r;
    int sent = 0;
    RadioResult q;
    while ((q = r.send()) == RadioResult::Ok)
      sent++;
    CHECK(q == RadioResult::DutyLimit && sent == 36000 / 89, "%d", sent);
    CHECK(r.off());
    r.chip.wall_s += 3700;
    CHECK(r.send() == RadioResult::Ok);
  }
}
