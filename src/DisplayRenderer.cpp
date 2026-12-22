#include "device-config.h"
// With DISABLE_DISPLAY the whole renderer (and its Adafruit_GFX dependency)
// drops out of the build — required for pure-IDF targets without the display
// component stack.
#ifndef DISABLE_DISPLAY

#include <optional> // ahead of the simulator's min and max macros

#include "DisplayRenderer.h"
#include "BatteryLevels.h"
#include "HistoryStore.h"   // HistoryStoreFault, for the "! NOARCH" badge
#include "app_common.h"
#include "Sensor.hpp"   // TEMP_NO_PREVIOUS, the "no reading" sentinel
#include "displays.h"  // DISPLAY_HAS_RED (panel tri-color capability)

#include "git_hash.h"

#include <math.h>
#include <stdarg.h>
#include "Adafruit_GFX.h"
// Temperature font: generated at build time based on display resolution.
// The TEMP_FONT macro is defined in generated/font_config.h.
#include "generated/font_config.h"
// Fallback fonts from Adafruit GFX library (used for secondary elements
// and on displays where the optimal size matches a library font)
#include <Fonts/FreeSansBold24pt7b.h>
#include <Fonts/FreeSansBold18pt7b.h>
#include <Fonts/FreeSansBold12pt7b.h>
#include <Fonts/FreeSans9pt7b.h>
#include <Fonts/FreeSans12pt7b.h>
#include <Fonts/Org_01.h>
#include <Fonts/TomThumb.h>

// min/max/constrain come from Arduino.h — the arduino_shim version on device,
// the tools/sim stub on host (both define ARDUINO).

#ifndef EPD_BLACK
#define EPD_BLACK 0x0000
#endif
#ifndef EPD_WHITE
#define EPD_WHITE 0xFFFF
#endif
// RGB565 red — the exact value GxEPD2_3C routes to its red plane (== GxEPD_RED).
// Gated by DISPLAY_HAS_RED (see displays.h): on bi-color panels it collapses to
// EPD_BLACK, so every red draw below is a no-op there without a runtime flag.
// This is the single definition of the color; Display.cpp uses GxEPD_* directly
// for its driver calls, so the duplicate that previously drifted (and silently
// disabled red) is gone.
#if DISPLAY_HAS_RED
#define EPD_RED 0xF800
#else
#define EPD_RED EPD_BLACK
#endif

// Temperature at/above this renders red on tri-color panels (no-op on B&W).
#define TEMP_HOT_THRESHOLD_C 30.0f

// --- Drawing helpers ---

static void draw_hline(Adafruit_GFX &gfx, int16_t x, int16_t y, int16_t w,
                        uint16_t color)
{
  gfx.drawLine(x, y, x + w - 1, y, color);
}

static void draw_dotted_hline(Adafruit_GFX &gfx, int16_t x, int16_t y,
                               int16_t w, int16_t spacing, uint16_t color)
{
  for (int16_t px = x; px < x + w; px += spacing)
    gfx.drawPixel(px, y, color);
}

static void draw_battery_icon(Adafruit_GFX &gfx, int16_t x, int16_t y,
                               int16_t w, int16_t h,
                               uint32_t mv, bool low, uint16_t color)
{
  int16_t nub_w = max((int16_t)2, (int16_t)(w / 8));
  int16_t nub_h = h / 3;
  gfx.drawRect(x, y, w, h, color);
  gfx.fillRect(x + w, y + (h - nub_h) / 2, nub_w, nub_h, color);
  if (low)
  {
    // An exclamation mark in the empty outline, or after it where the outline is
    // too small to hold one.
    const bool inside = h >= 9;
    const int16_t mw = h >= 14 ? 4 : 2, dot = h >= 14 ? 2 : 1;
    const int16_t mh = inside ? h - 4 : h, gap = h >= 14 ? 2 : 1;
    const int16_t mx = inside ? x + (w - mw) / 2 : x + w + nub_w + 2;
    const int16_t my = inside ? y + 2 : y;
    gfx.fillRect(mx, my, mw, mh - gap - dot, color);
    gfx.fillRect(mx, my + mh - dot, mw, dot, color);
    return;
  }
  // Empty is where the board shuts down. Signed: mv can be under it.
  const int32_t empty_mv = no_battery_mv;
  float fill = constrain((float)((int32_t)mv - empty_mv) / (4200 - empty_mv), 0.0f, 1.0f);
  int16_t fill_w = (int16_t)((w - 4) * fill);
  if (fill_w > 0)
    gfx.fillRect(x + 2, y + 2, fill_w, h - 4, color);
}

// Evaluate a Catmull-Rom spline at parameter t ∈ [0,1] between p1 and p2,
// using p0 and p3 as outer control points.
static inline float catmull_rom(float p0, float p1, float p2, float p3, float t)
{
  float t2 = t * t, t3 = t2 * t;
  return 0.5f * (2*p1 + (-p0+p2)*t + (2*p0-5*p1+4*p2-p3)*t2 + (-p0+3*p1-3*p2+p3)*t3);
}

static const char *month_abbr[] = {
  "Jan","Feb","Mar","Apr","May","Jun",
  "Jul","Aug","Sep","Oct","Nov","Dec"
};

// Room around the curves, used by all chart Y-range computations: a tenth of the range
// above, `rows_below` under the lowest value, and at least 1°C in all.
static void pad_y_range(float &y_min, float &y_max, int16_t chart_h, int16_t rows_below)
{
  y_max += max(0.3f, (y_max - y_min) * 0.1f);
  y_min -= (y_max - y_min) * rows_below / (chart_h - rows_below);
  const float missing = 1.0f - (y_max - y_min);
  if (missing > 0)
  {
    y_min -= missing / 2;
    y_max += missing / 2;
  }
}

// --- Layout computation ---

Layout compute_layout(int16_t w, int16_t h)
{
  Layout L = {};
  L.dw = w;
  L.dh = h;
  // Threshold 1.5: 296x128 (2.31) and 212x104 (2.04) are landscape,
  // 920x680 (1.35) and 200x200 (1.0) use stacked portrait.
  L.landscape = (w > h * 15 / 10);
  // Temperature font: computed at build time by scripts/generate_font.py
  // based on display resolution. get_temp_font() is defined in
  // generated/font_config.h and returns the optimal font for any display size.
  L.big_font = get_temp_font(w, h);

  if (L.landscape)
  {
    // Side-by-side: temp on left, charts on right (296x128, 212x104)
    int16_t footer_h = 10;
    int16_t content_h = h - footer_h;
    int16_t chart_w = w * 55 / 100;  // charts get 55% (need room for Y labels)
    int16_t temp_w = w - chart_w;

    // Skip monthly bars if too short to be useful
    int16_t spark_h, month_h;
    if (content_h < 110)
    {
      spark_h = content_h;
      month_h = 0;
    }
    else
    {
      spark_h = content_h * 62 / 100;
      month_h = content_h - spark_h;
    }

    L.temp  = {0, 0, temp_w, content_h};
    L.spark = {temp_w, 0, chart_w, spark_h};
    L.month = {temp_w, spark_h, chart_w, month_h};
    L.info  = {0, 0, 0, 0};  // info embedded in temp zone bottom
    L.foot  = {0, content_h, w, footer_h};

    // No font downgrade needed — the build-time font generator already
    // computed the optimal size for this display's resolution.
  }
  else
  {
    // Stacked: temp, sparkline, monthly, info, footer (200x200, 920x680)
    bool large_display = (h >= 400);
    int16_t footer_h = large_display ? 30 : 10;
    int16_t info_h = large_display ? 30 : 22;
    int16_t remaining = h - footer_h - info_h;

    int16_t temp_h, spark_h, month_h;
    if (remaining >= 400)
    {
      // Large display: compact temp (just the number), generous charts
      temp_h = remaining * 25 / 100;
      spark_h = remaining * 42 / 100;
      month_h = remaining - temp_h - spark_h;
    }
    else
    {
      // Small display: balanced
      temp_h = remaining * 38 / 100;
      spark_h = remaining * 38 / 100;
      month_h = remaining - temp_h - spark_h;
    }

    int16_t y = 0;
    L.temp  = {0, y, w, temp_h};  y += temp_h;
    L.spark = {0, y, w, spark_h}; y += spark_h;
    L.month = {0, y, w, month_h}; y += month_h;
    L.info  = {0, y, w, info_h};  y += info_h;
    L.foot  = {0, y, w, footer_h};
  }

  return L;
}

// --- Zone renderers ---

int16_t render_temperature(Adafruit_GFX &gfx, const Layout &L,
                            float temp, const DisplayStats &stats)
{
  Rect z = L.temp;

  char temp_str[16];
  // No reading is not a temperature. Printing a plausible-looking number for a
  // rejected read is the failure this exists to prevent, so show a gap instead.
  if (temp == TEMP_NO_PREVIOUS)
    snprintf(temp_str, sizeof(temp_str), "--.-");
  else
    snprintf(temp_str, sizeof(temp_str), "%.1f", temp);

  gfx.setFont(L.big_font);
  gfx.setTextSize(1);
  // Hot temperatures render red on tri-color panels; EPD_RED == EPD_BLACK on
  // bi-color panels, so this is automatically a no-op there.
  gfx.setTextColor(temp >= TEMP_HOT_THRESHOLD_C ? EPD_RED : EPD_BLACK);
  gfx.setTextWrap(false);

  int16_t tbx, tby;
  uint16_t tbw, tbh;
  gfx.getTextBounds(temp_str, 0, 0, &tbx, &tby, &tbw, &tbh);

  int16_t cx, cy; uint16_t cw, ch;
  gfx.getTextBounds("C", 0, 0, &cx, &cy, &cw, &ch);

  // Thin gap between number and "C" (~40% of "C" glyph width)
  int16_t gap = (int16_t)cw * 4 / 10;
  int16_t total_w = (int16_t)tbw + gap + (int16_t)cw;

  // Combined vertical extent of number + "C" (C may be taller than digits)
  int16_t top = min(tby, cy);              // highest point above baseline
  int16_t bot = max(tby + (int16_t)tbh, cy + (int16_t)ch); // lowest point below baseline
  int16_t full_h = bot - top;

  int16_t text_x = z.x + (z.w - total_w) / 2 - tbx;
  int16_t baseline_y = z.y + (z.h - full_h) / 2 - top;

  gfx.setCursor(text_x, baseline_y);
  gfx.print(temp_str);
  const int16_t unit_x = text_x - tbx + (int16_t)tbw + gap;
  gfx.setCursor(unit_x - cx, baseline_y);
  gfx.print("C");
  gfx.setTextWrap(true);
  return unit_x + (int16_t)cw;
}

// --- Shared Y-axis gridlines + labels ---

// Between a chart and the lines above and below it, on the large panel.
static const int16_t LARGE_PAD_TOP = 8, LARGE_PAD_BOT = 20, LARGE_LABEL_TOP = 5;

// Left of both charts, so that they line up. Holds a label like "-18" on the small
// panels; on the large one such a label comes nearer to the chart than the others.
static int16_t y_label_width(bool large) { return large ? 40 : 14; }

// No label goes above `label_top`: it slides down from its gridline instead. No
// gridline runs in the last `bottom_rows`.

