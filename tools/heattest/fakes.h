#pragma once
#include <deque>
#include <math.h>
#include <string.h>
#include <string>
#include <vector>

#include "AirtimeGuard.h"
#include "HeatLoop.h"
#include "Sx1231.h"

// --- For the link: a radio that records what it is given ------------------

struct SentFrame {
  int64_t at_s;
  uint8_t type;
  uint8_t value;
};

// Undoes the line code and bit stuffing. Written from the format, not from the
// encoder, so the two can disagree. Returns every message with a good checksum.
std::vector<std::vector<uint8_t>> x2d_decode(const uint8_t *data, size_t len);

struct RecordingRadio : PacketRadio {
  int64_t now_s = 0;
  std::vector<SentFrame> sent;
  std::deque<RadioResult> refuse; // results for the next sends, then Ok
  int attempts = 0;
  RadioBurst last = {};

  RadioResult sleep() override { return RadioResult::Ok; }
  RadioResult send(const RadioBurst &b) override
  {
    attempts++;
    last = b;
    if (!refuse.empty())
    {
      const RadioResult r = refuse.front();
      refuse.pop_front();
      if (r != RadioResult::Ok)
        return r;
    }
    const auto msgs = x2d_decode(b.chips, b.len);
    sent.push_back({now_s, msgs.empty() ? (uint8_t)0xFF : msgs[0][6],
                    msgs.empty() ? (uint8_t)0xFF : msgs[0][7]});
    return RadioResult::Ok;
  }
};

// --- For the driver: the chip's registers behind the SPI bus --------------

struct FakeSx1231 : RadioBus {
  uint8_t reg[128];
  std::vector<uint8_t> fifo, on_air; // on_air: the last packet sent
  int64_t us = 1000000;
  int64_t wall_s = 100000;
  int64_t tx_end_us = -1;
  // The carrier ramps down after the AutoMode flag drops, and the mode register
  // says transmit until it has: between 195 and 337 us on the bench radio.
  int64_t ramp_us = 337;
  int64_t ramp_end_us = -1;
  int bursts = 0;
  int transfers_on_air = 0; // SPI frames while the carrier is up
  int max_frame = 0;

  // Faults
  bool absent = false;
  bool stuck = false;          // never leaves transmit by itself
  bool never_starts = false;
  int corrupt_reg = -1;        // ignores writes to it and keeps corrupt_value
  uint8_t corrupt_value = 0;
  bool disturb_load = false;   // NSS glitch: the buffer write lands in registers
  int disturb_after = 0;       // ... from this buffer frame on

  FakeSx1231() { power_on(); }

  void power_on()
  {
    memset(reg, 0, sizeof(reg));
    reg[0x01] = 0x04; // standby
    reg[0x03] = 0x1A; reg[0x04] = 0x0B;
    reg[0x07] = 0xE4; reg[0x08] = 0xC0; // 915 MHz
    reg[0x10] = 0x24;
    reg[0x11] = 0x9F; reg[0x12] = 0x09; reg[0x13] = 0x1A;
    reg[0x26] = 0x05;
    reg[0x2D] = 0x03; reg[0x2E] = 0x98;
    reg[0x37] = 0x10; reg[0x38] = 0x40; reg[0x3C] = 0x8F; reg[0x3D] = 0x02;
    fifo.clear();
    tx_end_us = ramp_end_us = -1;
  }

  bool transmitting() const { return tx_end_us >= 0; }
  void run()
  {
    if (transmitting() && !stuck && us >= tx_end_us)
    {
      ramp_end_us = tx_end_us + ramp_us;
      tx_end_us = -1;
      fifo.clear();
    }
  }
  bool ramping() const { return us < ramp_end_us; }
  uint8_t read_reg(int a)
  {
    if (a == 0x01)
      return transmitting() || ramping() ? 0x0C : reg[1];
    if (a == 0x27)
      return transmitting() ? 0x82 : ramping() ? 0x10 : 0x80;
    if (a == 0x28)
      return (fifo.size() > (size_t)(reg[0x3C] & 0x7F) ? 0x20 : 0) | (fifo.empty() ? 0 : 0x40);
    return reg[a];
  }
  void write_reg(int a, uint8_t v)
  {
    if (a == 0x10 || a == 0x27)
      return;
    if (a == 0x28)
    {
      if (v & 0x10)
        fifo.clear();
      return;
    }
    if (a == corrupt_reg)
      v = corrupt_value;
    reg[a] = v;
    // Out of automatic transmit only once told to leave both ways.
    if (a == 0x01 && transmitting() && reg[0x3B] == 0)
    {
      tx_end_us = -1;
      fifo.clear();
    }
  }

  bool transfer(const uint8_t *tx, uint8_t *rx, size_t n) override
  {
    us += 8 * (int64_t)n; // 1 MHz
    run();
    if ((int)n > max_frame)
      max_frame = (int)n;
    if (absent)
    {
      if (rx)
        memset(rx, 0, n);
      return true;
    }
    if (transmitting())
      transfers_on_air++;
    int a = tx[0] & 0x7F;
    const bool writing = tx[0] & 0x80;
    if (writing && a == 0 && disturb_load && disturb_after-- <= 0)
    {
      // The next byte is taken as an address, the rest as consecutive settings.
      a = tx[1] & 0x7F;
      for (size_t i = 2; i < n; i++, a = (a + 1) & 0x7F)
        write_reg(a, tx[i]);
      return true;
    }
    for (size_t i = 1; i < n; i++)
    {
      if (a == 0)
      {
        if (writing)
          fifo.push_back(tx[i]);
      }
      else
      {
        if (rx)
          rx[i] = read_reg(a);
        if (writing)
          write_reg(a, tx[i]);
        a = (a + 1) & 0x7F;
      }
    }
    if (writing && (tx[0] & 0x7F) == 0 && reg[0x3B] == 0x3B && reg[1] == 0 && !never_starts && !transmitting())
    {
      const int64_t divider = reg[3] << 8 | reg[4];
      tx_end_us = us + (int64_t)reg[0x38] * 8 * divider / 32;
      bursts++;
      transfers_on_air = 0;
    }
    if (transmitting())
      on_air = fifo;
    return true;
  }
  int64_t now_us() override { return us; }
  void wait_us(uint32_t n) override
  {
    us += n;
    run();
  }
  int64_t clock_s() override { return wall_s; }
};

// --- For the controller: a room ------------------------------------------

// First-order room with a first-order heater in front of it.
struct Room {
  double outside = 5, temp = 16, heater = 0; // heater: 0..1 of full output
  double full_rise = 30;                     // K above outside at full output
  double tau_s = 10 * 3600, heater_tau_s = 600;

  void run(double dt, bool on)
  {
    heater += ((on ? 1 : 0) - heater) * dt / heater_tau_s;
    temp += (outside + full_rise * heater - temp) * dt / tau_s;
  }
};
