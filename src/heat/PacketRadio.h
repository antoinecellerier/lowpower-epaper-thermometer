#pragma once
#include <stddef.h>
#include <stdint.h>

enum class RadioResult : uint8_t {
  Ok = 0,
  NoRadio,    // wrong or missing version register
  BadRequest, // frequency outside the band, or a length the radio cannot take
  BadConfig,  // a register did not read back as written
  DutyLimit,  // would exceed the hourly airtime
  NotLoaded,  // the buffer write was disturbed
  NotSent,    // the radio never entered transmit
  Stuck,      // the radio did not leave transmit by itself
};

const char *radio_result_name(RadioResult r);

// Whether a receiver may have heard the burst, wholly or in part. False only for
// the refusals that come before the radio is loaded; a new result counts as
// heard until shown otherwise.
inline bool radio_may_have_sent(RadioResult r)
{
  return r != RadioResult::NoRadio && r != RadioResult::BadRequest && r != RadioResult::BadConfig &&
         r != RadioResult::DutyLimit;
}

// One on-off-keyed burst: chips packed eight to a byte, first chip in bit 7,
// 1 = carrier on. The radio adds nothing to them.
struct RadioBurst {
  const uint8_t *chips;
  size_t len;
  uint32_t freq_hz;
  uint16_t chip_us;
  int8_t power_dbm;
};

// The radio seam. An implementation owns the regulatory guards (band, power,
// airtime) and must leave the transmitter off when send() returns, so that no
// protocol above it can bypass either.
class PacketRadio
{
public:
  virtual RadioResult sleep() = 0;
  virtual RadioResult send(const RadioBurst &burst) = 0;
};