static void draw_y_grid(Adafruit_GFX &gfx, int16_t zone_x, int16_t label_w,
                          int16_t chart_x, int16_t chart_y,
                          int16_t chart_w, int16_t chart_h,
                          bool large, float y_min, float y_range,
                          int16_t label_top = INT16_MIN, int16_t bottom_rows = 0)
{
  const GFXfont *label_font = large ? &FreeSans12pt7b : &TomThumb;
  gfx.setFont(label_font);
  gfx.setTextSize(1);
  gfx.setTextColor(EPD_BLACK);

  int grid_spacing = large ? 8 : 5;
  int deg_min = (int)roundf(y_min);
  int deg_max = (int)roundf(y_min + y_range);
  int deg_range = deg_max - deg_min;

  // Gridline step: draw dotted lines at every grid_step degrees
  int grid_step;
  if (chart_h >= 100) grid_step = (deg_range > 8) ? 2 : 1;
  else if (chart_h >= 40) grid_step = (deg_range > 4) ? 2 : 1;
  else grid_step = max(2, deg_range / 2);

  // Label step: adaptive density based on chart height and font size.
  // Must be a multiple of grid_step so labels land on visited gridlines.
  // Pick the smallest multiple that keeps labels readable (at least
  // min_label_spacing pixels apart), preferring "nice" degree intervals.
  int16_t min_label_spacing = large ? 30 : 10;
  int16_t label_bottom_margin = large ? 8 : 4;
  int usable_h = max(1, (int)chart_h - label_bottom_margin);
  int max_labels = max(2, usable_h / min_label_spacing);  // always ≥2 for scale
  // Find smallest multiple of grid_step that fits within max_labels
  int label_step = grid_step;
  while (deg_range / label_step > max_labels)
    label_step += grid_step;
  // Align grid and label starts to multiples of their respective steps,
  // so label degrees always land on visited gridlines.
  int grid_start = (int)ceilf((float)deg_min / grid_step) * grid_step;
  int label_start = (int)ceilf((float)deg_min / label_step) * label_step;

  for (int deg = grid_start; deg <= deg_max; deg += grid_step)
  {
    int16_t gy = chart_y + chart_h - 1 - (int16_t)(((float)deg - y_min) / y_range * (chart_h - 1));
    if (gy <= chart_y || gy >= chart_y + chart_h - 1 - bottom_rows) continue;
    draw_dotted_hline(gfx, chart_x, gy, chart_w, grid_spacing, EPD_BLACK);

    // Label only at multiples of label_step, away from X-axis labels
    bool is_label_deg = (deg >= label_start && (deg - label_start) % label_step == 0);
    bool in_bottom_margin = (gy > chart_y + chart_h - label_bottom_margin);
    if (is_label_deg && !in_bottom_margin)
    {
      char label[8];
      int16_t lx, ly; uint16_t lw, lh;
      snprintf(label, sizeof(label), "%d", deg);
      gfx.getTextBounds(label, 0, 0, &lx, &ly, &lw, &lh);
      int16_t label_gap = large ? 12 : 3;
      const int16_t left = max(zone_x + 1, zone_x + label_w - lw - label_gap);
      gfx.setCursor(left - lx, max(gy + lh / 2, label_top + lh));
      gfx.print(label);
    }
  }
}

// --- Heater control on the two charts (docs/heater-display-design.md) ---

// What to draw of the heating, or null. Always null in a build without the radio,
// where the compiler then drops everything behind it.
static inline const HeatDisplay *heat_of(const DisplayStats &stats)
{
#ifdef USE_RADIO_SX1231
  return stats.heat.enabled ? &stats.heat : nullptr;
#else
  (void)stats;
  return nullptr;
#endif
}

static int16_t heat_arrow_rows(bool large) { return large ? 7 : 3; }

// The marks of the heating sit inside the charts, in rows the curve never enters: the
// scale leaves them room below, in place of the usual padding.
static int16_t heat_strip_h(bool large) { return large ? 7 : 4; }
static const int16_t HEAT_BAR_H = 14, HEAT_BARS_ROWS = HEAT_BAR_H + 2; // the 30-day bars

// How far from the temperatures a target may be and still stretch the scale.
#define HEAT_STRETCH_C 1.5f

struct HeatPlot {
  Rect chart;        // the temperature curve's area
  int16_t top, bot;  // where a target off the scale runs
  int16_t axis_y;    // the strip ends just above it
  int16_t rows_below; // that the scale leaves free under the lowest value
  float t_min, t_range;
  bool large;

  int16_t y(float t) const
  {
    if (t > t_min + t_range) return top;
    if (t < t_min) return bot;
    return chart.y + chart.h - 1 - (int16_t)((t - t_min) / t_range * (chart.h - 1));
  }
  bool off_scale(float t) const { return t > t_min + t_range || t < t_min; }
  int minute(int16_t col) const { return (col * 2 + 1) * HEAT_CHART_MINUTES / (chart.w * 2); }
};

// Widens the range to take in the targets near it. Says on which sides others
// are left out.
static void heat_stretch(const HeatDisplay &heat, float &t_min, float &t_max,
                          bool &above, bool &below)
{
  const float data_min = t_min, data_max = t_max;
  for (int i = 0; i <= HEAT_CHART_MINUTES; i++)
  {
    if (i < HEAT_CHART_MINUTES && heat.chart->target_x10[i] == HEAT_NO_TARGET)
      continue;
    const float t = i < HEAT_CHART_MINUTES ? heat.chart->target_x10[i] / 10.0f : heat.target_c;
    if (t > data_max + HEAT_STRETCH_C)
      above = true;
    else if (t < data_min - HEAT_STRETCH_C)
      below = true;
    else
    {
      t_min = min(t_min, t);
      t_max = max(t_max, t);
    }
  }
}

// Dashed, with a dotted riser at each change, and an arrow at the right end when the
// target is off the scale.
static void draw_heat_target(Adafruit_GFX &gfx, const HeatPlot &p, const HeatDisplay &heat)
{
  const int16_t dash = p.large ? 9 : 4, period = p.large ? 14 : 6, riser = p.large ? 4 : 3;
  int16_t prev = -1;
  for (int16_t i = 0; i < p.chart.w; i++)
  {
    const int16_t target = heat.chart->target_x10[p.minute(i)];
    if (target == HEAT_NO_TARGET)
    {
      prev = -1;
      continue;
    }
    const int16_t x = p.chart.x + i, y = p.y(target / 10.0f);
    if (prev >= 0)
      for (int16_t v = min(prev, y); v < max(prev, y) - 1; v += riser)
        gfx.drawPixel(x, v, EPD_BLACK);
    prev = y;
    if (i % period < dash)
      gfx.drawPixel(x, y, EPD_BLACK);
  }

  const int16_t rows = heat_arrow_rows(p.large), ax = p.chart.x + p.chart.w - rows, y = p.y(heat.target_c);
  if (p.off_scale(heat.target_c))
    for (int16_t i = 0; i < rows; i++)
    {
      const bool up = heat.target_c > p.t_min;
      const int16_t half = up ? i : rows - 1 - i;
      gfx.drawFastHLine(ax - half, up ? y + 3 + i : y - 2 - rows + i, 2 * half + 1, EPD_BLACK);
    }
}

// The target's value, white on black so that it is not taken for the reading. Always
// at the right end, which is now. It goes above or below the dashed line, as near to it
// as the curve allows.
struct HeatTag {
  char text[12];
  Rect box;
  int16_t pad, text_x, text_y;             // from the box to the text's cursor
  int16_t curve_top = INT16_MAX, curve_bot = INT16_MIN; // of the curve, over the box's width

  HeatTag(Adafruit_GFX &gfx, const HeatPlot &p, float target_c)
  {
    const int tenths = (int)lroundf(target_c * 10);
    snprintf(text, sizeof(text), tenths % 10 ? "%.1f" : "%.0f", target_c);
    set_font(gfx, p.large);
    int16_t bx, by; uint16_t bw, bh;
    gfx.getTextBounds(text, 0, 0, &bx, &by, &bw, &bh);
    gfx.setTextWrap(true);
    pad = p.large ? 4 : 1;
    text_x = pad - bx;
    text_y = pad - by;
    box.w = bw + 2 * pad;
    box.h = bh + 2 * pad;
    box.x = p.chart.x + p.chart.w - box.w;
    if (p.off_scale(target_c)) // beside the arrow
      box.x -= 2 * heat_arrow_rows(p.large) + 1;
  }

  static void set_font(Adafruit_GFX &gfx, bool large)
  {
    gfx.setFont(large ? &FreeSans12pt7b : &TomThumb);
    gfx.setTextSize(1);
    gfx.setTextWrap(false);
  }

  // A piece of the curve, its ends in any order.
  void avoid(int16_t xa, int16_t ya, int16_t xb, int16_t yb, int16_t radius)
  {
    // One column more on each side, so that they do not touch.
    if (max(xa, xb) + radius < box.x - 1 || min(xa, xb) - radius > box.x + box.w)
      return;
    curve_top = min(curve_top, (int16_t)(min(ya, yb) - radius));
    curve_bot = max(curve_bot, (int16_t)(max(ya, yb) + radius));
  }

  // Between the rows `top` and `bottom`.
  void draw(Adafruit_GFX &gfx, bool large, int16_t line_y, int16_t top, int16_t bottom)
  {
    const int16_t gap = large ? 4 : 2, clear = large ? 3 : 2;
    int16_t above = line_y - gap - box.h, below = line_y + gap + 1;
    if (above <= curve_bot + clear - 1 && above + box.h > curve_top - clear + 1)
      above = curve_top - clear + 1 - box.h;
    if (below <= curve_bot + clear - 1 && below + box.h > curve_top - clear + 1)
      below = curve_bot + clear;
    if (above < top && top + box.h <= min((int)line_y, curve_top - clear + 1))
      above = top; // no room for the gap, but on its line
    const bool above_fits = above >= top, below_fits = below + box.h - 1 <= bottom;
    const bool nearer = line_y - (above + box.h) <= below - line_y;
    box.y = above_fits && (nearer || !below_fits) ? above
            : below_fits ? below : max(top, (int16_t)(bottom + 1 - box.h));

    gfx.fillRect(box.x, box.y, box.w, box.h, EPD_BLACK);
    set_font(gfx, large);
    gfx.setTextColor(EPD_WHITE);
    gfx.setCursor(box.x + text_x, box.y + text_y);
    gfx.print(text);
    gfx.setTextColor(EPD_BLACK);
    gfx.setTextWrap(true);
  }
};

// When the heater was on. On a small panel a column is several minutes, too
// coarse for single cycles: ticks then stand closer the more it heated.
static void draw_heat_strip(Adafruit_GFX &gfx, const HeatPlot &p, const HeatChart &heat)
{
  const int16_t h = heat_strip_h(p.large);
  const int around = 22; // minutes each way: evens out a cycle
  float owed = 0.5f;
  for (int16_t i = 0; i < p.chart.w; i++)
  {
    const int m = p.minute(i);
    bool tick = heat.on[m];
    if (!p.large)
    {
      int on = 0, n = 0;
      for (int k = max(0, m - around); k <= min(HEAT_CHART_MINUTES - 1, m + around); k++, n++)
        on += heat.on[k];
      owed = on ? owed + (float)on / n : 0.5f;
      tick = owed >= 1;
      owed -= tick;
    }
    if (tick)
      gfx.drawFastVLine(p.chart.x + i, p.axis_y - h, h, EPD_BLACK);
  }
}

// Hours of heat per calendar day, at the foot of the 30-day chart, as the strip is at
// that of the 24 h chart.
static void draw_heat_days(Adafruit_GFX &gfx, const HeatChart &heat, int16_t chart_x, int16_t chart_w,
                            int16_t bottom, time_t oldest, float seconds, time_t now)
{
  const int full_h = HEAT_BAR_H, bar_w = 7;
  int top = 40; // 4 hours: a full bar, unless a day had more
  for (int i = 0; i < HEAT_CHART_DAYS; i++)
    if (heat.day[i] != HEAT_NO_DAY)
      top = max(top, (int)heat.day[i]);

  struct tm today;
  localtime_r(&now, &today);
  for (int i = 0; i < HEAT_CHART_DAYS; i++)
  {
    if (heat.day[i] == HEAT_NO_DAY)
      continue;
    struct tm from = {}, to = {};
    from.tm_year = to.tm_year = today.tm_year;
    from.tm_mon = to.tm_mon = today.tm_mon;
    from.tm_mday = today.tm_mday - (HEAT_CHART_DAYS - 1 - i);
    to.tm_mday = from.tm_mday + 1;
    from.tm_isdst = to.tm_isdst = -1;
    const float a = max(0.0f, (float)(mktime(&from) - oldest));
    const float b = min(seconds, (float)(mktime(&to) - oldest));
    const int16_t h = (heat.day[i] * full_h + top / 2) / top;
    if (b > a && h > 0)
      gfx.fillRect(chart_x + (int16_t)((a + b) / 2 / seconds * chart_w) - bar_w / 2,
                   bottom - h, bar_w, h, EPD_BLACK);
  }
}

// Takes what the heating needs from the 24 h chart: rows for the strip and, for a target far off the scale, an edge to run along. Widens the scale to
// the targets near it.
static HeatPlot heat_make_room(const HeatDisplay &heat, bool large, Rect &chart,
                               float &t_min, float &t_max)
{
  HeatPlot p = {};
  p.large = large;
  p.axis_y = chart.y + chart.h;

  const int16_t inset = large ? 3 : 0, rail = large ? 14 : 5;
  p.top = chart.y + inset;
  const int16_t strip = heat_strip_h(large);
  p.bot = p.axis_y - strip - (large ? 6 : 2);
  p.rows_below = strip + (large ? 7 : 2);
  bool above = false, below = false;
  heat_stretch(heat, t_min, t_max, above, below);
  if (above)
  {
    chart.y += rail;
    chart.h -= rail;
  }
  if (below)
  {
    chart.h = p.bot + 1 + inset - rail - chart.y;
    p.rows_below = large ? 4 : 1; // the strip is further down
  }
  return p;
}

