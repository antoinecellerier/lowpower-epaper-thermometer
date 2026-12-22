# E-Paper Display Design

## Overview

Dashboard-style layout with a large, distance-readable temperature as the primary element,
two trend charts (24-hour Catmull-Rom sparkline and 30-day spline curves), battery/time info,
and a compact debug footer. The layout adapts to all supported display sizes via proportional
zone computation -- no hardcoded coordinates per display.

With heater control the charts and the status area carry more, described in
[heater-display-design.md](heater-display-design.md). A build without it draws what
is below.

## Display Sizes

| Panel | Resolution (after rotation) | Layout | Rotation |
|---|---|---|---|
| USE_290_I6FD (2.9") | 296x128 | Landscape | 1 |
| USE_213_M21 (2.13") | 212x104 | Landscape | 1 |
| USE_154_Z90 (1.54" 3-color) | 200x200 | Stacked | 2 |
| USE_154_M09 (1.54") | 200x200 | Stacked | 2 |
| USE_154_GDEY (1.54") | 200x200 | Stacked | 2 |
| USE_576_T81 (5.76") | 920x680 | Stacked | 0 |

## Layout Zones

The layout is determined by aspect ratio: `landscape = (width > height * 1.5)`.

### Landscape (296x128, 212x104)

```
+----------------------------------+------------------------------------------+
|                                  |  23 .....  .  .  .  .     .              |
|         22.3 C                   |                 .  . .  . . .            |
|                                  |  18                                      |
|                                  +------------------------------------------+
|                                  |  25  ~max~     ~avg(dotted)~    ~min~    |
|  [bat] 3.84V          13:42     |  16                                      |
+----------------------------------+------------------------------------------+
| 12d 17r/d 11cd8dd #847 r203 s2h lp50820                                    |
+----------------------------------------------------------------------------+
```

- **Temperature**: left 45% width, full content height
- **Sparkline**: right 55% width, top 62% of content height
- **Monthly chart**: right 55% width, bottom 38% (skipped if content height < 110px)
- **Info bar**: embedded at bottom of temp zone (compact Org_01 font)
- **Footer**: bottom 10px, full width

The temperature font is sized from this zone's dimensions, not picked by a
height threshold — see Typography.

### Stacked (200x200, 920x680)

```
+-------------------------------+
|           22.3 C              |
+-------------------------------+
| 23 .....  .  .  .     .      |
|              .  . . . .       |
| 18                            |
+-------------------------------+
| 25  ~max~  ~avg(dotted)~ ~min~|
| 16                            |
+-------------------------------+
| [bat] 3842mV          13:42  |
+-------------------------------+
| 12d 17r/d 11cd8dd #847 r203  |
+-------------------------------+
```

Stacked zone proportions (large display, remaining height >= 400px after info + footer):
- **Temperature**: 25%
- **Sparkline**: 42%
- **Monthly chart**: 33% (remainder)
- **Info bar**: 30px fixed
- **Footer**: 24px fixed

Stacked zone proportions (small display, remaining < 400px):
- **Temperature**: 38%
- **Sparkline**: 38%
- **Monthly chart**: 24% (remainder)
- **Info bar**: 22px fixed
- **Footer**: 10px fixed

## Typography

All text is rendered at `setTextSize(1)` -- no integer scaling, no aliasing artifacts.

The temperature font is **generated per panel**, not chosen from this table.
`scripts/generate_font.py` recomputes the point size from the temperature zone's
own dimensions — height constraint fills ~80% of the zone at ~1.4px per pt, width
constraint fits `XX.X C` at ~4.8px per pt, whichever is smaller, capped at 80pt by
`GFXglyph`'s `int8_t yOffset`. It emits `include/generated/font_config.h`, and the
renderer looks the panel up in it via `get_temp_font(w, h)`. Sizes that land on a
library font (9/12/18/24pt) reuse it; the rest are generated. So the point size for
a given panel is whatever the generator last computed — read `font_config.h`, don't
assume. `tools/sim` runs the generator with `--all` so one binary carries every
panel's font.

Everything else comes from this table:

| Element | Font | Condition |
|---|---|---|
| "C" suffix | Same font as temperature digits | always matches the big font |
| Sparkline Y labels | FreeSans12pt | large zones (chart_h >= 100) |
| Sparkline Y labels | TomThumb | small zones |
| Sparkline X labels | FreeSans9pt | large zones |
| Sparkline X labels | TomThumb | small zones |
| Monthly Y labels | FreeSans12pt | large zones (chart_h >= 80) |
| Monthly Y labels | TomThumb | small zones |
| Monthly X labels | FreeSans9pt | large zones |
| Monthly X labels | TomThumb | small zones |
| Info bar (battery, time) | FreeSans12pt | large (w >= 600) |
| Info bar (battery, time) | FreeSans9pt | normal (160 <= w < 600) |
| Info bar (battery, time) | Org_01 | compact (w < 160, landscape embed) |
| Footer | FreeSans12pt | large (zone w >= 600) |
| Footer | Org_01 | small |

## Data Points

### Temperature Zone
- Current reading centered with "C" suffix (same big font as digits, 12px gap)
- Vertically and horizontally centered in zone
- No trend arrow, no delta, no min/max -- just the number

### 24-Hour Sparkline
- Fixed 24h time window, readings plotted at true timestamps
- Catmull-Rom spline interpolation for smooth curves
- Line breaks at gaps > 4 hours
- Y-axis auto-scaled: a tenth of the range free above (minimum 0.3), a few pixels below, 1 degree C minimum range
- Current reading marked with filled dot (radius 4 large, 2 small)
- Thicker line (2px) on large displays (chart_h >= 100)
- Spline resolution: 16 steps/segment large, 8 medium, 4 small
- Adaptive gridline step: 1 degree when chart_h >= 100 and range <= 8, else 2;
  on small charts `max(2, range/2)`
- Dotted gridlines (8px spacing large, 5px small)
- X-axis labels at 6-hour wall-clock marks (0h, 6h, 12h, 18h), shown only when chart_h > 30

### 30-Day Monthly Chart
- Two rendering paths based on display width:
  - **Large displays** (chart_w >= 400, e.g. 920x680): hourly resolution showing
    all 720 HourlyEntry points as three Catmull-Rom splines — avg (solid thick),
    max (arc-length dotted), min (arc-length dotted). Daily temperature cycles
    and transient events are visible.
  - **Small displays** (chart_w < 400): daily summaries derived from hourly data
    at render time. Three splines — avg (solid thick), max (arc-length dotted),
    min (arc-length dotted) on large zones (chart_h >= 60); single avg spline on
    small zones.
- Arc-length dotted lines use `draw_spline_dotted` (~2px spacing) for envelope (min/max) curves
- Thick lines (2px) on large zones (chart_h >= 80)
- Skipped entirely if zone height < 20px
- Y range: overall min/max, padded as the sparkline is
- Adaptive gridline step: same logic as sparkline
- Y labels suppressed near bottom edge to avoid overlap with X-axis date labels
- X-axis date labels every 7th day in "Mar 7" format (month abbreviation + day number)
- Date labels shown only when chart_h > 20 and total_pts > 7

### Info Bar
- Battery icon with proportional fill level (from the board's shutdown
  voltage, `include/BatteryLevels.h`, to 4200mV; nub on right end)
- Three tiers based on zone width:
  - **Compact** (w < 160, landscape embed): 12px wide icon, voltage as "X.XXV", Org_01 font
  - **Normal** (160 <= w < 600): 18px wide icon, voltage as "NNNNmV", FreeSans9pt
  - **Large** (w >= 600): 28px wide icon, voltage as "NNNNmV", FreeSans12pt
- Date and time right-aligned, longest variant that fits the space left by the
  battery text: `Mon D YYYY  HH:MM`, then `Mon D  HH:MM`, then `HH:MM` alone.
  With the clock not set (year < 2024) it is `--:--`, so a bogus clock never
  prints a bogus date or time.
- Icon and text vertically centered in zone
- Low battery: icon and voltage drawn in EPD_RED (falls back to black on non-3-color
  panels), the icon empty with a `!` in it (after it in the compact tier), and
  `! LOW BAT` in the status line on every panel

### First screens
- `no history yet` in place of the 30-day chart until the first hour is complete
- With the clock not set, the time reads `--:--` and the 24-hour chart gives way to
  `clock not set, nothing is recorded`, or `no clock, no history` on small panels
- Then also `press reset to try WiFi again`, where the build has a network to try: a
  reset tries at once, while the board alone waits for a set number of wakes

### Empty battery
- The last screen before the board switches itself off: the dashboard with `EMPTY` in
  place of the temperature, and how to start again, since charging alone does not
- The info bar keeps the date and the year before the time and the voltage: the screen
  may stay for months, and the voltage is always near the cutoff
- The charts stay. They add 33 ms of drawing on the 920x680 (`docs/notes.md`,
  2026-12-22)
- Heating builds say `heating off`. No order is sent: the receiver opens its relay by
  itself, within an hour of the last one (`docs/heater-control.md`)

- If the board resets while drawing it, it rests for a minute and draws it once more
  (`resume_shutdown()`). A second reset leaves it off, with the panel as it is

### Switched off
- After a shutdown by the button. The panel is cleared, then redrawn white with one
  line at the bottom, two on panels under 250 px: `OFF`, the date with its year, and how to start
- White because a panel may be stored like this. Waveshare advises refreshing to white
  before long storage; no advice from Good Display was found (2026-12-22)

### Footer
- Separated from content by 1px horizontal line
- For a look at a running device without plugging it in. Most useful first; a fault
  that has a badge is not repeated here. `121d 43r/d 11cd8dd #6434 r5225 s13d lp174271`
- `build_footer_text()` is the source of truth. In order:
  - `Nd` -- uptime since the last power-on, flash or crash (`40m`, `5h`, `3d4h`; no
    hours from 10 days on). Left out, with `Nr/d`, while the start is not recorded
  - `Nr/d` -- refreshes per day, averaged over the uptime; from the first full day
  - only when there is something to say: `w:?<hex>` an unmapped wake cause (raw
    bitmap), `eN` LP errors, `uN` ULP loads when > 1, `c<ppm>` drift correction,
    `b27:N` false button reads
  - the git hash of the build, with `+` for uncommitted changes (`-dirty` elsewhere)
  - `#N` -- boot count, that is wakes of the main processor
  - `rN` -- display refresh count
  - `sN` -- age of the last successful NTP sync (`45m`/`7h`/`21d`). A sync that
    fails has the `! NOSYNC` badge
  - `lpN` -- LP core wake count, omitted at 0: ULP FSM boards don't count it
- A field that does not fit is left out whole, since half a counter reads as a
  smaller one. Later fields that do fit still show. The 200x200 has no room for `lpN`
  on a long run.
- When the hash does not fit, `render_status_indicators()` shows it as a badge, so the
  build stays identifiable.
- FreeSans12pt when the footer zone is >= 600 wide, Org_01 otherwise

## Mock Data

Compile-time flag `MOCK_DISPLAY_DATA` fills history buffers with synthetic data.
Defined in `include/MockData.h` (shared between device and simulator):

- **24h sparkline**: Piecewise linear indoor profile (20 control points) with
  variable reading density -- clustered during morning warmup and evening cooldown,
  sparse during stable daytime periods. Small deterministic noise added.
- **30-day hourly**: 720 HourlyEntry values generated from a gradual spring warming
  profile (+0.08 degrees C/day) with a cold snap (days 12-16), weekend warmth bump,
  realistic ~3 degree C daily ranges. Includes in-progress hour accumulator.
- **Heating** (`mock_fill_heat`): a day of target and heat, and 31 days of hours. In the
  firmware only for a rig that heats.
- **DisplayStats**: Pre-filled with boot_count=847, refresh_count=203, 12-day uptime,
  ULP wake cause, 4200mV max battery.

## Architecture

```
include/
  Display.h            -- TempReading, HourlyEntry, DisplayStats structs
  DisplayRenderer.h    -- Layout/Rect structs, render function declarations
  MockData.h           -- Shared mock data generation (device + simulator)

src/
  DisplayRenderer.cpp  -- All rendering logic (shared by device + simulator)
  Display.cpp          -- GxEPD2 display driver wrapper, calls render_dashboard()
  Thermometer.cpp      -- RTC history management, data collection

tools/sim/
  sim_main.cpp         -- Host simulator, renders into a GFXcanvas16
  Makefile             -- Builds render_display binary
  stubs/               -- Host-side shims (Arduino.h/Print.h, the Adafruit bus
                          headers, and a generated/ that pins the rig)
```

`render_dashboard()` in `DisplayRenderer.cpp` is the single entry point. It takes an
`Adafruit_GFX&` reference, computes the layout via `compute_layout()`, then calls each
zone renderer in sequence: `render_temperature`, `render_status_indicators`,
`render_sparkline`, `render_monthly_chart`, `render_info_bar`, `render_footer`. The device
passes the GxEPD2 display object; the simulator passes a GFXcanvas16 — 16-bit so the
tri-color red path is visible. Same rendering code, pixel-perfect output.

Individual zone renderers are also declared in `DisplayRenderer.h` for direct testing.

## RTC Memory Budget

`sizeof(time_t)` is 8 bytes on both ESP32 (Xtensa) and ESP32-C6 (RISC-V), which is
why the sparkline stores its own timestamp rather than a `time_t`.

**TempReading** = `uint32_t` (unix time, good until 2106) + `int16_t`, packed:
- Both platforms: 4 + 2 = 6 bytes per entry — 320 entries in the same 1920
  bytes that 192 entries needed with a `time_t` timestamp.

The sparkline buffer is a linear array (oldest first), not a ring. When full,
`TempHistory.h` drops the oldest point if it's outside the 24h window (the
common case in stable periods); otherwise it drops the interior point with the
smallest Visvalingam triangle area, so noisy periods lose redundant wiggle
detail instead of truncating the chart's 24h span.

**IMPORTANT:** RTC slow memory (8KB at 0x50000000) is shared between `RTC_DATA_ATTR`
variables and the ULP program/data. `ULP_DATA_BASE` must be set past the end of all
`.rtc.data`/`.rtc.force_slow` sections — the post-build script `post_build_check_rtc.py`
verifies this automatically.

**HourlyEntry** = 3 x `int16_t` = 6 bytes (both platforms).

**BMP390LCalib** = 3 x `float` = 12 bytes.

The two buffers dominate and are fixed by their own geometry: `temp_history[320]`
at 6 bytes each is 1920 bytes, `hourly_history[720]` at 6 bytes each is 4320. The
rest is scalars, and there are enough of them now — drift telemetry, crash
forensics, USB-window state — that enumerating them here only produces a total that
disagrees with the binary.

**For the actual figure, read the RTC column of `docs/footprint.md`**: it is measured
from `firmware.elf` per stage and per board, so it cannot silently drift. Adding an
`RTC_DATA_ATTR` variable is not free — it shifts `historical_data` and eats
`ULP_DATA_BASE` headroom, which has run tight on ESP32-E. `post_build_check_rtc.py`
prints the remaining margin on every build; `.claude/rules/rtc-state.md` has the rules
for changing any of it.
