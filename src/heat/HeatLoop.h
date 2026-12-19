#pragma once
#include "HeatLink.h"
#include "PiController.h"
#include "X2dLink.h"
#include <string.h>

// Everything that has to survive deep sleep, in one block with its own version.
// Bump the magic when any of it changes meaning; a wrong one starts clean, with
// the demand off. Kept apart from RTC_STATE_VERSION so a heating change never
// resets the thermometer's own state.
#define HEAT_STATE_MAGIC 0x48450001

struct HeatState {
  uint32_t magic;
  uint32_t size;
  PiState control;
  X2dState link;
};

inline void heat_state_check(HeatState &s)
{
  if (s.magic == HEAT_STATE_MAGIC && s.size == sizeof(HeatState))
    return;
  memset(&s, 0, sizeof(s));
  s.magic = HEAT_STATE_MAGIC;
  s.size = sizeof(HeatState);
}

struct HeatStep {
  HeatRequest request;
  LinkReport link;
  int64_t next_s;
};

// One pass over the three seams.
inline HeatStep heat_loop_step(int64_t now_s, const HeatReading &reading, const HeatTargets &targets,
                               HeatController &controller, HeatLink &link, PacketRadio &radio)
{
  HeatStep r;
  r.request = controller.step(now_s, reading, targets);
  r.link = link.step(now_s, r.request, radio);
  r.next_s = r.link.next_s < r.request.next_s ? r.link.next_s : r.request.next_s;
  return r;
}