// Under the curve, once the chart and its scale are settled.
static void draw_heat_day(Adafruit_GFX &gfx, const HeatDisplay &heat, HeatPlot &p, const Rect &chart,
                          float t_min, float t_range)
{
  p.chart = chart;
  p.t_min = t_min;
  p.t_range = t_range;
  draw_heat_target(gfx, p, heat);
  draw_heat_strip(gfx, p, *heat.chart);
}

void render_sparkline(Adafruit_GFX &gfx, const Rect &zone,
                       const DisplayStats &stats, time_t now)
{
  if (stats.history_count == 0) return;

  const bool at_top = zone.y == 0; // of the panel: nothing to divide it from
  if (!at_top)
    draw_hline(gfx, zone.x, zone.y, zone.w, EPD_BLACK);

  // Size-aware rendering parameters
  bool large = (zone.h >= 100);
  bool medium = (zone.h >= 40);

  int16_t label_w = y_label_width(large);
  int16_t pad_top = large ? LARGE_PAD_TOP : at_top ? 2 : 4;
  int16_t pad_bot = large ? LARGE_PAD_BOT : (medium ? 10 : 3); // room for X-axis labels
  int16_t pad_right = large ? 6 : 3;
  const HeatDisplay *heat = heat_of(stats);

  time_t window_start = now - SPARKLINE_WINDOW_S;

  // Carry-in: value of the last reading before the window opens. Delta encoding
  // records no point until temperature next changes, so when the window starts
  // mid-stable-period the first in-window point sits well right of the left
  // edge, leaving the initial flat region unplotted. Anchoring that value at
  // window_start draws the flat region back to the left edge.
  bool has_carry_in = false;
  int16_t carry_in_x10 = 0;
  time_t first_in_window = 0;
  bool have_first = false;

  // Find temperature range within the 24h window
  float t_min = 999.0f, t_max = -999.0f;
  int valid_count = 0;
  for (int i = 0; i < stats.history_count; i++)
  {
    const TempReading &r = stats.temp_history[i];
    if (r.timestamp < window_start)
    {
      carry_in_x10 = r.temp_x10;
      has_carry_in = true;
    }
    else
    {
      if (!have_first) { first_in_window = r.timestamp; have_first = true; }
      float t = r.temp_x10 / 10.0f;
      if (t < t_min) t_min = t;
      if (t > t_max) t_max = t;
      valid_count++;
    }
  }
  if (valid_count == 0) return;

  bool prepend_anchor = has_carry_in && have_first && first_in_window > window_start;
  if (prepend_anchor)
  {
    float t = carry_in_x10 / 10.0f;
    if (t < t_min) t_min = t;
    if (t > t_max) t_max = t;
  }

  Rect chart = {(int16_t)(zone.x + label_w), (int16_t)(zone.y + pad_top),
                (int16_t)(zone.w - label_w - pad_right), (int16_t)(zone.h - pad_top - pad_bot)};
  const int16_t axis_y = chart.y + chart.h;
  const bool hour_labels = chart.h > 30;
  HeatPlot heat_plot;
  if (heat)
    heat_plot = heat_make_room(*heat, large, chart, t_min, t_max);
  if (chart.w < 10 || chart.h < 10) return;
  const int16_t chart_x = chart.x, chart_y = chart.y, chart_w = chart.w, chart_h = chart.h;

  pad_y_range(t_min, t_max, chart_h, heat ? heat_plot.rows_below : large ? 8 : 3);
  float t_range = t_max - t_min;
  float time_range = (float)(now - window_start);

  // Dotted gridlines + Y-axis labels — adaptive step based on chart height
  draw_y_grid(gfx, zone.x, label_w, chart_x, chart_y, chart_w, chart_h,
              large, t_min, t_range, large ? zone.y + LARGE_LABEL_TOP : INT16_MIN,
              heat ? heat_strip_h(large) + 1 : 0);

  std::optional<HeatTag> heat_tag;
  if (heat)
  {
    draw_heat_day(gfx, *heat, heat_plot, chart, t_min, t_range);
    heat_tag.emplace(gfx, heat_plot, heat->target_c);
  }

  // Collect data points within the 24h window
  int16_t px_arr[TEMP_HISTORY_SIZE];
  int16_t py_arr[TEMP_HISTORY_SIZE];
  int num_pts = 0;

  // Synthetic anchor at the left edge for a mid-stable-period window start
  if (prepend_anchor)
  {
    float t = carry_in_x10 / 10.0f;
    int16_t py = chart_y + chart_h - 1 - (int16_t)((t - t_min) / t_range * (chart_h - 1));
    px_arr[num_pts] = chart_x;
    py_arr[num_pts] = constrain(py, chart_y, (int16_t)(chart_y + chart_h - 1));
    num_pts++;
  }

  for (int i = 0; i < stats.history_count; i++)
  {
    const TempReading &r = stats.temp_history[i];
    if (r.timestamp < window_start) continue;

    float t = r.temp_x10 / 10.0f;
    int16_t px = chart_x + (int16_t)((float)(r.timestamp - window_start) / time_range * chart_w);
    int16_t py = chart_y + chart_h - 1 - (int16_t)((t - t_min) / t_range * (chart_h - 1));
    px = constrain(px, chart_x, (int16_t)(chart_x + chart_w - 1));
    py = constrain(py, chart_y, (int16_t)(chart_y + chart_h - 1));

    px_arr[num_pts] = px;
    py_arr[num_pts] = py;
    num_pts++;
  }

  // Draw Catmull-Rom spline through the data points.
  // X advances linearly (it's time — always monotonic); only Y is
  // spline-interpolated. This avoids parametric x-overshoot that
  // caused the chart line to zigzag back and forth in time.
  int16_t steps_per_seg = large ? 16 : (medium ? 8 : 4);

  for (int i = 0; i < num_pts - 1; i++)
  {
    // Y control points for Catmull-Rom (clamp at boundaries)
    float y0 = py_arr[max(0, i - 1)];
    float y1 = py_arr[i];
    float y2 = py_arr[i + 1];
    float y3 = py_arr[min(num_pts-1, i+2)];

    int16_t prev_sx = px_arr[i], prev_sy = (int16_t)y1;

    for (int s = 1; s <= steps_per_seg; s++)
    {
      float t = (float)s / steps_per_seg;

      int16_t cur_sx = px_arr[i] + (int16_t)(t * (px_arr[i + 1] - px_arr[i]));
      float sy = catmull_rom(y0, y1, y2, y3, t);

      cur_sx = constrain(cur_sx, chart_x, (int16_t)(chart_x + chart_w - 1));
      int16_t cur_sy = constrain((int16_t)sy, chart_y, (int16_t)(chart_y + chart_h - 1));

      gfx.drawLine(prev_sx, prev_sy, cur_sx, cur_sy, EPD_BLACK);
      if (large) // thicker line on large displays
        gfx.drawLine(prev_sx, prev_sy + 1, cur_sx, cur_sy + 1, EPD_BLACK);
      if (large && heat) // and more so beside a target, the same on steep stretches
      {
        gfx.drawLine(prev_sx, prev_sy - 1, cur_sx, cur_sy - 1, EPD_BLACK);
        gfx.drawLine(prev_sx - 1, prev_sy, cur_sx - 1, cur_sy, EPD_BLACK);
        gfx.drawLine(prev_sx + 1, prev_sy, cur_sx + 1, cur_sy, EPD_BLACK);
      }
      if (heat_tag)
        heat_tag->avoid(prev_sx, prev_sy, cur_sx, cur_sy, large ? 1 : 0);

      prev_sx = cur_sx;
      prev_sy = cur_sy;
    }
  }

  // Current reading: filled dot at the rightmost point
  if (num_pts > 0)
  {
    const int16_t x = px_arr[num_pts-1], y = py_arr[num_pts-1], radius = large ? (heat ? 6 : 4) : 2;
    gfx.fillCircle(x, y, radius, EPD_BLACK);
    if (heat_tag)
      heat_tag->avoid(x, y, x, y, radius);
  }
  if (heat_tag)
    heat_tag->draw(gfx, large, heat_plot.y(heat->target_c), zone.y + (large ? LARGE_LABEL_TOP : at_top ? 1 : 2), axis_y - heat_strip_h(large) - (large ? 3 : 2));

  // X-axis labels at round wall-clock hours: 0h, 6h, 12h, 18h
  if (hour_labels)
  {
    gfx.setFont(large ? &FreeSans9pt7b : &TomThumb);
    gfx.setTextSize(1);
    gfx.setTextColor(EPD_BLACK);

    // Find the first round 6h mark at or after window_start
    struct tm ws_tm;
    localtime_r(&window_start, &ws_tm);
    ws_tm.tm_min = 0;
    ws_tm.tm_sec = 0;
    ws_tm.tm_hour = ((ws_tm.tm_hour / 6) + 1) * 6; // next multiple of 6
    time_t mark_time = mktime(&ws_tm);

    while (mark_time < now)
    {
      int16_t mark_x = chart_x + (int16_t)((float)(mark_time - window_start) / time_range * chart_w);
      if (mark_x >= chart_x + 5 && mark_x <= chart_x + chart_w - 10)
      {
        gfx.drawLine(mark_x, axis_y - (heat ? 0 : 2), mark_x, axis_y + 1, EPD_BLACK);

        struct tm mark_tm;
        localtime_r(&mark_time, &mark_tm);
        char hlabel[4];
        snprintf(hlabel, sizeof(hlabel), "%dh", mark_tm.tm_hour);
        int16_t hlx, hly; uint16_t hlw, hlh;
        gfx.getTextBounds(hlabel, 0, 0, &hlx, &hly, &hlw, &hlh);
        gfx.setCursor(mark_x - hlw / 2 - hlx, axis_y + 3 + hlh);
        gfx.print(hlabel);
      }
      mark_time += 6 * 3600;
    }
  }
}

// Visit the pixels of a Catmull-Rom spline through n points evenly spaced over
// chart_w, in order from the first. plot(x, y, len) gets the length walked since
// the previous pixel, in 1/256 px.
//
// The spline is evaluated about every SPLINE_CHORD_PX and the pixels between are
// walked in integers: floating point is done in software on the C6. Points closer
// than that need no evaluation at all, as on the 30-day chart once it fills.
#define SPLINE_CHORD_PX 4
template <typename Plot>
static void walk_spline(const int16_t *py, int n, int16_t x0, int16_t chart_w,
                        int16_t y_clamp_min, int16_t y_clamp_max, Plot plot)
{
  if (n < 2) return;
  int x = x0, y = constrain(py[0], y_clamp_min, y_clamp_max);
  plot(x, y, 0);

  for (int i = 0; i < n - 1; i++)
  {
    const int xa = x0 + i * chart_w / (n - 1);
    const int xb = x0 + (i + 1) * chart_w / (n - 1);
    const int chords = 1 + (max(xb - xa, abs(py[i + 1] - py[i])) - 1) / SPLINE_CHORD_PX;

    for (int c = 1; c <= chords; c++)
    {
      const int to_x = xa + (xb - xa) * c / chords;
      int to_y = py[i + 1];
      if (c < chords)
        to_y = (int)catmull_rom(py[max(0, i - 1)], py[i], py[i + 1], py[min(n - 1, i + 2)],
                                (float)c / chords);
      to_y = constrain(to_y, (int)y_clamp_min, (int)y_clamp_max);

      // Bresenham
      const int dx = abs(to_x - x), dy = -abs(to_y - y);
      const int step_x = x < to_x ? 1 : -1, step_y = y < to_y ? 1 : -1;
      int err = dx + dy;
      while (x != to_x || y != to_y)
      {
        const int e2 = 2 * err;
        const bool move_x = e2 >= dy, move_y = e2 <= dx;
        if (move_x) { err += dy; x += step_x; }
        if (move_y) { err += dx; y += step_y; }
        plot(x, y, move_x && move_y ? 362 : 256);
      }
    }
  }
}

// Dots at regular arc-length intervals, dot_spacing pixels apart along the curve.
static void draw_spline_dotted(Adafruit_GFX &gfx,
                                 const int16_t *py, int n,
                                 int16_t x0, int16_t chart_w,
                                 int16_t y_clamp_min, int16_t y_clamp_max,
                                 int dot_spacing, uint16_t color)
{
  const int spacing = dot_spacing * 256;
  int since = spacing; // the first pixel gets a dot
  walk_spline(py, n, x0, chart_w, y_clamp_min, y_clamp_max, [&](int x, int y, int len) {
    since += len;
    if (since < spacing) return;
    gfx.drawPixel(x, y, color);
    since -= spacing;
  });
}

