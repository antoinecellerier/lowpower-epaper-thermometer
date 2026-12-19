#pragma once
#include "HeatController.h"
#include "PacketRadio.h"

// The protocol seam: turns a wanted state into bursts and owns the timing rules
// the receiver needs. Sends at most one burst per step.

struct LinkReport {
  bool tried;         // a burst was attempted
  const char *frame;  // what it was, for the log
  RadioResult result; // only when tried
  int64_t next_s;     // when to step again at the latest; HEAT_NEVER if nothing is due
};

#define HEAT_NEVER INT64_MAX

class HeatLink
{
public:
  virtual LinkReport step(int64_t now_s, const HeatRequest &request, PacketRadio &radio) = 0;
};
