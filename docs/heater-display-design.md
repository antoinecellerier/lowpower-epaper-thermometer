# Heater control on the panel

Status: implemented 2026-12-20, not yet checked on a board. Nothing here has been
seen on a real panel. The sections marked "later" are not built. Where the data
comes from: [heater-control.md](heater-control.md#on-the-panel).

The target is the 920x680 panel. The smaller ones are used for prototypes and
tests, and get a compact version. Layout without heating is in
[display-design.md](display-design.md).

![Waiting, 920x680](mockups/heater-920x680-waiting.png)

## What each part says

| Part | Its one job |
|---|---|
| Temperature curve | the room. Nothing else on the chart is heavier |
| Dashed line | the temperature the controller is acting on |
| Strip under the 24 h chart | what the heater did |
| Bars under the 30-day chart | heat per day, as a trend |
| Sign beside the temperature | what the heater is doing now, or why it is not |

## 920x680

Sizes are those of the mock-ups, in pixels.

| Part | Drawn as |
|---|---|
| Temperature curve | 3 thick, 2 in a build without heating. The same all year |
| Target | 1 thick, dashes of 9 with gaps of 5, dotted risers at each change |
| Its value | white on black, 4 of padding, always at the right end, which is now. Above or below the line, as near to it as the curve allows. Inside the chart, which keeps its full width |
| Target off the scale | the scale stretches by up to 1.5 C. Past that the line runs along the top or bottom edge, with a small arrow at its right end and the value beside it |
| Gap between curve and target | not shaded, the strip already shows the heating |
| Strip | 7 high, black while the heater is on, no figure. At the foot of the chart, in rows the curve never enters: the scale leaves 14 free there |
| Heat per day | bars 7 wide and up to 14 high, no figure. A full bar is the longest day shown, or 4 hours if that is more. At the foot of the chart, as the strip is, in 20 free rows; the mock-ups show them under the dates |
| Lines above and below the charts | no axis label or target value within 4 of the line above: the label slides down from its gridline. The row of hour or date labels is 20 high, 22 without heating |
| Sign | 100 wide, from y = 28 to 122, midway between the temperature and the right edge. The temperature stays centred on the panel, so the sign moves with the width of its digits: by up to 13 between 10 and 25 C |

When the room is far too cold, the target runs along the edge:

![Room far too cold, 920x680](mockups/heater-920x680-far-too-cold.png)

## The sign

The radiator is a gauge, filled to the on-time of the running cycle. There is no
figure. One symbol at a time goes above it.

![Heating, waiting, not heated as asked, open window](mockups/heater-signs.png)

| State | Radiator | Symbol |
|---|---|---|
| Heating | black level, red on a three-colour panel | waves |
| Waiting: off now, on again in the next cycle | grey level | zZ |
| Not heated as asked | black level, or empty if no heat is wanted | exclamation mark |
| Open window (later) | replaced by a window | none |
| Off, no heat wanted | no sign at all | none |

The exclamation mark comes first, then the window, then waves or zZ. No sign
when off means that a sign always stands for heating at work, or that should be.

## When the exclamation mark shows

The room is not being heated as asked. The badge gives the cause.

| Condition | Badge | Mark |
|---|---|---|
| Radio not answering | `! NORF` | yes |
| Airtime limit reached | `! RFLIM` | yes |
| Full demand, room not following | `! NOHEAT` | yes |
| No valid temperature | `! SENSOR` | yes, heating has stopped |
| Clock never set, with comfort hours | `! NO WIFI`, `! NO NTP` | yes, the target stays at eco |
| Heating log, archive, clock sync or drift, past crash, low battery | as today | no |
| Open window, mild season, reading at `HEAT_MAX_C` | none | no, held back on purpose |

With `! NOHEAT` the dashed line follows the controller: it drops to eco for the
wait, and returns when the target is tried again.

![Room not following, 920x680](mockups/heater-920x680-not-following.png)

## Badges and the sign

Badges never cover the sign. On this panel the first line of badges passes above
it. While a sign shows, the next two lines stop 19 short of it. Many badges
still cover part of the digits, as they do today.

![Many badges, 920x680](mockups/heater-920x680-many-badges.png)

Checked by `make -C tools/sim check`: 1,000 random mixes of badges at each of three
temperatures per panel size, with the exclamation mark showing. No pixel of the
sign may change. The same command checks the value of the target: over a day in a
model room, at four targets and three levels of noise, it may not touch the curve.

## Redraws

Heating never triggers a redraw, as today: neither a switch of the heater nor a
change of target does, to spare the battery. The sign and the strip therefore
show the moment of the last redraw.

Simulated, not measured: the real `PiController` in a model room, 28 days at 5 C
outside on average, comfort 17.5 C from 11:00 to 22:00, else 14 C. The model was
a throwaway and is not in this repository.

| Figure | Simulated |
|---|---|
| A new target appears after | 15 min median, 32 min at worst (56 changes) |
| Sign says heating, heater is on | 65 % of the time |
| Sign says waiting, heater is off | 63 % of the time |
| Heating off, so no sign | 36 % of the time |

## Mild season (later)

When the season needs no heating, everything about it goes: sign, target, strip
and bars. One mark stays in the info bar,
24 after the battery voltage: a full thermometer with a small sun, and a
crossed-out radiator.

![Mild season, 920x680](mockups/heater-920x680-mild-season.png)

The full screen returns when the room first needs heat, or when a fault would
keep heat from coming back.

## Small panels

![200x200, 296x128 and 212x104](mockups/heater-small-panels.png)

| Part | Difference from 920x680 |
|---|---|
| Sign | 39 x 15, the symbol beside the radiator |
| Its place, 200x200 | in the info bar, after the battery voltage |
| Its place, 296x128 and 212x104 | right half of a block under the temperature. Battery and time are stacked on the left, so nothing looks missing when the sign goes |
| Temperature curve | 1 thick, as today |
| Target | dashes of 4 with gaps of 2, its value in TomThumb with 1 of padding |
| Strip | 4 high, in 6 free rows. A pixel is nine minutes or more, too coarse for single cycles: the ticks stand closer the more it heats |
| Heat per day | left out, no room |
| Mild season | the same mark without the sun |

Badges cannot reach the sign on these.

## Room for later features

| Feature | On the panel |
|---|---|
| Open window | window in place of the radiator, the strip hollow while heat is held back |
| More targets a day, or sloping ones | the dashed line takes either. The next change goes in the info bar after the battery, where the mild season mark would be |
| Manual override | not designed |

## Considered and dropped

| Idea | Why not |
|---|---|
| On-time as a figure beside the radiator | the gauge says it |
| Hours of heat beside the daily bars | reads as a time of day, like the chart labels |
| Paused shown as dotted waves | reads as faint heat |
| Paused shown as a clock or an hourglass | zZ is plainer |
| Crossed-out radiator when off | the clearest, but there for hours every night. First alternative if no sign proves confusing |
| The target's value in a right margin | built first, and narrowed both charts by 54 on the 920x680. The wider chart is better, seen side by side in the room |
| The target's value under the sign, or in the info bar | no room on the small panels, and a lone number under no sign says nothing |
| The target's value anywhere along the line | far from the right end it does not read as the current target |
| The strip and the daily bars in rows of their own, under the charts | built first. The scale already leaves empty rows at the foot of a chart, so the curves lost height for nothing: 140 and 116 high against 173 and 143, in a model room held at 17.5 C |
| Sun alone for the mild season | beside a battery it reads as solar charging |
| Next 6 hours on the 24 h chart | costs 6 hours of history |

## Mock-ups

Drawn by a prototype around `DisplayRenderer.cpp`, with the panel fonts and one
bit per pixel. The sign is at a fixed place in them, centred on x = 785. What
the firmware draws comes from `make -C tools/sim screenshots`. Curves and heat
come from the model room. They still show the target's value in a right margin. Badges other than `! NOHEAT` are drawn over a normal
evening. On the small panels the curve is drawn with straight segments, not the
firmware's spline.

All variants and earlier rounds are on a private page:
<https://claude.ai/artifact/Ps8v1WPTBAmVKPD5DfGypy>.

## Open

- Legibility on the real panel, from where one normally stands: the 1-pixel
  target, the grey level, the small sun and the crossed-out radiator. Fallbacks:
  a 2-pixel target with shorter dashes, the thermometer without the sun.
- The charts against the log on a board: the panel of a real build, with the
  made-up address, beside `heatlog.py days` and `heatlog.py csv` on its backup.
- The time of both reads of the log, on a board: that of a normal redraw and the
  one that reads a month, after a boot and after midnight. The firmware logs it. A
  normal one over 30 ms is to be cut down. Estimated, not measured: 10 ms and
  150 ms.