static void draw_spline(Adafruit_GFX &gfx,
                         const int16_t *py, int n,
                         int16_t x0, int16_t chart_w,
                         int16_t y_clamp_min, int16_t y_clamp_max,
                         bool thick, uint16_t color)
{
  walk_spline(py, n, x0, chart_w, y_clamp_min, y_clamp_max, [&](int x, int y, int) {
    gfx.drawPixel(x, y, color);
    if (thick)
      gfx.drawPixel(x, y + 1, color);
  });
}

// Access hourly entry i from the circular buffer, including the in-progress
// current_hour_entry as the last element when has_current_hour is true.
static HourlyEntry get_hourly_entry(const DisplayStats &stats, int i)
{
  if (i < (int)stats.hourly_count)
  {
    int idx = (stats.hourly_start + i) % HOURLY_HISTORY_SIZE;
    return stats.hourly_history[idx];
  }
  return stats.current_hour_entry;
}

// --- Monthly chart: X-axis date labels at midnight boundaries ---

// `tick_up`: rows of a tick inside the chart.
static void draw_monthly_xlabels(Adafruit_GFX &gfx,
                                   int16_t chart_x, int16_t chart_y,
                                   int16_t chart_w, int16_t chart_h,
                                   bool large, time_t oldest_time,
                                   float total_seconds, int16_t tick_up = 2)
{
  if (chart_h <= 20) return;

  gfx.setFont(large ? &FreeSans9pt7b : &TomThumb);
  gfx.setTextSize(1);
  gfx.setTextColor(EPD_BLACK);

  // Find the first midnight at or after oldest_time
  struct tm mt;
  localtime_r(&oldest_time, &mt);
  mt.tm_hour = 0;
  mt.tm_min = 0;
  mt.tm_sec = 0;
  time_t midnight = mktime(&mt);
  if (midnight <= oldest_time)
    midnight += 86400;

  // Adaptive stride: keep weekly cadence when the span yields >=2 weekly
  // labels; otherwise step down so cold-start charts still have scale refs.
  float span_days = total_seconds / 86400.0f;
  int stride_days;
  if (span_days >= 14.0f)      stride_days = 7;
  else if (span_days >= 6.0f)  stride_days = 3;
  else if (span_days >= 3.0f)  stride_days = 2;
  else                         stride_days = 1;
  time_t stride_sec = (time_t)stride_days * 86400;

  time_t end_time = oldest_time + (time_t)total_seconds;
  while (midnight < end_time)
  {
    int16_t mark_x = chart_x + (int16_t)((float)(midnight - oldest_time) / total_seconds * chart_w);
    if (mark_x >= chart_x + 5 && mark_x <= chart_x + chart_w - 10)
    {
      const int16_t axis_y = chart_y + chart_h;
      gfx.drawLine(mark_x, axis_y - tick_up, mark_x, axis_y + 1, EPD_BLACK);

      struct tm label_tm;
      localtime_r(&midnight, &label_tm);
      const char *mon = month_abbr[label_tm.tm_mon];
      char dlabel[8];
      snprintf(dlabel, sizeof(dlabel), "%s %d", mon, label_tm.tm_mday);
      int16_t dlx, dly; uint16_t dlw, dlh;
      gfx.getTextBounds(dlabel, 0, 0, &dlx, &dly, &dlw, &dlh);
      gfx.setCursor(mark_x - dlw / 2 - dlx, axis_y + 3 + dlh);
      gfx.print(dlabel);
    }
    midnight += stride_sec;
  }
}

// --- Monthly chart: hourly resolution for large displays ---
// Draws all hourly entries as three Catmull-Rom splines (max solid, avg dotted,
// min solid), showing daily temperature cycles and transient events over 30 days.

static void render_monthly_hourly(Adafruit_GFX &gfx, const Rect &zone,
                                    int16_t chart_x, int16_t chart_y,
                                    int16_t chart_w, int16_t chart_h,
                                    const DisplayStats &stats, time_t now)
{
  int total_pts = stats.hourly_count + (stats.has_current_hour ? 1 : 0);
  if (total_pts < 2) return;

  // Heap-allocate to avoid both stack overflow (720+ × 2B × 3 = ~4.3KB) and
  // permanent BSS usage that pushes past pioarduino's effective DRAM ceiling
  // on ESP32 boards without PSRAM (~48KB BSS limit).
  int16_t *py_avg = (int16_t *)malloc((HOURLY_HISTORY_SIZE + 1) * sizeof(int16_t));
  int16_t *py_min = (int16_t *)malloc((HOURLY_HISTORY_SIZE + 1) * sizeof(int16_t));
  int16_t *py_max = (int16_t *)malloc((HOURLY_HISTORY_SIZE + 1) * sizeof(int16_t));
  if (!py_avg || !py_min || !py_max) {
    free(py_avg); free(py_min); free(py_max);
    return;
  }

  // First pass: collect temp values, forward-fill sentinels, find Y range
  int16_t last_avg = 200, last_min = 200, last_max = 200; // 20°C default
  float y_min_f = 999.0f, y_max_f = -999.0f;

  for (int i = 0; i < total_pts; i++)
  {
    HourlyEntry e = get_hourly_entry(stats, i);

    // Forward-fill sentinel entries (cold start / gap) with last known value
    if (e.min_x10 == HOURLY_NO_DATA)
      e = { last_min, last_max, last_avg };
    else
    {
      last_avg = e.avg_x10;
      last_min = e.min_x10;
      last_max = e.max_x10;
    }

    // Store raw temp_x10 values (converted to pixel Y in second pass)
    py_avg[i] = e.avg_x10;
    py_min[i] = e.min_x10;
    py_max[i] = e.max_x10;

    float fmin = e.min_x10 / 10.0f;
    float fmax = e.max_x10 / 10.0f;
    if (fmin < y_min_f) y_min_f = fmin;
    if (fmax > y_max_f) y_max_f = fmax;
  }

  const HeatDisplay *heat = heat_of(stats);
  pad_y_range(y_min_f, y_max_f, chart_h, heat ? HEAT_BARS_ROWS + 4 : 6);
  float y_range = y_max_f - y_min_f;

  // Gridlines + Y-axis labels
  draw_y_grid(gfx, zone.x, y_label_width(true), chart_x, chart_y, chart_w, chart_h,
              true, y_min_f, y_range, zone.y + LARGE_LABEL_TOP,
              heat ? HEAT_BARS_ROWS + 1 : 0);

  // Second pass: convert temp_x10 values to pixel Y coordinates in-place
  for (int i = 0; i < total_pts; i++)
  {
    py_avg[i] = chart_y + chart_h - 1 - (int16_t)((py_avg[i] / 10.0f - y_min_f) / y_range * (chart_h - 1));
    py_min[i] = chart_y + chart_h - 1 - (int16_t)((py_min[i] / 10.0f - y_min_f) / y_range * (chart_h - 1));
    py_max[i] = chart_y + chart_h - 1 - (int16_t)((py_max[i] / 10.0f - y_min_f) / y_range * (chart_h - 1));
  }

  // Three curves: avg (solid 2px), min/max envelope (dotted 1px, 2px spacing).
  int16_t y_clamp_max = (int16_t)(chart_y + chart_h - 1);
  draw_spline(gfx, py_avg, total_pts, chart_x, chart_w,
               chart_y, y_clamp_max, true, EPD_BLACK);
  draw_spline_dotted(gfx, py_max, total_pts, chart_x, chart_w,
                      chart_y, y_clamp_max, 2, EPD_BLACK);
  draw_spline_dotted(gfx, py_min, total_pts, chart_x, chart_w,
                      chart_y, y_clamp_max, 2, EPD_BLACK);

  // X-axis date labels every 7 days
  time_t oldest_time = stats.hourly_latest_time - (time_t)(stats.hourly_count - 1) * 3600;
  float total_seconds = (float)(total_pts - 1) * 3600;
  draw_monthly_xlabels(gfx, chart_x, chart_y, chart_w, chart_h,
                        true, oldest_time, total_seconds, heat ? 0 : 2);
  if (heat)
    draw_heat_days(gfx, *heat->chart, chart_x, chart_w, chart_y + chart_h - 2,
                   oldest_time, total_seconds, now);

  free(py_avg); free(py_min); free(py_max);
}

// --- Monthly chart: daily-derived view for small displays ---
// Groups hourly entries into days and draws daily min/max/avg splines,
// matching the visual style of the original daily chart.

static void render_monthly_daily(Adafruit_GFX &gfx, const Rect &zone,
                                   int16_t chart_x, int16_t chart_y,
                                   int16_t chart_w, int16_t chart_h,
                                   int16_t label_w, bool large,
                                   const DisplayStats &stats)
{
  int total_hourly = stats.hourly_count + (stats.has_current_hour ? 1 : 0);
  if (total_hourly == 0) return;

  // Derive daily summaries by grouping hourly entries by calendar day.
  // Uses hour-of-day modular arithmetic to detect midnight crossings,
  // avoiding expensive localtime_r calls in the inner loop.
  // (Ignores DST transitions — off by ±1 hour on transition days, negligible.)
  struct DerivedDay { float min_f, max_f, avg_f; uint8_t day; uint8_t month; };
  DerivedDay days[32];
  int num_days = 0;

  // Get hour-of-day for the oldest entry (one localtime_r call)
  time_t oldest_time = stats.hourly_latest_time - (time_t)(stats.hourly_count - 1) * 3600;
  struct tm oldest_tm;
  localtime_r(&oldest_time, &oldest_tm);
  int h = oldest_tm.tm_hour;

  int16_t day_min = TEMP_INIT_MIN_X10, day_max = TEMP_INIT_MAX_X10;
  int32_t day_sum = 0;
  int day_count = 0;
  float y_min = 999.0f, y_max = -999.0f;

  for (int i = 0; i < total_hourly; i++)
  {
    HourlyEntry e = get_hourly_entry(stats, i);

    // Skip sentinel entries (cold start gaps)
    if (e.min_x10 == HOURLY_NO_DATA) { h = (h + 1) % 24; continue; }

    if (e.min_x10 < day_min) day_min = e.min_x10;
    if (e.max_x10 > day_max) day_max = e.max_x10;
    day_sum += e.avg_x10;
    day_count++;

    h = (h + 1) % 24;
    bool midnight = (h == 0);
    bool last = (i == total_hourly - 1);

    if ((midnight || last) && day_count > 0 && num_days < 32)
    {
      // Compute the calendar date for this day (one localtime_r per day)
      time_t day_time = oldest_time + (time_t)i * 3600;
      struct tm day_tm;
      localtime_r(&day_time, &day_tm);

      days[num_days].min_f = day_min / 10.0f;
      days[num_days].max_f = day_max / 10.0f;
      days[num_days].avg_f = (float)day_sum / day_count / 10.0f;
      days[num_days].day = day_tm.tm_mday;
      days[num_days].month = day_tm.tm_mon + 1;

      if (days[num_days].min_f < y_min) y_min = days[num_days].min_f;
      if (days[num_days].max_f > y_max) y_max = days[num_days].max_f;
      num_days++;

      day_min = TEMP_INIT_MIN_X10; day_max = TEMP_INIT_MAX_X10;
      day_sum = 0; day_count = 0;
    }
  }

  if (num_days < 2) return;

  pad_y_range(y_min, y_max, chart_h, 2);
  float y_range = y_max - y_min;

  // Gridlines + Y-axis labels
  draw_y_grid(gfx, zone.x, label_w, chart_x, chart_y, chart_w, chart_h,
              large, y_min, y_range);

  // Convert to pixel Y coordinates
  int16_t py_min_arr[32], py_max_arr[32], py_avg_arr[32];
  for (int i = 0; i < num_days; i++)
  {
    py_min_arr[i] = chart_y + chart_h - 1 - (int16_t)((days[i].min_f - y_min) / y_range * (chart_h - 1));
    py_max_arr[i] = chart_y + chart_h - 1 - (int16_t)((days[i].max_f - y_min) / y_range * (chart_h - 1));
    py_avg_arr[i] = chart_y + chart_h - 1 - (int16_t)((days[i].avg_f - y_min) / y_range * (chart_h - 1));
  }

  // Draw curves: avg solid, min/max dotted envelope.
  // On very short charts (< 20px), skip envelope — too cramped to be useful.
  int16_t y_clamp_max = (int16_t)(chart_y + chart_h - 1);
  draw_spline(gfx, py_avg_arr, num_days, chart_x, chart_w,
               chart_y, y_clamp_max, false, EPD_BLACK);
  if (chart_h >= 20)
  {
    draw_spline_dotted(gfx, py_max_arr, num_days, chart_x, chart_w,
                        chart_y, y_clamp_max, 2, EPD_BLACK);
    draw_spline_dotted(gfx, py_min_arr, num_days, chart_x, chart_w,
                        chart_y, y_clamp_max, 2, EPD_BLACK);
  }

  // X-axis date labels every 7 days
  if (chart_h > 20 && num_days > 7)
  {
    gfx.setFont(large ? &FreeSans9pt7b : &TomThumb);
    gfx.setTextSize(1);
    gfx.setTextColor(EPD_BLACK);

    for (int i = 0; i < num_days; i += 7)
    {
      int16_t mark_x = chart_x + (int16_t)((float)i / (num_days - 1) * chart_w);
      gfx.drawLine(mark_x, chart_y + chart_h - 2, mark_x, chart_y + chart_h + 1, EPD_BLACK);

      const char *mon = (days[i].month >= 1 && days[i].month <= 12)
        ? month_abbr[days[i].month - 1] : "?";
      char dlabel[8];
      snprintf(dlabel, sizeof(dlabel), "%s %d", mon, days[i].day);
      int16_t dlx, dly; uint16_t dlw, dlh;
      gfx.getTextBounds(dlabel, 0, 0, &dlx, &dly, &dlw, &dlh);
      gfx.setCursor(mark_x - dlw / 2 - dlx, chart_y + chart_h + 3 + dlh);
      gfx.print(dlabel);
    }
  }
}

