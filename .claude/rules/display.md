---
paths:
  - "src/DisplayRenderer.cpp"
  - "src/Display.cpp"
  - "include/Display.h"
  - "include/DisplayRenderer.h"
  - "include/displays.h"
  - "include/MockData.h"
  - "tools/sim/**"
---

# Display and renderer rules

## The gate

**After any display/rendering change, run the simulator and look at the PNGs
before considering the work done:**

```bash
make -C tools/sim screenshots     # all sizes + all badge states -> tools/mock_*.png
```

It compiles `DisplayRenderer.cpp` natively with `g++` and shares all `include/`
headers with the firmware, so it is the fastest feedback loop by a wide margin.
The `mock_*_<state>.png` variants exist so badge and overflow behaviour is
visible without a device — add a variant when you add a badge state.

A refactoring must change no image. `digest` hashes every one at a fixed time, plus
300 random frames per panel:

```bash
make -s -C tools/sim digest > before.txt     # then the change, then
make -s -C tools/sim digest | diff before.txt -
```

The simulator always has the radio flag on: a build without it is covered only by
compiling a non-heating env and comparing its size.

## Chart styling

- Primary curve (avg): thick solid.
- Envelope (min/max): arc-length dotted via `draw_spline_dotted()`, ~2px spacing.
- Curves are walked in integers (`walk_spline()`): the C6 has no FPU, and a
  per-pixel float on the 30-day chart dominates the cost of a redraw.
- Large displays render the hourly avg curve plus the min/max envelope; small
  displays derive daily min/max/avg from the hourly data at render time.
- Heating (`docs/heater-display-design.md`): the temperature curve stays the heaviest
  mark, the target is 1px dashed, the strip and the bars carry no figure. No heating,
  no change: a frame without it must not differ by a pixel.
- Heating data comes from `heat_of(stats)`, null without the radio: no `#ifdef` around
  the drawing. What the sign says is judged in `src/heat/HeatPanel.h`, not here.

## Status line and badges

This is width arithmetic against a hard limit, and it is where renderer bugs
concentrate. The invariants:

- **Measure with `gfx.setTextWrap(false)`.** With wrap enabled `text_width()`
  saturates at the canvas width, so every overflow test reads true.
- **A badge that can be split must have the `+` overflow marker's width reserved
  up front** — including when it is the last badge in the queue.
- **Lab-build badges outrank everything and can never be dropped.** `! DEBUG` /
  `! DUMMY` / `! MOCK` say the frame is not a production build; if the overflow
  marker can displace them, the ranking is wrong.
- **No badge may reach the heater sign.** `make -C tools/sim check`, part of
  `screenshots`, tries random mixes. The sign moves with the digits on the large panel.
- Clamp accumulated `snprintf` return values before using them as `n - pos` —
  the subtraction is unsigned and underflows to ~`SIZE_MAX`.

## Mock data masks the real thing

`MOCK_DISPLAY_DATA` fills the RTC history in RAM, which takes precedence over
anything restored from flash. When validating a flash restore or an injected
archive on device, build **without** it — otherwise the panel shows plausible
data that never came from the archive.
