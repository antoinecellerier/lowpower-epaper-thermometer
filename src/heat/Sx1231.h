#pragma once
#include "AirtimeGuard.h"
#include "PacketRadio.h"

// What the driver needs from the board, and what the host tests fake.
class RadioBus
{
public:
  // One NSS frame of at most 64 bytes. rx may be null. False on a bus error.
  virtual bool transfer(const uint8_t *tx, uint8_t *rx, size_t n) = 0;
  virtual int64_t now_us() = 0;
  virtual void wait_us(uint32_t us) = 0;
  // A wait nothing touches the bus in: the board may sleep through it.
  virtual void sleep_us(uint32_t us) { wait_us(us); }
  // Seconds, running through deep sleep and untouched by time syncs.
  virtual int64_t clock_s() = 0;
};

// SX1231/SX1231H, as a bare chip or as an RFM69 module, sending from its buffer
// by automatic transmit: it wakes when the buffer is written, sends, and goes
// back to sleep by itself.
//
// There is no reset line, so every register the transmission depends on is
// written before each burst: a stray SPI frame may have changed any of them.
class Sx1231 : public PacketRadio
{
public:
  Sx1231(RadioBus &bus, AirtimeGuard &airtime) : _bus(bus), _airtime(airtime) {}

  // Everything off. Attempted even when the radio does not identify itself.
  RadioResult sleep() override;
  RadioResult send(const RadioBurst &burst) override;
  // The version register as read, for a log line: 24 is the radio, 00 or ff a line
  // nobody drives.
  uint8_t version();

private:
  uint8_t read(uint8_t reg);
  void write(uint8_t reg, uint8_t value);
  bool wait_ready();
  bool present();
  bool configure(uint32_t frf, uint16_t divider, int8_t power_dbm);
  bool guard_band();
  bool load(const uint8_t *data, size_t len);
  bool force_sleep();

  RadioBus &_bus;
  AirtimeGuard &_airtime;
};