// --- Monthly chart entry point ---
// Large displays (chart_w >= 400): hourly resolution showing daily cycles.
// Small displays: daily summaries derived from hourly data.

void render_monthly_chart(Adafruit_GFX &gfx, const Rect &zone,
                           const DisplayStats &stats, time_t now)
{
  if (zone.h < 20) return;

  int total = stats.hourly_count + (stats.has_current_hour ? 1 : 0);
  if (total == 0) return;

  draw_hline(gfx, zone.x, zone.y, zone.w, EPD_BLACK);

  // Chart area dimensions
  bool large = (zone.h >= 80);
  int16_t label_w = y_label_width(large);
  int16_t pad_top = large ? LARGE_PAD_TOP : 3;
  int16_t pad_bot = large ? LARGE_PAD_BOT : (zone.h > 30 ? 10 : 2);
  int16_t pad_right = large ? 6 : 3;
  int16_t chart_x = zone.x + label_w;
  int16_t chart_y = zone.y + pad_top;
  int16_t chart_w = zone.w - label_w - pad_right;
  int16_t chart_h = zone.h - pad_top - pad_bot;

  if (chart_w < 10 || chart_h < 10) return;

  // Large displays have enough pixels to show all 720 hourly entries
  // with daily temperature cycles visible. Small displays aggregate
  // into daily min/max/avg for a cleaner view.
  if (chart_w >= 400)
    render_monthly_hourly(gfx, zone, chart_x, chart_y, chart_w, chart_h,
                           stats, now);
  else
    render_monthly_daily(gfx, zone, chart_x, chart_y, chart_w, chart_h,
                          label_w, large, stats);
}

// Rendered width of a string in the current font, left bearing included.
static int16_t text_width(Adafruit_GFX &gfx, const char *s)
{
  int16_t bx, by; uint16_t bw, bh;
  gfx.getTextBounds(s, 0, 0, &bx, &by, &bw, &bh);
  return (int16_t)bw + bx;
}

// False until the clock has been set.
static bool has_date(const struct tm *t) { return t->tm_year + 1900 >= 2024; }

int16_t render_info(Adafruit_GFX &gfx, int16_t x, int16_t y, int16_t w,
                     uint32_t battery_mv, bool low_battery,
                     const struct tm *nowtm, int16_t reserve, bool date_first)
{
  // Three tiers: compact (landscape embed), normal (200x200), large (920x680)
  bool compact = (w < 160);
  bool large = (w >= 600);
  uint16_t bat_color = low_battery ? EPD_RED : EPD_BLACK;

  int16_t bat_w = compact ? 12 : (large ? 28 : 18);
  int16_t bat_h = bat_w / 2;

  // Measure text to compute vertical centering within the info zone
  const GFXfont *info_font = compact ? &Org_01 : (large ? &FreeSans12pt7b : &FreeSans9pt7b);
  gfx.setFont(info_font);
  gfx.setTextSize(1);

  char bat_str[16];
  if (compact)
    snprintf(bat_str, sizeof(bat_str), "%.2fV", battery_mv / 1000.0f);
  else
    snprintf(bat_str, sizeof(bat_str), "%dmV", (int)battery_mv);

  // The last screen tells the day the battery died, and the voltage is then always
  // near the cutoff: it gives way to the year.
  char t_year[16];
  snprintf(t_year, sizeof(t_year), "%s %d %d", month_abbr[nowtm->tm_mon], nowtm->tm_mday,
           nowtm->tm_year + 1900);
  if (date_first && has_date(nowtm))
  {
    const int16_t room = w - 6 - 4 - bat_w - (large ? 12 : 6) - 6 - text_width(gfx, t_year)
                         - (compact && low_battery ? 4 : 0);
    if (text_width(gfx, bat_str) > room)
      snprintf(bat_str, sizeof(bat_str), "%.2fV", battery_mv / 1000.0f);
    if (text_width(gfx, bat_str) > room)
      bat_str[0] = '\0';
  }

  int16_t tbx, tby; uint16_t tbw, tbh;
  gfx.getTextBounds(bat_str[0] ? bat_str : "0", 0, 0, &tbx, &tby, &tbw, &tbh);
  int16_t text_h = -tby; // ascent (tby is negative)

  // Center icon and text vertically in the info zone.
  // Zone heights: 30px (large portrait), 22px (small portrait), ~12px (landscape embed)
  int16_t zone_h = compact ? (bat_h + 4) : (large ? 30 : 22);
  int16_t mid_y = y + zone_h / 2;

  int16_t bat_x = x + 4;
  int16_t bat_y = mid_y - bat_h / 2;
  draw_battery_icon(gfx, bat_x, bat_y, bat_w, bat_h, battery_mv, low_battery, bat_color);
  if (compact && low_battery)
    bat_w += 4; // the mark after the icon

  int16_t text_baseline = mid_y + text_h / 2;

  gfx.setTextColor(bat_color);
  gfx.setCursor(bat_x + bat_w + (large ? 12 : 6), text_baseline);
  gfx.print(bat_str);

  // Date + time, right-aligned, same baseline. Pick the longest variant that
  // fits in the space between the battery text and the right edge: full date
  // with year, then date without year, then time-only.
  gfx.setTextColor(EPD_BLACK);

  char t_only[8];
  char t_date[16];
  char t_full[24];
  if (has_date(nowtm))
    strftime(t_only, sizeof(t_only), "%H:%M", nowtm);
  else
    snprintf(t_only, sizeof(t_only), "--:--"); // it would count from zero
  snprintf(t_date, sizeof(t_date), "%s %d  %s",
           month_abbr[nowtm->tm_mon], nowtm->tm_mday, t_only);
  snprintf(t_full, sizeof(t_full), "%s %d %d  %s",
           month_abbr[nowtm->tm_mon], nowtm->tm_mday,
           nowtm->tm_year + 1900, t_only);

  int16_t bat_text_end = bat_x + bat_w + (bat_str[0] ? (large ? 12 : 6) + (int16_t)tbw : 0);
  int16_t min_gap = large ? 20 : date_first ? 6 : 10;
  int16_t avail_w = (x + w - 6) - bat_text_end - reserve - min_gap;

  // Skip date if clock is pre-NTP (year looks bogus)
  bool year_ok = has_date(nowtm);
  const char *candidates[3];
  int nc = 0;
  if (year_ok)
  {
    candidates[nc++] = t_full;
    candidates[nc++] = date_first ? t_year : t_date;
  }
  candidates[nc++] = t_only;

  const char *time_str = t_only;
  for (int i = 0; i < nc; i++)
  {
    gfx.getTextBounds(candidates[i], 0, 0, &tbx, &tby, &tbw, &tbh);
    if ((int16_t)tbw <= avail_w || i == nc - 1)
    {
      time_str = candidates[i];
      break;
    }
  }

  gfx.setCursor(x + w - tbw - 6 - tbx, text_baseline);
  gfx.print(time_str);
  return bat_text_end;
}

// Compact span: "45m" under an hour, "7h" under a day, "21d" beyond.
static void fmt_span(char *buf, size_t n, time_t secs)
{
  if (secs < 0) secs = 0;
  if (secs < 3600)
    snprintf(buf, n, "%dm", (int)(secs / 60));
  else if (secs < 86400)
    snprintf(buf, n, "%dh", (int)(secs / 3600));
  else
    snprintf(buf, n, "%dd", (int)(secs / 86400));
}

#define FOOTER_TEXT_LEN 128

// The build, with "+" for uncommitted changes: "-dirty" costs a small panel a counter.
static void version_text(char *out, size_t n)
{
  static const char dirty[] = "-dirty";
  const size_t len = strlen(GIT_HASH), tail = sizeof(dirty) - 1;
  const bool modified = len > tail && strcmp(GIT_HASH + len - tail, dirty) == 0;
  snprintf(out, n, "%.*s%s", (int)(modified ? len - tail : len), GIT_HASH, modified ? "+" : "");
}

// Adds a field if all of it fits, and says whether it did: half a counter would
// read as a smaller one. `text` holds FOOTER_TEXT_LEN.
static bool footer_add(Adafruit_GFX &gfx, int16_t room, char *text, const char *fmt, ...)
{
  const size_t len = strlen(text);
  size_t pos = len;
  if (len > 0 && len < FOOTER_TEXT_LEN - 1)
    text[pos++] = ' ';
  va_list ap;
  va_start(ap, fmt);
  const int w = vsnprintf(text + pos, FOOTER_TEXT_LEN - pos, fmt, ap);
  va_end(ap);
  if (w >= 0 && (size_t)w < FOOTER_TEXT_LEN - pos && text_width(gfx, text) <= room)
    return true;
  text[len] = '\0';
  return false;
}

// Sets the footer's font and builds its text, most useful first. False if the
// version did not fit: the status indicators show it then.
static bool build_footer_text(Adafruit_GFX &gfx, const Rect &zone, char *text,
                              time_t now, const DisplayStats &stats)
{
  const bool large = (zone.w >= 600);
  gfx.setFont(large ? &FreeSans12pt7b : &Org_01);
  gfx.setTextSize(1);
  gfx.setTextWrap(false); // or a width saturates at the canvas edge
  const int16_t room = zone.w - (large ? 8 : 4);
  text[0] = '\0';

  // The empty-battery screen can come before the start is recorded: a set clock would
  // then count from 1970.
  const bool started = time_is_plausible(stats.first_boot_time) || !time_is_plausible(now);
  const time_t uptime = now - stats.first_boot_time;
  const int up_days = (int)(uptime / 86400), up_hours = (int)(uptime % 86400 / 3600);
  char age[10];
  if (started && up_days >= 1 && up_days < 10 && up_hours > 0)
    footer_add(gfx, room, text, "%dd%dh", up_days, up_hours);
  else if (started)
  {
    fmt_span(age, sizeof(age), uptime);
    footer_add(gfx, room, text, "%s", age);
  }
  if (started && up_days >= 1)
    footer_add(gfx, room, text, "%dr/d",
               (int)(((int64_t)stats.display_refresh_count * 86400 + uptime / 2) / uptime));

  // Shown only when there is something to say.
  // An unknown wake cause shows the raw bitmap, so that a new source can be told from
  // the screen. BIT(0) is IDF's "undefined", set on every boot that is not a
  // deep-sleep wake (power-on, flash, crash reset).
  if (stats.wake_cause == WAKE_RESET && (stats.wake_causes_raw & ~1u) != 0)
    footer_add(gfx, room, text, "w:?%x", (unsigned)stats.wake_causes_raw);
  if (stats.lp_error_count > 0)
    footer_add(gfx, room, text, "e%u", (unsigned)stats.lp_error_count);
  if (stats.ulp_reinit_count > 1)
    footer_add(gfx, room, text, "u%u", (unsigned)stats.ulp_reinit_count);
  // A working correction hides its own drift; this says it is armed and by how
  // much (ppm, sign as the raw rate: positive = the oscillator runs fast).
  if (stats.drift_comp_ppm != 0)
    footer_add(gfx, room, text, "c%+d", (int)stats.drift_comp_ppm);
  if (stats.bad_pin27_count > 0)
    footer_add(gfx, room, text, "b27:%u", (unsigned)stats.bad_pin27_count);

  char version[24];
  version_text(version, sizeof(version));
  const bool version_shown = footer_add(gfx, room, text, "%s", version);

  footer_add(gfx, room, text, "#%d", stats.boot_count);
  footer_add(gfx, room, text, "r%d", stats.display_refresh_count);
  // Confirms that resyncs work. One that fails has a badge.
  if (stats.ntp_synced && stats.last_sync_time > 0)
  {
    fmt_span(age, sizeof(age), now - stats.last_sync_time);
    footer_add(gfx, room, text, "s%s", age);
  }
  // The ESP32-E's coprocessor does not count its wakes.
  if (stats.lp_wake_count > 0)
    footer_add(gfx, room, text, "lp%u", (unsigned)stats.lp_wake_count);
  return version_shown;
}

