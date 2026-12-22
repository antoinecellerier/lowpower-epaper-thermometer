# Heater control

Optional thermostat for X2D heater receivers, over an SX1231 radio. Bench results are in
[heater-control-validation.md](heater-control-validation.md).

The protocol facts, the evidence behind each timing rule and the plans for later
features are in the [acova-x2d](https://github.com/antoinecellerier/acova-x2d) repository,
`docs/integration.md` and the files it links (read at `fc9002c`). This file covers
what this firmware does.

## Build selection

Two flags in the rig header, options listed in `include/rigs/_template.h`:

| Flag | Meaning |
|---|---|
| `USE_RADIO_SX1231` | the radio is fitted; needs its four pins. Puts it to sleep at boot, with or without heating |
| `USE_HEATER_CONTROL` | regulate a heater through it; a build error without a radio |

The first flag stands alone because the radio powers up in standby, drawing
1.25 mA (datasheet). Any firmware for a board that carries one has to put it to
sleep. Without either flag, `src/heat/` compiles to nothing.

Through deep sleep the firmware holds SCK and MOSI low. Left to float, they cost
the radio 140 to 175 uA where it sleeps at 0.14 uA
([measured](heater-control-validation.md#radio-pins-in-deep-sleep-xiao-rig-2026-12-21)).

Only rig so far: `xiao-bigscreen-heat`, wired as in
[wiring.md](wiring.md#rfm69cw-radio-on-the-xiao-rig).

| Env | For |
|---|---|
| `seeed_xiao_esp32c6_heat_debug` | the bench: assumes a USB cable (`ASSUME_USB_POWER`), stays awake, samples every 5 s. `-DDISABLE_USB_WINDOW` makes it deep-sleep |
| `seeed_xiao_esp32c6_heat_release` | a battery: deep sleep, a sample a minute, no serial output |

Both use `partitions-heat.csv`, which has an area for the heating log.

## Settings

Compile-time, read in one place (`heat_settings()` in `src/heat/Heat.cpp`). Settings in NVS
would also need the build errors in `HeatConfig.h` as checks at run time:

| Macro | Default | |
|---|---|---|
| `HEAT_COMFORT_C` | 19.0 | held during comfort hours |
| `HEAT_ECO_C` | 16.0 | held the rest of the day, and once the room stops following |
| `HEAT_COMFORT_START`, `HEAT_COMFORT_END` | 0, 0 | comfort hours, in minutes after local midnight; equal means all day |
| `HEAT_MAX_C` | 25.0 | no demand at or above this reading |
| `HEAT_X2D_HOUSE`, `HEAT_X2D_SRC` | `0x1234`, `0x00` | the made-up address; a real one goes in `include/local-secrets.h` only |
| `HEAT_X2D_POWER_DBM` | -2 | transmit power, -18 to 10; the radio layer caps it at 10. -2 is the lowest a real heater decoded (acova-x2d); on air it is 9 dB below 10 and 10 dB above -4, as the radio's power jumps between -3 and -2 |

The target is eco until the clock is set. Heating starts at the start of the
comfort hours, so the room reaches the target some time after.

A room is a build flag: `USE_HEATER_CONTROL_ROOM_B` selects its hours and
temperatures in the rig header (17.5 C from 11:00 to 22:00, else 14 C) and its
address in `local-secrets.h`.

A build with mock or dummy temperatures and a real address is a compile error.

## The three seams

Each is an interface in `src/heat/` that knows nothing about the one below it.

| Seam | Interface | Implementation | Owns |
|---|---|---|---|
| Control scheme | `HeatController` | `PiController` | when heat is wanted |
| Protocol | `HeatLink` | `X2dLink`, `X2dFrame` | what is sent and when |
| Radio | `PacketRadio` | `Sx1231` over `RadioBus` | the carrier and its legal limits |

- The controller returns a state (on, off, off with nothing planned), not an
  event. A missed or repeated step therefore loses nothing.
- The link turns that state into at most one burst per step, and says when it
  next has something to do.
- `heat_loop_step()` in `HeatLoop.h` runs the two and returns the earlier of
  their deadlines. `start_deep_sleep()` shortens its timer to that.
- Times are seconds of the RTC timer, which runs through deep sleep. Time syncs
  do not move it.

To add one: implement the interface with an all-zero-is-clean state struct, choose
it in `heat_step()`, and add its rows to `tools/heattest`. Its state lives where the
current one's does:

- A controller's in `HeatControlState` (`HeatLoop.h`, `.rtc_noinit`), so that a
  crash keeps the limits; bump `HEAT_STATE_MAGIC`.
- A link's in ordinary RTC memory (`s_link` in `Heat.cpp`), so that a crash sends
  the order again.
- A radio keeps none but the airtime count, which `AirtimeGuard` holds.

Past the loop, the rest knows the PI controller: the log records its state and
settings (`HeatLog.h`), and the panel, the charts and the replay read them back
(`HeatPanel.h`, `HeatHistory.cpp`, `tools/heatlog.py`, `tools/heattest/replay`).
Another control scheme changes all of these.

### Control: `PiController`

A 15-minute cycle, heat on from its start for a whole percentage of it. On-time
is at least 153 s and off-time at least 99 s, or none. Band 1.5 C and integral
time 60 minutes are guesses to tune on a heater.

- The integral is frozen at zero and at full demand, and credited with one cycle
  at most after a gap.
- A coprocessor that has taken no sample for five periods (at least a minute)
  counts as a failed read: its last value stays readable and would look live. The
  firmware reads the sensor directly and reloads the coprocessor.
- This state outlives a panic, so a crash does not restart the limits below.
- A sensor fault or a reading at `HEAT_MAX_C` turns the heat off at once, until
  the next cycle.

Limits on full demand, which is any cycle with 80 % on-time or more. They are
fields of `PiConfig`, and the values are guesses to set on recorded curves. A new
setting goes in `pi_config_fields()` and in `PI_SETTINGS` in `tools/heatlog.py`,
which `check_log.py` compares.

| Event | Effect |
|---|---|
| 6 hours at full demand | holds `HEAT_ECO_C` for 6 hours, then tries the target again |
| The room gains 0.5 C, or a cycle needs less than 80 % | the 6 hours start again |
| During the wait | 50 % on-time at most, as the reading itself is in doubt |
| The room loses 0.5 C during the wait | the target again at once: the heat was arriving |
| 24 hours at full demand in all | the next wait runs its whole 6 hours |

A cycle cut short by a failed reading counts for as long as it ran, and the time
without a reading does not count.

Reaching the target clears all of them, and `! NOHEAT`, which shows from the first
wait until then. With a schedule that is the higher target: a room can be above
eco with the heater off. A change of target starts only the 6 hours again.

### Protocol: `X2dLink`

- Demand is sent when it changes, and again 25 minutes after the last burst.
- The level follows an "on" by 2 minutes, in its own burst, when the last one is
  over 50 minutes old.
- The "off" that ends a heating period is repeated after 150 s or more. The one
  that ends a cycle's on-time is not.
- After an hour off it sends nothing; the receiver opens its relay by itself.
- A failed order that may still have been heard leaves the receiver's state
  unknown, so the next order is sent whichever it is.
- A shutdown by the button sends an "off" first.
- A failed burst is not counted as sent. It is retried after 60 s, doubling up to
  240 s. A changed demand does not wait for that.

### Radio: `Sx1231`

The radio sends from its own buffer and returns to sleep by itself. The driver
enforces these, so that no protocol can bypass them:

- Before each burst every register it depends on is written and read back. There
  is no reset line, and a stray SPI frame may have changed any of them.
- The frequency and modulation are then read from the radio: on-off keying
  between 868.0 and 868.6 MHz, or nothing is sent.
- Power is capped at 10 dBm.
- Airtime is limited to 1 % of any rolling hour, 36 s. The count is in
  `.rtc_noinit`, because a panic clears ordinary RTC memory and a crash loop
  sends after every boot. A count that fails its check allows 2 s in the first
  hour.
- The processor waits out the burst, then forces the radio to sleep and checks it.

## On the panel

The target and a strip of heat on the 24 h chart, the hours of heat per day under
the 30-day chart, and a radiator sign with what the heater is doing. What each looks
like is in [heater-display-design.md](heater-display-design.md). Not yet checked on a
board.

Nothing about the heating causes a redraw. It all updates when something else
redraws the panel, badges included.

The charts are read back from the heating log at each redraw
(`src/heat/HeatHistory.cpp`). Nothing else is kept for them but the finished days.

- Heat is what the radio sent, not what the controller wanted. An order that failed
  changes nothing, and an "on" counts for an hour at most, as in the receiver.
- The target is the one the controller acts on: eco while it waits after `! NOHEAT`.
- Where the log has a gap or a pause, so have the charts: no target, no heat. A day without any
  record has no bar.
- Records from before the clock was set are placed once it is, from the first offset
  of that run. Until the clock is set both charts are empty of heating.
- Days are calendar days in local time, of 23 or 25 hours when the clock changes.
- A redraw reads the last day or so: 32 reads of flash at most in the simulated run
  of two weeks (`make -C tools/heattest`, 2026-12-20). The 30 finished days are kept
  in RTC memory, and read again after a boot and at the first redraw after midnight.

| Badge | Meaning |
|---|---|
| `! NORF` | the last attempt to use the radio failed |
| `! RFLIM` | the last burst was refused by the airtime limit |
| `! NOHEAT` | full demand ran into its limit, and the target not reached since |
| `! NOLOG` | the heating log did not take the last record |

## The heating log

What a run on battery leaves behind, to review the control and the battery use
afterwards: every decision, in 512 KB of flash of its own (`src/heat/HeatLog.h`).
The temperature archive knows nothing of it.

- One 16-byte record per controller step, written before the radio is used. What the
  radio then did goes in the next one, with how long the last wake took and whether
  the screen was redrawn.
- A step within a minute of the last record that changed nothing is left out. On USB
  there is one every 5 s.
- Events: restarts and their cause, changes of target, an unknown sensor identity,
  shutdown by the button. All settings and the firmware version once a day, and after
  a restart unless the same ones are among the last records on a clock that went on.
- Times are the controller's clock. Its offset to the wall clock is recorded at the
  start, once a day and whenever it moves by more than 30 s.
- The controller is given the reading rounded to the 0.01 C the log holds, so a
  recorded run replays to the same decisions.
- A ring, the oldest 4 KB overwritten first: 32,640 records, over 100 days at the 250
  or so a day of a simulated run.
- After 8 restarts within 256 records nothing is written until the board has run
  for an hour. A board on a flat pack restarts over and over, and would write
  over the run that ended that way. Resets a host asks for, by flashing or
  opening the port, do not count. On the XIAO C6 they restart as `ESP_RST_USB`,
  with the boot banner `rst:0x15 (USB_UART_HPSYS)`: the overnight log of
  2026-12-20 holds them as `reason=usb`.

`! NOLOG` means there is no such area (a build flashed with the other partition
table), the flash refused, or that pause. Heating goes on without it.

```bash
python3 tools/history.py backup               # also saves <name>-heat.bin; resets the board
python3 tools/heatlog.py show FILE            # restarts, settings, counts per day
python3 tools/heatlog.py days FILE            # hours of heat per day, as on the panel
python3 tools/heatlog.py csv FILE             # one row per record
python3 tools/heatlog.py replay FILE band_c=2.0 # what other settings would have decided
```

A replay is fed the recorded temperatures, which other settings would have changed:
it shows how they react, not how warm the room would have been.

The time and charge of a write are not measured.

## Host tests

`make -C tools/heattest` compiles `src/heat/` natively, all but `Heat.cpp`, with
the address and undefined-behaviour sanitizers.

| File | Against |
|---|---|
| `test_airtime.cpp` | corrupted memory, clock restarts, the window's edges |
| `test_x2d_frame.cpp` | `vectors.h`, exported from the reference encoder; a separate decoder |
| `test_controller.cpp` | scripted readings; a simulated room for four days; failing heaters and sensors for seven |
| `test_link.cpp` | a radio that records what it is given |
| `test_radio.cpp` | a model of the chip's registers, with faults |
| `test_loop.cpp` | the three layers together for three days, rebuilt at every wake |
| `test_schedule.cpp` | hours around midnight, no clock |
| `test_log.cpp` | a flash that loses power mid-write; restart loops; writes a two-week run |
| `test_history.cpp` | that run's real heater, minute by minute and day by day; power losses, clock changes, failed orders, damage |
| `test_panel.cpp` | the sign on the panel: each cause of a fault, the edges of a cycle, a day of the real controller |
| `check_log.py` | that run, read back by `heatlog.py` and replayed: no decision may differ, nor the heat of any day |

`make -C tools/heattest vectors ACOVA=<acova-x2d>` regenerates the vectors.
The simulated room says the loop is sound, not that its constants suit a real one.

## Before a real heater

The control loop has only run against the made-up address; a real heater has had
four single orders. Open:

- A first run on a real heater is watched, and its temperature curve recorded:
  every constant above is a guess.
- The heating log has run on USB only, for minutes: not in deep sleep, nor over a
  power loss.
- The BMP581 once gave chip ID 0x3b at the first read after a flash
  (2026-12-20). The reading was discarded. Cause unknown.
- A heater that can barely reach the target counts as failing, because its last
  0.5 C takes over 6 hours. The room then drops toward eco and back.

What the limits do, simulated (`make -C tools/heattest`, 2026-12-20): seven days
from 10 C, 5 C outside, a 10-hour room, target 19 C, eco 16 C. Real room over the
last two days:

| Case | Room | Heat on | `! NOHEAT` |
|---|---|---|---|
| Full heat ends at 25 C | 19.0 C | 70 % | no |
| Full heat ends at 20 C | 19.0 C | 93 % | no |
| Full heat ends at 18 C | 14.3 to 17.4 C | 89 % | yes |
| Heater deaf | 5.0 C | 76 % | yes |
| Reading stuck at 12 C | 19.0 to 21.7 C | 76 % | yes |
| Reading stuck at 17 C | 12.2 to 17.8 C | 50 % | yes |
| Sensor reads 8 C low | 20.1 to 24.5 C | 92 % | yes |

A wrong reading is limited, not detected: one sensor cannot tell that it is
wrong. The longer-term detectors are in acova-x2d `docs/integration-control.md`,
"Knowing whether the heaters follow".

## Not built

- The ESP32-E. It compiles, but `post_build_check_rtc.py` fails the build: the RTC
  sections end at word 1864, past `ULP_DATA_BASE` at 1800 (debug build,
  2026-12-19).
- A short wake that only sends. Every edge is a full wake, about 200 more a day
  in the simulated room. Those wakes also advance
  `boot_count`, which paces the first time sync and the repaint of a sensor fault.
- Settings in NVS, a console, entry on the device, a weekly programme, starting
  early to be warm at a set time.
- Holding the output while on USB, where the sensor reads high. The XIAO cannot
  sense USB power.
- Sending "off" before a low-battery shutdown. Not wanted (2026-12-22): the receiver
  opens its relay by itself, so the worst case is about an hour of extra heating, and
  the last of the battery goes to the shutdown screen.
- Open windows, mild days, and learning whether the heaters follow.
- Reception and learning an address.
