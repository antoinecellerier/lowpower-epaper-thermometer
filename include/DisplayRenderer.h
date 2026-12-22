#pragma once

#include "Display.h"
#include "Adafruit_GFX.h"

struct Rect {
  int16_t x, y, w, h;
};

struct Layout {
  int16_t dw, dh;
  bool landscape;
  const GFXfont *big_font; // temperature font
  Rect temp;               // temperature zone
  Rect spark;              // 24h sparkline zone
  Rect month;              // 30-day bar chart zone
  Rect info;               // battery + time zone (portrait only; zero in landscape)
  Rect foot;               // debug footer zone
};

Layout compute_layout(int16_t w, int16_t h);

// Full dashboard render — the single entry point used by both the device
// and the simulator. Draws all zones onto the given Adafruit_GFX surface.
void render_dashboard(Adafruit_GFX &gfx, int16_t w, int16_t h,
                       float temp, uint32_t battery_mv, bool low_battery,
                       time_t now, const struct tm *nowtm,
                       const DisplayStats &stats);

// Individual zone renderers (called by render_dashboard, exposed for testing).
// Returns where the text ends.
int16_t render_temperature(Adafruit_GFX &gfx, const Layout &L,
                            float temp, const DisplayStats &stats);

void render_sparkline(Adafruit_GFX &gfx, const Rect &zone,
                       const DisplayStats &stats, time_t now);

void render_monthly_chart(Adafruit_GFX &gfx, const Rect &zone,
                           const DisplayStats &stats, time_t now);

// `reserve`: width to keep free after the battery voltage. Returns where it starts.
// `date_first`: where date and time do not both fit, keep the date and the year, before the voltage.
int16_t render_info(Adafruit_GFX &gfx, int16_t x, int16_t y, int16_t w,
                     uint32_t battery_mv, bool low_battery,
                     const struct tm *nowtm, int16_t reserve = 0, bool date_first = false);

void render_footer(Adafruit_GFX &gfx, const Rect &zone,
                    time_t now, const DisplayStats &stats);

// The dashboard with "EMPTY" in place of the temperature: the last screen before
// the board switches itself off.
void render_empty_battery(Adafruit_GFX &gfx, int16_t w, int16_t h,
                           uint32_t battery_mv, time_t now,
                           const DisplayStats &stats);

// White but for one line at the bottom: the panel's state for storage.
void render_switched_off(Adafruit_GFX &gfx, int16_t w, int16_t h, time_t now);