void render_footer(Adafruit_GFX &gfx, const Rect &zone,
                    time_t now, const DisplayStats &stats)
{
  draw_hline(gfx, zone.x, zone.y, zone.w, EPD_BLACK);

  bool large = (zone.w >= 600);
  char text[FOOTER_TEXT_LEN];
  build_footer_text(gfx, zone, text, now, stats);
  gfx.setTextColor(EPD_BLACK);

  // Center text vertically in the footer zone
  int16_t fx, fy; uint16_t fw, fh;
  gfx.getTextBounds("M", 0, 0, &fx, &fy, &fw, &fh);
  int16_t footer_text_y = zone.y + zone.h / 2 + (-fy) / 2;

  gfx.setCursor(zone.x + (large ? 4 : 2), footer_text_y);
  gfx.print(text);
  gfx.setTextWrap(true);
}

// --- Status indicators (top-left corner of temp zone) ---

// Must cover every token that can be emitted in one frame, because nothing
// bounds-checks ntok: overrunning tok[] is a stack overwrite, not a dropped
// badge. The worst case is 12 — lab flags, USB window, NOARCH, LOW BAT, crash,
// WIFI-or-NTP, NOSYNC, SENSOR, DRIFT, its ppm summary, LP, and the git hash the
// footer could not fit — plus, with a radio, NORF-or-RFLIM, NOHEAT and NOLOG. Either
// way this carries one spare slot. Count again before adding a badge.
#ifdef USE_RADIO_SX1231
#define IND_MAX_TOKENS 16
#else
#define IND_MAX_TOKENS 13
#endif
#define IND_TOKEN_LEN  80
#define IND_LINE_LEN   128

// Longest prefix of s that fits in max_w, never less than one character
// (otherwise a too-narrow zone would loop forever).
static int fit_prefix(Adafruit_GFX &gfx, const char *s, int16_t max_w)
{
  char buf[IND_TOKEN_LEN + 1];
  int len = (int)strlen(s);
  if (len > IND_TOKEN_LEN) len = IND_TOKEN_LEN;
  int best = 1;
  for (int n = 1; n <= len; n++)
  {
    memcpy(buf, s, (size_t)n);
    buf[n] = '\0';
    if (text_width(gfx, buf) > max_w)
      break;
    best = n;
  }
  return best;
}

// Height one indicator line occupies in the font the zone will use.
static int16_t indicator_line_h(Adafruit_GFX &gfx, const Layout &L)
{
  bool large = (L.dh >= 400 || L.dw >= 600);
  gfx.setFont(large ? &FreeSans12pt7b : &Org_01);
  gfx.setTextSize(1);
  int16_t bx, by; uint16_t bw, bh;
  gfx.getTextBounds("Mg", 0, 0, &bx, &by, &bw, &bh);
  return (int16_t)bh + (large ? 6 : 3);
}

// `later_w`: width of the lines after the first.
static void render_status_indicators(Adafruit_GFX &gfx, const Layout &L,
                                       const DisplayStats &stats, bool low_battery,
                                       time_t now, int16_t later_w)
{
  // Only render when there's an issue — no clutter when things are normal
  bool significant_drift = abs(stats.clock_drift_ms) >= 60000;  // >= 1 minute
  bool debug_build = !stats.power_efficient;
  bool resync_failing = stats.resync_fail_count > 0;
  // LP errors are only alarm-worthy when they form a meaningful fraction of
  // wake attempts (>=10%). Ignore rare transients and early-boot noise.
  bool lp_errors_significant = stats.lp_wake_count > 0
                             && stats.lp_error_count >= 3
                             && stats.lp_error_count * 10 >= stats.lp_wake_count;
  if (!low_battery && stats.wifi_ok && stats.ntp_synced && stats.sensor_ok
      && !stats.dummy_sensor && !stats.mock_data && !significant_drift
      && !resync_failing && stats.archive_fault == 0
      && !debug_build && !lp_errors_significant && stats.crash_count == 0
      && !stats.usb_window && stats.experiment_arm == 0
#ifdef USE_RADIO_SX1231
      && !stats.heat.radio_fault && !stats.heat.duty_limited && !stats.heat.no_heat && !stats.heat.no_log
#endif
     )
    return;

  // Badges, most severe first — the tail is what gets replaced by a "+" when
  // the panel runs out of room.
  char tok[IND_MAX_TOKENS][IND_TOKEN_LEN];
  int ntok = 0;

  // Lab-build flags lead, in a single token. They are not a failure, but they
  // are the only badge that changes how the BIG NUMBER should be read — a
  // DummySensor build shows a constant 12.3C as if it were a measurement — and
  // that warning cannot come from anywhere but the screen. Ranked last it was
  // droppable: on a 200x200 a crash badge plus a drift badge already fill the
  // three available lines, so a lab build that had also crashed hid the fact
  // its reading was synthetic. Everything below it is also on serial and in the
  // coredump. One token, not three, so it costs at most one line — and in a
  // field build it is absent entirely, so leading with it costs nothing there.
  {
    char lab[IND_TOKEN_LEN];
    int pos = 0;
    // An experiment arm supersedes the plain debug badge rather than stacking
    // with it: it already implies a lab build, it carries the same sleep
    // interval, and the 200x200 status line is the scarce resource — a drift
    // badge, its ppm summary and the repeated hash are usually there too.
    if (stats.experiment_arm)
      pos += snprintf(lab + pos, IND_TOKEN_LEN - pos, "! EXP %u %ds",
                      (unsigned)stats.experiment_arm, SLEEP_INTERVAL_S);
    else if (debug_build)
      pos += snprintf(lab + pos, IND_TOKEN_LEN - pos, "! DEBUG %ds", SLEEP_INTERVAL_S);
    if (stats.dummy_sensor)
      pos += snprintf(lab + pos, IND_TOKEN_LEN - pos, "%s", pos ? "/DUMMY" : "! DUMMY");
    if (stats.mock_data)
      pos += snprintf(lab + pos, IND_TOKEN_LEN - pos, "%s", pos ? "/MOCK" : "! MOCK");
    // The three below name which term of power_efficient fired. Without them a
    // bare "! DEBUG 60s" covers everything from "serial is on" to "this build
    // resyncs every 15 minutes", and a photo of the panel cannot tell a
    // harvested figure apart from a field one. With them, sleep shows as <n>s
    // and a suffix-free badge can only mean serial.
    if (stats.ppk2_instrumented)
      pos += snprintf(lab + pos, IND_TOKEN_LEN - pos, "%s", pos ? "/PPK2" : "! PPK2");
    if (stats.resync_overridden)
      pos += snprintf(lab + pos, IND_TOKEN_LEN - pos, "%s", pos ? "/RESYNC" : "! RESYNC");
    if (stats.refresh_overridden)
      pos += snprintf(lab + pos, IND_TOKEN_LEN - pos, "%s", pos ? "/REFRESH" : "! REFRESH");
    if (stats.lut_overridden)
      pos += snprintf(lab + pos, IND_TOKEN_LEN - pos, "%s", pos ? "/LUT" : "! LUT");
    if (pos)
      snprintf(tok[ntok++], IND_TOKEN_LEN, "%s", lab);
  }

  // Held awake to keep the USB port enumerated for a reflash. Ranked with the
  // lab flags and for the same reason: the board is drawing milliamps instead of
  // microamps, and its own CPU is warming the sensor beside it, so the number
  // above is biased upward while this is on the panel. It is also the only way to
  // tell a parked board from a sleeping one without instruments.
  if (stats.usb_window)
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! USB");

  // Nothing is being archived. Ranked ahead of the crash badge because it is
  // the only condition here that is still destroying data: every hour it goes
  // unnoticed is permanently lost, whereas a crash's payload is already saved
  // to the coredump partition and does not degrade. It also cannot be seen any
  // other way — DISABLE_SERIAL removes the log line from release builds — and
  // it persists until someone runs `history.py backup` and erases the
  // partition, so it must survive the "+" overflow marker.
  if (stats.archive_fault != 0)
  {
    switch (stats.archive_fault)
    {
      case HS_FAULT_FOREIGN_FORMAT:
        // Says which format is on flash: the archive is intact and readable by
        // tools/history.py, this build just does not speak that version.
        snprintf(tok[ntok++], IND_TOKEN_LEN, "! NOARCH fmt%u",
                 (unsigned)stats.archive_flash_format);
        break;
      case HS_FAULT_NO_PARTITION:
        snprintf(tok[ntok++], IND_TOKEN_LEN, "! NOARCH nopart");
        break;
      default:
        snprintf(tok[ntok++], IND_TOKEN_LEN, "! NOARCH io");
        break;
    }
  }

  // The next stop is the shutdown screen, and the red voltage in the info bar
  // looks like any other on a panel without red.
  if (low_battery)
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! LOW BAT");

#ifdef USE_RADIO_SX1231
  // The room is not being heated as asked. Ahead of the crash badge for the same
  // reason as the archive: it is still going on, and nothing else shows it.
  if (stats.heat.radio_fault)
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! NORF");
  else if (stats.heat.duty_limited)
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! RFLIM");
  if (stats.heat.no_heat)
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! NOHEAT");
  if (stats.heat.no_log)
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! NOLOG");
#endif

  if (stats.crash_count > 0)
  {
    // Crash forensics, e.g. "! PANIC x2 @#273/render 3h pc:42008a3c main".
    // The boot counter restarts after every crash (RTC_DATA is wiped), so
    // @#N is relative to the crashed boot's own power-on epoch. Ranked ahead of
    // the live-fault badges below: those describe a state you can still go and
    // read, this describes an event that is already over.
    static const char *stage_names[] = {
      "?", "boot", "ulp", "sensor", "ntp", "render", "lpinit", "sleep", "usb",
#ifdef USE_RADIO_SX1231
      "radio",
#endif
    };
    uint8_t st = (stats.crash_stage < sizeof(stage_names) / sizeof(stage_names[0]))
                 ? stats.crash_stage : 0;
    char *rst_str = tok[ntok++];
    int pos = snprintf(rst_str, IND_TOKEN_LEN, "! %s", stats.crash_reason);
    if (stats.crash_count > 1)
      pos += snprintf(rst_str + pos, IND_TOKEN_LEN - pos, " x%u",
                      (unsigned)stats.crash_count);
    pos += snprintf(rst_str + pos, IND_TOKEN_LEN - pos, " @#%d/%s",
                    (int)stats.crash_boot_count, stage_names[st]);
    if (stats.crash_time > 0 && now > (time_t)stats.crash_time)
    {
      char age[10];
      fmt_span(age, sizeof(age), now - (time_t)stats.crash_time);
      pos += snprintf(rst_str + pos, IND_TOKEN_LEN - pos, " %s", age);
    }
    if (stats.crash_pc != 0)
      snprintf(rst_str + pos, IND_TOKEN_LEN - pos, " pc:%x@%s %s",
               (unsigned)stats.crash_pc, stats.crash_elf_sha,
               stats.crash_task);
  }

  if (!stats.wifi_ok)
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! NO WIFI");
  else if (!stats.ntp_synced)  // WiFi connected but NTP failed — different root cause
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! NO NTP");

  // Resync attempts failing: both the WiFi and the SNTP path just defer, so
  // without this the only symptom is a clock quietly free-running for another
  // interval. "! NOSYNC x2 14d" = 2 failures in a row, clock last set 14d ago.
  if (resync_failing)
  {
    char age[10] = "?";
    if (stats.last_sync_time > 0)
      fmt_span(age, sizeof(age), now - stats.last_sync_time);
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! NOSYNC x%u %s",
             (unsigned)stats.resync_fail_count, age);
  }

  if (!stats.sensor_ok)
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! SENSOR");

  if (significant_drift)
  {
    // "! DRIFT -9559s/21d". The window is the measured span since the clock
    // was last set, not the resync interval — each failed attempt stretches it
    // by a full interval, and the rate only means something against the span
    // the drift actually accrued over.
    char *d = tok[ntok++];
    int pos = snprintf(d, IND_TOKEN_LEN, "! DRIFT %+ds",
                       (int)(stats.clock_drift_ms / 1000));
    if (stats.drift_window_s > 0)
    {
      char span[10];
      fmt_span(span, sizeof(span), stats.drift_window_s);
      snprintf(d + pos, IND_TOKEN_LEN - pos, "/%s", span);
    }

    // "-5250ppm n4 ±2%" — the summary that survives missing a resync: the
    // rate the retained samples agree on, how many there are, and how far the
    // worst one sits from that rate. Tight over several samples means the RC
    // error is a constant worth compensating for; wide means it moves, and no
    // single correction factor would hold.
    //
    // Its own token so it wraps onto its own line rather than splitting
    // mid-number on a narrow panel.
    if (stats.drift_ppm_count > 0)
    {
      // Window-weighted, i.e. total drift over total observed time. Windows
      // vary (adaptive interval, failed attempts stretching it), and a short
      // one is the noisier estimate — the ±1s quantisation of an NTP-set
      // clock is 12ppm over a day but 280ppm over an hour. An unweighted mean
      // would let the weakest sample pull hardest.
      int64_t wsum = 0, wtot = 0;
      for (uint8_t i = 0; i < stats.drift_ppm_count; i++)
      {
        wsum += (int64_t)stats.drift_ppm_hist[i] * stats.drift_win_min[i];
        wtot += stats.drift_win_min[i];
      }
      int32_t mean = wtot ? (int32_t)(wsum / wtot) : 0;
      char *r = tok[ntok++];
      pos = snprintf(r, IND_TOKEN_LEN, "%+dppm n%u",
                     (int)mean, (unsigned)stats.drift_ppm_count);
      if (stats.drift_ppm_count > 1 && mean != 0)
      {
        // Widest single deviation from that mean, as a share of it — so
        // "+-2%" reads the way it looks: every sample landed within 2% of the
        // rate. ASCII because Org_01 and FreeSans12pt7b stop at 0x7E.
        int32_t worst = 0;
        for (uint8_t i = 0; i < stats.drift_ppm_count; i++)
          worst = max(worst, (int32_t)abs(stats.drift_ppm_hist[i] - mean));
        int32_t pct = worst * 100 / abs(mean);
        snprintf(r + pos, IND_TOKEN_LEN - pos, " +-%d%%",
                 (int)min(pct, (int32_t)999));
      }
    }
  }

  if (lp_errors_significant)
  {
    // op 1 = trigger/command write, 2 = sensor data read. Error is the raw
    // esp_err_t — grep ESP-IDF esp_err.h (e.g. 0x107 = ESP_ERR_TIMEOUT).
    const char *op_str = (stats.last_lp_op == 1) ? "W"
                       : (stats.last_lp_op == 2) ? "R"
                       : "?";
    snprintf(tok[ntok++], IND_TOKEN_LEN, "! LP %s 0x%x",
             op_str, (unsigned)stats.last_lp_error);
  }

  // The build hash goes last, and only when the footer's own copy can't be
  // read. Nothing above is actionable without knowing which build produced it,
  // but leading with it would spend the widest line on a field the panel may
  // already be showing.
  {
    char footer_text[FOOTER_TEXT_LEN];
    if (!build_footer_text(gfx, L.foot, footer_text, now, stats))
      version_text(tok[ntok++], IND_TOKEN_LEN);
  }

  bool large = (L.dh >= 400 || L.dw >= 600);
  gfx.setFont(large ? &FreeSans12pt7b : &Org_01);
  gfx.setTextSize(1);
  gfx.setTextColor(EPD_BLACK);
  // Wrapping is done here, not by Adafruit_GFX: its wrap breaks mid-glyph-run
  // at the canvas edge and keeps going down the screen, over the temperature.
  gfx.setTextWrap(false);

  int16_t line_h = indicator_line_h(gfx, L);
  int16_t x = L.temp.x + 4;
  int16_t y = L.temp.y + (large ? 20 : 6);
  int16_t max_w = L.temp.w - 8;
  int16_t plus_w = text_width(gfx, " +");
  int16_t min_char_w = text_width(gfx, "M");
  // Advance of a space: measured as a difference because a space has no ink of
  // its own for getTextBounds to report.
  int16_t space_w = text_width(gfx, "M M") - 2 * min_char_w;

  // This runs after the temperature, and each line paints its own white band
  // first, so overflowing onto a second or third line stays readable — it
  // covers part of the digits instead of interleaving with them. Bounded by
  // the temp zone so it can never reach the sparkline below.
  int16_t max_lines = (int16_t)((L.temp.h - (y - L.temp.y)) / line_h);
  max_lines = constrain(max_lines, (int16_t)1, (int16_t)3);

  // Greedy pack: badges stay whole where they fit, one too wide for a whole
  // line is split rather than dropped, and a trailing "+" marks what didn't
  // fit at all (readable on serial, so the screen only has to say it exists).
  // Widths are accumulated rather than re-measured on a candidate string —
  // glyph advances are additive, and it keeps one line buffer on the stack.
  char line[IND_LINE_LEN];
  int t = 0;                 // next badge to place
  const char *rest = NULL;   // unplaced tail of a split badge
  int16_t lines_drawn = 0;

  while (t < ntok && lines_drawn < max_lines)
  {
    bool last_line = (lines_drawn == max_lines - 1);
    if (lines_drawn > 0)
      max_w = min(max_w, later_w);
    int len = 0;
    int16_t line_w = 0;
    line[0] = '\0';

    while (t < ntok)
    {
      const char *s = rest ? rest : tok[t];
      int sl = (int)strlen(s);
      int sep = len ? 1 : 0;
      const int16_t room = max_w - line_w - (sep ? space_w : 0);

      // The "+" costs width only on the last line, and only when something will
      // actually be left over. Placing a badge WHOLE leaves something over only
      // if another badge follows; SPLITTING one always does — including when it
      // is the last badge. Deciding the reservation before the split was known
      // let that case draw plus_w past the temp zone, and the white band behind
      // it erased pixels outside the zone too.
      int16_t avail = room;
      if (last_line && (rest || t + 1 < ntok))
        avail -= plus_w;
      const int16_t avail_split = last_line ? (int16_t)(room - plus_w) : room;

      if (text_width(gfx, s) <= avail && len + sep + sl < IND_LINE_LEN)
      {
        if (sep) line[len++] = ' ';
        memcpy(line + len, s, (size_t)sl);
        len += sl;
        line[len] = '\0';
        line_w = text_width(gfx, line);
        t++;
        rest = NULL;
        continue;
      }
      if (len == 0 || text_width(gfx, s) > max_w)
      {
        // Badge can never fit a line of its own, so splitting it here beats
        // flushing a half-empty line and splitting it on the next one anyway.
        if (avail_split < min_char_w)
          break;  // not even one character fits — flush the line as it stands
        int n = fit_prefix(gfx, s, avail_split);
        if (len + sep + n >= IND_LINE_LEN)
          break;
        if (sep) line[len++] = ' ';
        memcpy(line + len, s, (size_t)n);
        len += n;
        line[len] = '\0';
        rest = s + n;
      }
      break;  // line is full; the rest goes on the next one
    }

    if (len == 0)
      break;  // zone too narrow for even one character — nothing left to draw

    if (last_line && (t < ntok || rest) && len + 3 < IND_LINE_LEN)
    {
      line[len++] = ' ';
      line[len++] = '+';
      line[len] = '\0';
    }

    int16_t ly = y + lines_drawn * line_h;
    int16_t bx, by; uint16_t bw, bh;
    gfx.getTextBounds(line, x, ly, &bx, &by, &bw, &bh);
    gfx.fillRect(bx - 1, by - 1, (int16_t)bw + 2, (int16_t)bh + 2, EPD_WHITE);
    gfx.setCursor(x, ly);
    gfx.print(line);
    lines_drawn++;
  }

  gfx.setTextWrap(true);
}

