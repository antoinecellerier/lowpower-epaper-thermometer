#pragma once
#include <stdint.h>

// The control-scheme seam: readings and targets in, a demand out. No IDF, no
// radio, no wall clock. Times are seconds on a clock that keeps running through
// deep sleep and that no time sync moves.

struct HeatReading {
  bool ok;
  float temp_c;
};

struct HeatTargets {
  float target_c;
  float eco_c; // fallback when the room stops following
  float max_c; // no demand at or above this, whatever the target
  // The highest target of a schedule: only reaching it clears the limits on full
  // demand. 0 without a schedule, where reaching target_c does.
  float top_c = 0;
};

enum class HeatDemand : uint8_t { Off = 0, On = 1 };

// How long a receiver follows an order when no other comes, then opens its relay.
// So a demand counts as heat for that long at most.
#define HEAT_ORDER_HOLDS_S 3600

// A state, not an event: the same request repeated means nothing changed, and a
// step that never ran loses nothing. Turning changes into orders is the link's
// job.
struct HeatRequest {
  HeatDemand demand;
  bool idle;       // off with no heat planned, as opposed to the off part of a cycle
  uint8_t percent; // on-fraction of the running cycle
  bool no_heat;    // full demand for too long, and the target not reached since
  int64_t next_s;  // when to step again at the latest
};

class HeatController
{
public:
  virtual HeatRequest step(int64_t now_s, const HeatReading &reading, const HeatTargets &targets) = 0;
};
