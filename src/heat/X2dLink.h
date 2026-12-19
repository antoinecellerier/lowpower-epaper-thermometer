#pragma once
#include "HeatLink.h"
#include "X2dFrame.h"

// Timing rules and the evidence for each: acova-sdr docs/integration-control.md.
struct X2dConfig {
  X2dAddress address = {0x1234, 0x00};
  uint32_t freq_hz = 868350000;
  int8_t power_dbm = 10;
  uint8_t copies = 2;             // what fits the radio's buffer
  uint16_t level_delay_s = 120;   // a level sent before the link is back is lost
  uint16_t level_fresh_s = 3000;  // older than this, send it again after an "on"
  uint16_t keepalive_s = 1500;    // the receiver gives up after about an hour
  uint16_t silence_s = 3600;      // off for this long: stop sending altogether
  uint16_t confirm_s = 150;       // repeat of the "off" that ends a heating period
  uint16_t retry_s = 60;          // doubles with each failure up to the next
  uint16_t retry_max_s = 240;
};

// All-zero is a valid clean state: nothing known about the receiver.
struct X2dState {
  int64_t last_burst_s;
  int64_t level_at_s;
  int64_t level_due_s;
  int64_t off_since_s;
  int64_t retry_at_s;
  uint32_t bursts; // sent since power-on
  uint8_t sent;    // what the receiver holds: 0 unknown, 1 off, 2 on
  uint8_t level_known;
  uint8_t level_pending;
  uint8_t confirm_pending;
  uint8_t failures;    // in a row
  uint8_t failed_want; // what the last failed attempt was for, as `sent`
  uint8_t last_result; // RadioResult of the last attempt
  uint8_t reserved;
};

class X2dLink : public HeatLink
{
public:
  X2dLink(X2dState &state, const X2dConfig &config) : _s(state), _c(config) {}

  LinkReport step(int64_t now_s, const HeatRequest &request, PacketRadio &radio) override;

private:
  void follow_clock(int64_t now_s);
  bool keepalive_allowed(int64_t at_s, bool want_on) const;
  RadioResult transmit(PacketRadio &radio, uint8_t type, uint8_t value);
  int64_t next_due(const HeatRequest &request) const;

  X2dState &_s;
  const X2dConfig _c;
};