// --- Heater control: the sign (docs/heater-display-design.md) ---

// The inside of a radiator: a gauge of the on-time behind fins. Grey while waiting, red
// while heating where the panel has it, else black.
static void draw_radiator_gauge(Adafruit_GFX &gfx, const Rect &in, int16_t fill, HeatSign sign)
{
  const int16_t level = in.y + in.h - fill;
  const bool grey = sign == HEAT_SIGN_WAITING;
  const uint16_t color = sign == HEAT_SIGN_ON ? EPD_RED : EPD_BLACK;
  for (int16_t y = level; y < in.y + in.h; y++)
    for (int16_t x = in.x; x < in.x + in.w; x++)
      if (!grey || (x + y) % 2 == 0)
        gfx.drawPixel(x, y, color);
}

static int16_t radiator_fill(uint8_t percent, int16_t h, int16_t least)
{
  return percent ? max((int)least, (min((int)percent, 100) * h + 50) / 100) : 0;
}

// A fin is white where it crosses a solid level.
static void draw_radiator_fin(Adafruit_GFX &gfx, int16_t x, int16_t w, const Rect &in, int16_t fill, bool grey)
{
  gfx.fillRect(x, in.y, w, in.h - fill, EPD_BLACK);
  gfx.fillRect(x, in.y + in.h - fill, w, fill, grey ? EPD_BLACK : EPD_WHITE);
}

static void draw_wave(Adafruit_GFX &gfx, float x, int16_t y, int16_t h, int16_t w, float swing)
{
  for (int16_t i = 0; i < h; i++)
    gfx.drawFastHLine((int16_t)lroundf(x + sinf(i * 2 * (float)M_PI / h) * swing), y + i, w, EPD_BLACK);
}

// For the 920x680 panel: the symbol above the radiator.
#define HEAT_SIGN_W 100

static bool has_large_sign(const Layout &L) { return !L.landscape && L.dw >= 600; }

static void draw_heat_sign_large(Adafruit_GFX &gfx, int16_t x, int16_t y, HeatSign sign, uint8_t percent)
{
  const int16_t w = HEAT_SIGN_W, body_y = y + 39, body_h = 50, fins = 5;
  const bool grey = sign == HEAT_SIGN_WAITING;
  for (int16_t i = 0; i < 3; i++)
    gfx.drawRoundRect(x + i, body_y + i, w - 2 * i, body_h - 2 * i, 6, EPD_BLACK);
  const Rect in = {(int16_t)(x + 5), (int16_t)(body_y + 5), w - 10, body_h - 10};
  const int16_t fill = radiator_fill(percent, in.h, 4);
  draw_radiator_gauge(gfx, in, fill, sign);
  for (int16_t i = 1; i <= fins; i++)
    draw_radiator_fin(gfx, x + i * w / (fins + 1) - 1, 3, in, fill, grey);
  gfx.fillRect(x + 15, body_y + body_h, 6, 5, EPD_BLACK);
  gfx.fillRect(x + w - 21, body_y + body_h, 6, 5, EPD_BLACK);

  const int16_t cx = x + w / 2;
  if (sign == HEAT_SIGN_FAULT)
  {
    gfx.fillRect(cx - 3, y + 1, 7, 20, EPD_BLACK);
    gfx.fillRect(cx - 3, y + 26, 7, 7, EPD_BLACK);
  }
  else if (sign == HEAT_SIGN_ON)
  {
    for (int16_t i = 1; i <= 3; i++)
      draw_wave(gfx, x + w * i / 4 - 1, y + 2, 30, 3, 5);
  }
  else
  {
    static const struct { int16_t x, y, size; } zs[] = {{-16, 19, 11}, {1, 4, 18}};
    for (const auto &z : zs)
    {
      const int16_t zx = cx + z.x, zy = y + z.y;
      gfx.fillRect(zx, zy, z.size, 3, EPD_BLACK);
      gfx.fillRect(zx, zy + z.size, z.size, 3, EPD_BLACK);
      for (int16_t i = -1; i <= 1; i++)
        gfx.drawLine(zx + z.size - 3 + i, zy + 2, zx + 2 + i, zy + z.size, EPD_BLACK);
    }
  }
}

// For every smaller panel: the symbol beside the radiator.
#define HEAT_SIGN_SMALL_W 39
#define HEAT_SIGN_SMALL_H 15

