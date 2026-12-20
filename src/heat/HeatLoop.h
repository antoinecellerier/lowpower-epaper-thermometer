#pragma once
#include "Crc32.h"
#include "HeatLog.h"
#include "HeatLink.h"
#include "HeatSchedule.h"
#include "PiController.h"
#include "X2dLink.h"
#include <math.h>
#include <string.h>

// The controller's state, the one block that outlives a reset. Bump the magic
// when it changes meaning; a wrong one starts clean, with the demand off. Kept
// apart from RTC_STATE_VERSION so a heating change never resets the thermometer's
// own state.
#define HEAT_STATE_MAGIC 0x4845000A

// Must live in .rtc_noinit: a panic, watchdog or brownout reset must not restart
// the limit on full demand. (The link's state is ordinary RTC memory, which such a
// reset clears: the burst it cut short is sent again.)
struct HeatControlState {
  uint32_t magic;
  uint32_t size;
  PiState control;
  uint32_t check;
};

inline void heat_state_seal(HeatControlState &s)
{
  s.check = crc32_of(&s, offsetof(HeatControlState, check));
}

// False when it had to start clean.
inline bool heat_state_check(HeatControlState &s)
{
  if (s.magic == HEAT_STATE_MAGIC && s.size == sizeof(s) &&
      s.check == crc32_of(&s, offsetof(HeatControlState, check)))
    return true;
  memset(&s, 0, sizeof(s));
  s.magic = HEAT_STATE_MAGIC;
  s.size = sizeof(s);
  heat_state_seal(s);
  return false;
}

// What the controller is given and what a log keeps, so that a recorded run can be
// replayed to the same decisions.
inline int16_t heat_centi(float temp_c)
{
  return (int16_t)lroundf(fminf(fmaxf(temp_c, -300), 300) * 100);
}

struct HeatStep {
  HeatRequest request;
  LinkReport link;
  int64_t next_s;
};

// One pass over the three seams. `state` is what the controller runs on.
inline HeatStep heat_loop_step(int64_t now_s, const HeatReading &reading, const HeatTargets &targets,
                               HeatController &controller, HeatControlState &state, HeatLink &link,
                               PacketRadio &radio, HeatRecorder *recorder = nullptr)
{
  HeatStep r;
  const int16_t centi = reading.ok ? heat_centi(reading.temp_c) : 0;
  const HeatReading seen = {reading.ok, centi / 100.0f};
  const PiState before = state.control;
  r.request = controller.step(now_s, seen, targets);
  // Both before the radio: a crash there must neither void the state nor hide
  // what led to it.
  heat_state_seal(state);
  if (recorder)
    recorder->decided(now_s, reading.ok, centi, targets.target_c, r.request, state.control,
                      memcmp(&before, &state.control, sizeof(before)) != 0);
  r.link = link.step(now_s, r.request, radio);
  if (recorder)
    recorder->sent(r.link);
  r.next_s = r.link.next_s < r.request.next_s ? r.link.next_s : r.request.next_s;
  return r;
}

// When the next step is due at the latest: the controller's or the link's next
// edge, or the next change of target.
inline int64_t heat_next_s(const HeatStep &step, int64_t now_s, const HeatSchedule &schedule,
                           int32_t second_of_day)
{
  const int64_t change_s = now_s + heat_schedule_wait_s(schedule, second_of_day);
  return step.next_s < change_s ? step.next_s : change_s;
}

// How long to sleep for it: a second late rather than early, as an early wake finds
// nothing due and costs another one.
inline int64_t heat_wait_s(int64_t next_s, int64_t now_s)
{
  const int64_t wait = next_s - now_s + 1;
  return wait < 1 ? 1 : wait;
}

struct HeatWake {
  HeatTargets targets;
  HeatStep step;
  int64_t next_s; // heat_next_s()
};

// A wake's step as the device runs it, all but the hardware: the targets of the
// hour, the step, and when the next one is due.
inline HeatWake heat_wake(int64_t now_s, const HeatReading &reading, int32_t second_of_day,
                          const HeatSettings &settings, HeatControlState &control, X2dState &link_state,
                          PacketRadio &radio, HeatRecorder *recorder)
{
  heat_state_check(control);
  HeatWake w;
  w.targets = heat_targets(settings.schedule, settings.max_c, second_of_day);
  PiController controller(control.control, settings.control);
  X2dLink link(link_state, settings.link);
  w.step = heat_loop_step(now_s, reading, w.targets, controller, control, link, radio, recorder);
  w.next_s = heat_next_s(w.step, now_s, settings.schedule, second_of_day);
  return w;
}

// For a device about to go off for good: leaves the receiver at "off". Tries again
// without waiting, as nothing will run later.
inline LinkReport heat_loop_stop(int64_t now_s, HeatLink &link, PacketRadio &radio)
{
  const HeatRequest off = {HeatDemand::Off, true, 0, false, HEAT_NEVER};
  LinkReport r = link.step(now_s, off, radio);
  for (int i = 0; i < 2 && r.tried && r.result != RadioResult::Ok; i++)
    r = link.step(r.next_s, off, radio);
  return r;
}

// Whether the coprocessor has stopped sampling, judged from its count of good
// samples since the last look. Its last value stays readable and plausible, and
// would be regulated on for ever. True once per `limit_s`, which leaves a
// restarted coprocessor the time to deliver.
inline bool heat_samples_stopped(int64_t &last_s, int64_t now_s, uint32_t samples, int64_t limit_s)
{
  const bool known = last_s > 0 && last_s <= now_s;
  if (samples == 0 && known && now_s - last_s <= limit_s)
    return false;
  last_s = now_s;
  return samples == 0 && known;
}
