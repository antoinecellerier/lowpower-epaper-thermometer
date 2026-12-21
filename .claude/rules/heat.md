---
paths:
  - "src/heat/**"
  - "tools/heattest/**"
  - "include/rigs/*heat*"
---

# Heater control rules

Design and contracts: `docs/heater-control.md`. Protocol facts and the evidence
for each timing rule: the [acova-x2d](https://github.com/antoinecellerier/acova-x2d)
repository, not this one.

- **Transmitting is a real-world action.** The link has no authentication. Send
  to a real house code only when the user asks for that test; every bench build
  uses the made-up `1234/00`.
- **A house code never reaches a tracked file**, nor a log pasted into one. It
  belongs in `include/local-secrets.h`, which you do not need to read.
- **A board that carries the radio needs `USE_RADIO_SX1231` in every firmware**,
  heating or not: it powers up in standby and drains the pack.
- **Guards stay in the radio layer** (band, power, airtime, forced sleep). Never
  move one up or add a way around it. Airtime lives in `.rtc_noinit`: a crash
  loop must not reset it.
- **Changing what a block in `HeatLoop.h` holds or means bumps
  `HEAT_STATE_MAGIC`**, never `RTC_STATE_VERSION`. The controller's state is in
  `.rtc_noinit`, so that a crash does not restart the limit on full demand; the
  link's is not, so that a crash sends the order again.
- **The log format is in `HeatLog.h` and `tools/heatlog.py`**: change both, and bump
  `HEAT_LOG_FORMAT` when a record changes meaning. `HeatHistory.cpp` reads it too,
  and `tools/heattest/replay` takes what `heatlog.py` reads from it. Whatever the controller's `step` is given
  must be in the log, or a replay no longer gives the same decisions: its settings
  through `pi_config_fields()`.
- **No real heater until "Before a real heater" in `docs/heater-control.md` is
  settled**, even when asked for that test: point at it first.
- **New behaviour lands with its rows in `tools/heattest`**, and a bug fix with
  the case that failed. Check that the case fails without the fix.
- **Everything stays behind the flags.** A rig without them must not grow.
- **No burst while the panel refreshes**, and no SPI during a burst: they share a
  bus, and traffic disturbs the carrier.
- A rig header spells out its panel `#define`. The build and the upload gate read
  the file's text and do not follow includes.