static void draw_heat_sign_small(Adafruit_GFX &gfx, int16_t x, int16_t y, HeatSign sign, uint8_t percent)
{
  if (sign == HEAT_SIGN_NONE)
    return;
  const bool grey = sign == HEAT_SIGN_WAITING;
  gfx.drawRoundRect(x, y, 25, 13, 2, EPD_BLACK);
  gfx.fillRect(x + 4, y + 13, 2, 2, EPD_BLACK);
  gfx.fillRect(x + 19, y + 13, 2, 2, EPD_BLACK);
  const Rect in = {(int16_t)(x + 2), (int16_t)(y + 2), 21, 9};
  const int16_t fill = radiator_fill(percent, in.h, 2);
  draw_radiator_gauge(gfx, in, fill, sign);
  for (int16_t i = 1; i <= 3; i++)
    draw_radiator_fin(gfx, x + 6 * i, 1, in, fill, grey);

  const int16_t sx = x + 29;
  if (sign == HEAT_SIGN_FAULT)
  {
    gfx.fillRect(sx + 2, y, 3, 8, EPD_BLACK);
    gfx.fillRect(sx + 2, y + 10, 3, 3, EPD_BLACK);
  }
  else if (sign == HEAT_SIGN_ON)
  {
    draw_wave(gfx, sx + 1, y, 13, 2, 1.4f);
    draw_wave(gfx, sx + 6, y, 13, 2, 1.4f);
  }
  else
  {
    static const struct { int16_t x, y, size; } zs[] = {{0, 8, 4}, {4, 0, 6}};
    for (const auto &z : zs)
    {
      gfx.drawFastHLine(sx + z.x, y + z.y, z.size, EPD_BLACK);
      gfx.drawFastHLine(sx + z.x, y + z.y + z.size - 1, z.size, EPD_BLACK);
      gfx.drawLine(sx + z.x + z.size - 1, y + z.y, sx + z.x, y + z.y + z.size - 1, EPD_BLACK);
    }
  }
}

// Battery over time, for the panels that have the sign beside them.
static void render_info_stacked(Adafruit_GFX &gfx, int16_t x, int16_t y, bool date,
                                  uint32_t battery_mv, bool low_battery, const struct tm *nowtm)
{
  const uint16_t color = low_battery ? EPD_RED : EPD_BLACK;
  char text[16];
  gfx.setFont(&Org_01);
  gfx.setTextSize(1);
  gfx.setTextWrap(false);

  draw_battery_icon(gfx, x, y, 12, 6, battery_mv, low_battery, color);
  snprintf(text, sizeof(text), "%.2fV", battery_mv / 1000.0f);
  gfx.setTextColor(color);
  gfx.setCursor(x + (low_battery ? 22 : 18), y + 5);
  gfx.print(text);

  // No date before the clock is set, as on the other panels.
  if (date && has_date(nowtm))
    snprintf(text, sizeof(text), "%s %d  %02d:%02d", month_abbr[nowtm->tm_mon], nowtm->tm_mday,
             nowtm->tm_hour, nowtm->tm_min);
  else if (!has_date(nowtm))
    snprintf(text, sizeof(text), "--:--");
  else
    snprintf(text, sizeof(text), "%02d:%02d", nowtm->tm_hour, nowtm->tm_min);
  gfx.setTextColor(EPD_BLACK);
  gfx.setCursor(x, y + 14);
  gfx.print(text);
  gfx.setTextWrap(true);
}

// Battery and time: a zone of its own, or the foot of the temperature zone in landscape.
// The small sign goes beside the battery, on the panels too small for the large one.
static void render_info_bar(Adafruit_GFX &gfx, const Layout &L, const HeatDisplay *heat,
                            uint32_t battery_mv, bool low_battery, const struct tm *nowtm,
                            bool date_first = false)
{
  if (L.landscape && heat)
  {
    // One block under the number, out of reach of the badges.
    const bool wide = L.temp.w >= 120;
    const int16_t y = L.temp.y + L.temp.h - (wide ? 26 : 24);
    render_info_stacked(gfx, L.temp.x + 4, y, wide, battery_mv, low_battery, nowtm);
    draw_heat_sign_small(gfx, L.temp.x + L.temp.w - (wide ? 10 : 4) - HEAT_SIGN_SMALL_W, y,
                         heat->sign, heat->percent);
    return;
  }
  if (L.landscape)
  {
    render_info(gfx, L.temp.x, L.temp.y + L.temp.h - 22, L.temp.w, battery_mv, low_battery, nowtm, 0,
                date_first);
    return;
  }
  const bool small_sign = heat && !has_large_sign(L);
  draw_hline(gfx, L.info.x, L.info.y, L.info.w, EPD_BLACK);
  const int16_t x = render_info(gfx, L.info.x, L.info.y, L.info.w, battery_mv, low_battery, nowtm,
                                small_sign ? 8 + HEAT_SIGN_SMALL_W : 0, date_first);
  if (small_sign)
    draw_heat_sign_small(gfx, x + 8, L.info.y + (L.info.h - HEAT_SIGN_SMALL_H) / 2 + 1, heat->sign, heat->percent);
}

struct TextLine {
  const char *text;
  const GFXfont *font;
  int16_t gap; // above it
};

static int16_t width_in(Adafruit_GFX &gfx, const GFXfont *font, const char *text)
{
  gfx.setFont(font);
  return text_width(gfx, text);
}

// Lines of text in the middle of a zone, one under the other.
static void draw_centered_lines(Adafruit_GFX &gfx, const Rect &zone, const TextLine *lines, int n)
{
  gfx.setTextWrap(false);
  gfx.setTextSize(1);
  gfx.setTextColor(EPD_BLACK);
  int16_t bx, by; uint16_t bw, bh;
  int16_t total = 0;
  for (int i = 0; i < n; i++)
  {
    gfx.setFont(lines[i].font);
    gfx.getTextBounds("E", 0, 0, &bx, &by, &bw, &bh);
    total += lines[i].gap - by;
  }
  int16_t y = zone.y + (zone.h - total) / 2;
  for (int i = 0; i < n; i++)
  {
    gfx.setFont(lines[i].font);
    gfx.getTextBounds("E", 0, 0, &bx, &by, &bw, &bh);
    y += lines[i].gap - by;
    gfx.getTextBounds(lines[i].text, 0, 0, &bx, &by, &bw, &bh);
    gfx.setCursor(zone.x + (zone.w - (int16_t)bw) / 2 - bx, y);
    gfx.print(lines[i].text);
  }
  gfx.setTextWrap(true);
}

// Words in the place of a chart that has nothing to show. `second` may be null.
static void render_caption(Adafruit_GFX &gfx, const Rect &zone, const char *first, const char *second)
{
  if (zone.h < 20)
    return;
  const bool large = zone.w >= 600;
  const GFXfont *font = large ? &FreeSans12pt7b : &FreeSans9pt7b;
  gfx.setTextWrap(false);
  gfx.setTextSize(1);
  if (width_in(gfx, font, first) > zone.w - 8 || (second && width_in(gfx, font, second) > zone.w - 8))
    font = &Org_01;
  const TextLine lines[] = {{first, font, 0}, {second, font, (int16_t)(large ? 14 : 7)}};
  draw_centered_lines(gfx, zone, lines, second ? 2 : 1);
}

// The charts, or why there are none.
static void render_charts(Adafruit_GFX &gfx, const Layout &L, const DisplayStats &stats,
                          time_t now, const struct tm *nowtm)
{
  if (!has_date(nowtm))
  {
    // Nothing is recorded without a clock, and restored readings have no place on a
    // chart that ends now. A reset tries the WiFi at once, where waiting can take hours.
    const bool large = L.spark.w >= 600;
    render_caption(gfx, L.spark, large ? "clock not set, nothing is recorded" : "no clock, no history",
                   !stats.wifi_configured ? nullptr
                   : large                ? "press reset to try WiFi again"
                                          : "reset to try again");
    render_monthly_chart(gfx, L.month, stats, now);
    return;
  }
  render_sparkline(gfx, L.spark, stats, now);
  if (stats.hourly_count == 0 && L.month.h >= 20)
  {
    draw_hline(gfx, L.month.x, L.month.y, L.month.w, EPD_BLACK);
    render_caption(gfx, L.month, "no history yet", nullptr);
    return;
  }
  render_monthly_chart(gfx, L.month, stats, now);
}

// --- Full dashboard render ---

void render_dashboard(Adafruit_GFX &gfx, int16_t w, int16_t h,
                       float temp, uint32_t battery_mv, bool low_battery,
                       time_t now, const struct tm *nowtm,
                       const DisplayStats &stats)
{
  Layout L = compute_layout(w, h);

  const int16_t temp_end = render_temperature(gfx, L, temp, stats);
  int16_t later_w = L.temp.w; // of the badge lines after the first
  const HeatDisplay *heat = heat_of(stats);
  if (heat && heat->sign != HEAT_SIGN_NONE && has_large_sign(L))
  {
    // Midway between the temperature and the edge, so it moves a little with the
    // digits. One line of badges fits above it.
    const int16_t x = (temp_end + L.dw - HEAT_SIGN_W) / 2;
    draw_heat_sign_large(gfx, x, L.temp.y + 28, heat->sign, heat->percent);
    later_w = x - 19;
  }

  render_status_indicators(gfx, L, stats, low_battery, now, later_w);
  render_charts(gfx, L, stats, now, nowtm);

  render_info_bar(gfx, L, heat, battery_mv, low_battery, nowtm);
  render_footer(gfx, L.foot, now, stats);
}

void render_empty_battery(Adafruit_GFX &gfx, int16_t w, int16_t h,
                           uint32_t battery_mv, time_t now,
                           const DisplayStats &stats)
{
  const Layout L = compute_layout(w, h);
  const bool large = (min(w, h) >= 400);
  struct tm nowtm;
  localtime_r(&now, &nowtm);

  Rect zone = L.temp;
  if (L.landscape)
    zone.h -= 24; // the battery and the time
  gfx.setTextWrap(false);
  gfx.setTextSize(1);

  const bool heats = heat_of(stats) != nullptr;
  const char *second = !large ? "charge + reset"
                       : heats ? "charge, then press reset, heating off"
                               : "charge, then press reset";
  const int n = (heats && !large) ? 3 : 2;

  const GFXfont *title = get_alert_font(w, h);
  if (!large)
  {
    title = &FreeSansBold24pt7b;
    if (n == 3 && !L.landscape)
      title = &FreeSansBold18pt7b;
    if (width_in(gfx, title, "EMPTY") > zone.w - 8)
      title = &FreeSansBold18pt7b;
    if (width_in(gfx, title, "EMPTY") > zone.w - 8)
      title = &FreeSansBold12pt7b;
  }
  const bool tight = n == 3 && !L.landscape;
  if (tight)
    zone.h -= 4; // the tail of the g
  TextLine lines[] = {
      {"EMPTY", title, 0},
      {second, &FreeSans9pt7b, (int16_t)(tight ? 4 : 8)},
      {"heating off", &FreeSans9pt7b, (int16_t)(tight ? 4 : 7)},
  };
  if (large)
  {
    lines[1].font = &FreeSans12pt7b;
    lines[1].gap = 18;
  }
  else
    for (int i = 1; i < n; i++)
      if (width_in(gfx, lines[i].font, lines[i].text) > zone.w - 2)
        lines[1].font = lines[2].font = &Org_01;
  draw_centered_lines(gfx, zone, lines, n);

  if (has_date(&nowtm)) // the last day is drawn against the present time
    render_sparkline(gfx, L.spark, stats, now);
  render_monthly_chart(gfx, L.month, stats, now);
  render_info_bar(gfx, L, nullptr, battery_mv, true, &nowtm, true);
  render_footer(gfx, L.foot, now, stats);
}

void render_switched_off(Adafruit_GFX &gfx, int16_t w, int16_t h, time_t now)
{
  const bool large = (min(w, h) >= 400);
  struct tm t;
  localtime_r(&now, &t);
  char left[40] = "OFF";
  if (has_date(&t))
  {
    if (w < 300)
      snprintf(left, sizeof(left), "OFF %s %d %d", month_abbr[t.tm_mon], t.tm_mday, t.tm_year + 1900);
    else
      snprintf(left, sizeof(left), "OFF  %s %d %d  %02d:%02d", month_abbr[t.tm_mon], t.tm_mday,
               t.tm_year + 1900, t.tm_hour, t.tm_min);
  }
  // Two lines where the year leaves no room for both.
  const bool stacked = w < 250;
  const char *right = w >= 300 ? "press reset to start" : "press reset";

  gfx.setTextWrap(false);
  gfx.setTextSize(1);
  gfx.setTextColor(EPD_BLACK);
  gfx.setFont(large ? &FreeSans12pt7b : &FreeSans9pt7b);
  const int16_t margin = large ? 4 : 2, y = h - (large ? 9 : 5);
  gfx.setCursor(margin, stacked ? y - 18 : y);
  gfx.print(left);
  gfx.setCursor(stacked ? margin : w - margin - text_width(gfx, right) - 1, y);
  gfx.print(right);
  gfx.setTextWrap(true);
}

#endif // DISABLE_DISPLAY
