#pragma once
#include "HeatController.h"
#include "PacketRadio.h"

// The protocol seam: turns a wanted state into bursts and owns the timing rules
// the receiver needs. Sends at most one burst per step.

enum class HeatOrder : uint8_t { None = 0, On, Off, Level, OffAgain, OnKeepAlive, OffKeepAlive };

// Whether a receiver that heard it heats.
inline bool heat_order_heats(HeatOrder o)
{
  return o == HeatOrder::On || o == HeatOrder::Level || o == HeatOrder::OnKeepAlive;
}

// tools/heatlog.py's ORDERS.
inline const char *heat_order_name(HeatOrder o)
{
  static const char *const names[] = {"none", "on", "off", "level", "off again", "on keep-alive", "off keep-alive"};
  return names[(int)o];
}

struct LinkReport {
  bool tried;         // a burst was attempted
  HeatOrder order;    // what it was, for the log
  RadioResult result; // only when tried
  int64_t next_s;     // when to step again at the latest; HEAT_NEVER if nothing is due
};

#define HEAT_NEVER INT64_MAX

class HeatLink
{
public:
  virtual LinkReport step(int64_t now_s, const HeatRequest &request, PacketRadio &radio) = 0;
};
