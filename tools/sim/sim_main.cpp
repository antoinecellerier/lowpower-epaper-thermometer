// Display simulator — renders using the same DisplayRenderer.cpp code
// as the device, outputs PNG files via Pillow conversion.
//
// Usage (from project root):
//   ./tools/sim/render_display                  # all sizes
//   ./tools/sim/render_display 920x680          # specific size
//   ./tools/sim/render_display 296x128 200x200  # multiple
//   ./tools/sim/render_display --check          # nothing over the heater sign or under the target's value
//   ./tools/sim/render_display --digest         # a hash of each image, at a fixed time

#include <vector> // ahead of the Arduino macros
#include "Adafruit_GFX.h"
#include "DisplayRenderer.h"
#include "Sensor.hpp"   // TEMP_NO_PREVIOUS
#include "HistoryStore.h"   // HistoryStoreFault, for the "! NOARCH" scenario
#include "MockData.h"
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>

// Display configurations matching the supported hardware
static const struct { const char *name; int16_t w, h; } displays[] = {
  {"296x128", 296, 128},   // 2.9" landscape (USE_290_I6FD)
  {"212x104", 212, 104},   // 2.13" landscape (USE_213_M21)
  {"200x200", 200, 200},   // 1.54" square (USE_154_*)
  {"920x680", 920, 680},   // 5.76" (USE_576_T81, rotation 0)
};

// Save GFXcanvas16 buffer as PPM (P6 binary, RGB). A 16-bit color canvas lets
// the tri-color panels' red (EPD_RED == 0xF800) show up distinctly — matching
// the real hardware instead of collapsing to black like the old 1-bit canvas.
static void save_ppm(const char *path, GFXcanvas16 &canvas)
{
  int16_t w = canvas.width();
  int16_t h = canvas.height();
  uint16_t *buf = canvas.getBuffer();

  FILE *f = fopen(path, "wb");
  if (!f) { fprintf(stderr, "Cannot write %s\n", path); return; }
  fprintf(f, "P6\n%d %d\n255\n", w, h);

  for (int i = 0; i < w * h; i++)
  {
    uint16_t c = buf[i];
    uint8_t rgb[3];
    // The renderer only emits black/white/red; map those crisply and fall back
    // to a generic RGB565->RGB888 expansion for anything unexpected.
    if (c == 0x0000)      { rgb[0] = rgb[1] = rgb[2] = 0; }
    else if (c == 0xFFFF) { rgb[0] = rgb[1] = rgb[2] = 255; }
    else if (c == 0xF800) { rgb[0] = 255; rgb[1] = 0; rgb[2] = 0; }
    else {
      rgb[0] = ((c >> 11) & 0x1F) << 3;
      rgb[1] = ((c >> 5) & 0x3F) << 2;
      rgb[2] = (c & 0x1F) << 3;
    }
    fwrite(rgb, 1, 3, f);
  }
  fclose(f);
}

static bool digest = false;

// FNV-1a over the pixels.
static void print_digest(const char *size_name, const char *suffix, GFXcanvas16 &canvas)
{
  uint64_t hash = 14695981039346656037u;
  for (int i = 0; i < canvas.width() * canvas.height(); i++)
    hash = (hash ^ canvas.getBuffer()[i]) * 1099511628211u;
  printf("%s%s %016llx\n", size_name, suffix, (unsigned long long)hash);
}

static void save_and_convert(const char *size_name, const char *suffix,
                              GFXcanvas16 &canvas)
{
  if (digest)
    return print_digest(size_name, suffix, canvas);

  char ppm[256], png[256], cmd[1024];
  snprintf(ppm, sizeof(ppm), "tools/mock_%s%s.ppm", size_name, suffix);
  snprintf(png, sizeof(png), "tools/mock_%s%s.png", size_name, suffix);

  save_ppm(ppm, canvas);

  // ImageMagick reads PPM natively — simpler and more portable than depending
  // on a Python Pillow install (which may be shadowed by a non-system python3).
  snprintf(cmd, sizeof(cmd), "convert '%s' '%s' && rm -f '%s'", ppm, png, ppm);
  system(cmd);

  printf("  %s\n", png);
}

// Any mix of badges the firmware can raise, the heating fault itself unchanged.
static void random_badges(DisplayStats &s, time_t now)
{
  auto one_in = [](int n) { return rand() % n == 0; };
  s.power_efficient = one_in(2);
  s.experiment_arm = one_in(4) ? 2 : 0;
  s.dummy_sensor = one_in(3);
  s.mock_data = one_in(3);
  s.ppk2_instrumented = one_in(3);
  s.resync_overridden = one_in(3);
  s.refresh_overridden = one_in(3);
  s.lut_overridden = one_in(3);
  s.usb_window = one_in(3);
  s.archive_fault = one_in(2) ? 1 + rand() % 3 : 0;
  s.archive_flash_format = 7;
  s.wifi_ok = !one_in(3);
  s.ntp_synced = !one_in(3);
  s.sensor_ok = !one_in(3);
  s.heat.radio_fault = one_in(3);
  s.heat.duty_limited = one_in(3);
  s.heat.no_log = one_in(2);
  if (one_in(2))
  {
    s.resync_fail_count = 1 + rand() % 30;
    s.last_sync_time = now - rand() % 60 * 86400;
  }
  static const int16_t ppm[] = {-5268, -5102, -5390, -5241};
  static const uint16_t win[] = {21 * 1440, 1440, 1440, 1440};
  if (one_in(2))
  {
    s.clock_drift_ms = (one_in(2) ? 1 : -1) * (60000 + rand() % 9000000);
    s.drift_window_s = rand() % 30 * 86400;
    s.drift_ppm_hist = ppm;
    s.drift_win_min = win;
    s.drift_ppm_count = rand() % 5;
  }
  if (one_in(2))
  {
    s.lp_error_count = s.lp_wake_count / 2;
    s.last_lp_op = 2;
    s.last_lp_error = 0x107;
  }
  if (one_in(2))
  {
    s.crash_count = 1 + rand() % 20;
    s.crash_boot_count = rand() % 9999;
    s.crash_stage = rand() % 11;
    s.crash_time = (uint32_t)(now - rand() % 90 * 86400);
    s.crash_pc = 0x42008a3c;
    snprintf(s.crash_reason, sizeof(s.crash_reason), "BROWNOU");
    snprintf(s.crash_task, sizeof(s.crash_task), "ipc0");
    snprintf(s.crash_elf_sha, sizeof(s.crash_elf_sha), "ab12cd34");
  }
}

// No badge may reach the heater sign, whatever is wrong at once.
static int check_badges(time_t now, const DisplayStats &stats)
{
  static const struct { int16_t w, h, x, y, sw, sh; } signs[] = {
    {920, 680, 0, 28, 100, 94}, // moves with the digits: found below
    {200, 200, 100, 172, 39, 15}, {296, 128, 85, 92, 39, 15}, {212, 104, 53, 70, 39, 15},
  };
  static HeatChart chart;
  struct tm nowtm;
  localtime_r(&now, &nowtm);
  int failed = 0;
  for (const auto &z : signs)
    for (float temp : {22.3f, 11.1f, -18.8f})
    {
      GFXcanvas16 want(z.w, z.h), got(z.w, z.h);
      DisplayStats s = stats;
      mock_fill_heat(now, &chart, &s.heat);
      s.heat.percent = 45;
      s.heat.no_heat = true;
      s.heat.sign = HEAT_SIGN_FAULT;
      want.fillScreen(0xFFFF);
      render_dashboard(want, z.w, z.h, temp, 3842, false, now, &nowtm, s);
      int x0 = z.x;
      for (int x = z.w - 1; !x0 && x > 0; x--)
        for (int y = z.y; y < z.y + z.sh; y++)
          if (want.getPixel(x, y) == 0)
            x0 = x - z.sw + 1;
      // The box must hold the whole sign and nothing else, or this checks nothing.
      int ink = 0, around = 0;
      for (int y = z.y - 1; y <= z.y + z.sh; y++)
        for (int x = x0 - 1; x <= x0 + z.sw; x++)
        {
          const bool inside = x >= x0 && x < x0 + z.sw && y >= z.y && y < z.y + z.sh;
          (inside ? ink : around) += want.getPixel(x, y) == 0;
        }

      int covered = 0;
      for (int n = 0; n < 1000; n++)
      {
        DisplayStats mix = s;
        random_badges(mix, now);
        got.fillScreen(0xFFFF);
        render_dashboard(got, z.w, z.h, temp, 3842, rand() % 2 == 0, now, &nowtm, mix);
        bool same = true;
        for (int y = z.y; y < z.y + z.sh; y++)
          for (int x = x0; x < x0 + z.sw; x++)
            same = same && got.getPixel(x, y) == want.getPixel(x, y);
        covered += !same;
      }
      const bool ok = covered == 0 && around == 0 && ink > 100;
      printf("%s %dx%d at %.1f C: badges reach the heater sign in %d of 1000 mixes (x %d, ink %d, around it %d)\n",
             ok ? "ok  " : "FAIL", z.w, z.h, temp, covered, x0, ink, around);
      failed += !ok;
    }
  return failed;
}

// Every condition the panel warns about has to show without red: most have none.
static int check_low_battery(time_t now, const DisplayStats &stats)
{
  struct tm nowtm;
  localtime_r(&now, &nowtm);
  DisplayStats s = stats;
  s.dummy_sensor = s.mock_data = false;
  s.power_efficient = true;
  int failed = 0;
  for (const auto &cfg : displays)
  {
    GFXcanvas16 fine(cfg.w, cfg.h), low(cfg.w, cfg.h);
    fine.fillScreen(0xFFFF);
    low.fillScreen(0xFFFF);
    render_dashboard(fine, cfg.w, cfg.h, 22.3f, 3540, false, now, &nowtm, s);
    render_dashboard(low, cfg.w, cfg.h, 22.3f, 3540, true, now, &nowtm, s);
    int differ = 0;
    for (int y = 0; y < cfg.h; y++)
      for (int x = 0; x < cfg.w; x++)
        differ += (fine.getPixel(x, y) == 0xFFFF) != (low.getPixel(x, y) == 0xFFFF);
    const bool ok = differ > 50;
    printf("%s %s: low battery changes %d pixels in black and white\n", ok ? "ok  " : "FAIL", cfg.name, differ);
    failed += !ok;
  }
  return failed;
}

// A panel is stored switched off, so it must stay white but for the line at the bottom.
static int check_switched_off(time_t now)
{
  int failed = 0;
  for (const auto &cfg : displays)
  {
    GFXcanvas16 canvas(cfg.w, cfg.h);
    canvas.fillScreen(0xFFFF);
    render_switched_off(canvas, cfg.w, cfg.h, now);
    int ink = 0, above = 0;
    for (int y = 0; y < cfg.h; y++)
      for (int x = 0; x < cfg.w; x++)
        if (canvas.getPixel(x, y) != 0xFFFF)
        {
          ink++;
          above += y < cfg.h - 40;
        }
    const bool ok = ink > 100 && above == 0 && ink * 20 < cfg.w * cfg.h;
    printf("%s %s: switched off leaves %.1f%% white\n", ok ? "ok  " : "FAIL", cfg.name,
           100.0 - 100.0 * ink / (cfg.w * cfg.h));
    failed += !ok;
  }
  return failed;
}

// Remembers the pixels of the 24 h curve and its dot, and whether the target's value
// covers any: the only filled rectangle in that chart.
struct CurveProbe : GFXcanvas16 {
  Rect zone;
  std::vector<bool> curve;
  bool recording = false;
  int tags = 0, covered = 0, outside = 0;
  Rect tag = {};

  CurveProbe(int16_t w, int16_t h) : GFXcanvas16(w, h), zone(compute_layout(w, h).spark), curve(w * h) {}
  void drawPixel(int16_t x, int16_t y, uint16_t color) override
  {
    if (recording && x >= 0 && y >= 0 && x < width() && y < height())
      curve[y * width() + x] = true;
    GFXcanvas16::drawPixel(x, y, color);
  }
  void drawLine(int16_t x0, int16_t y0, int16_t x1, int16_t y1, uint16_t color) override
  {
    recording = true;
    writeLine(x0, y0, x1, y1, color); // not the base, whose straight lines skip drawPixel
    recording = false;
  }
  void drawFastVLine(int16_t x, int16_t y, int16_t h, uint16_t color) override
  {
    recording = true; // the dot; also the strip, which the value must not cover either
    for (int16_t i = 0; i < h; i++)
      drawPixel(x, y + i, color);
    recording = false;
  }
  void fillRect(int16_t x, int16_t y, int16_t w, int16_t h, uint16_t color) override
  {
    if (y >= zone.y && y < zone.y + zone.h && x >= zone.x)
    {
      tags++;
      tag = {x, y, w, h};
      outside += x + w > zone.x + zone.w || y <= zone.y || y + h > zone.y + zone.h;
      for (int16_t j = max(0, y - 1); j < min((int)height(), y + h + 1); j++)
        for (int16_t i = max(0, x - 1); i < min((int)width(), x + w + 1); i++)
          covered += curve[j * width() + i];
    }
    for (int16_t j = 0; j < h; j++)
      GFXcanvas16::drawFastHLine(x, y + j, w, color);
  }
};

// The target's value never covers the curve, at any time of a day in a model room:
// comfort from 11:00 to 22:00, else 14 C, and `noise` on the readings.
static int check_target_value(const DisplayStats &stats)
{
  static TempReading history[TEMP_HISTORY_SIZE];
  static HeatChart chart;
  int failed = 0;
  for (const auto &cfg : displays)
  {
    int frames = 0, covered = 0, wrong = 0;
    for (float noise : {0.0f, 0.1f, 0.4f})
      for (float comfort : {16.0f, 17.5f, 19.0f, 21.0f})
        for (int minute = 0; minute < 1440; minute += 20)
        {
          const time_t now = 1797807600 + minute * 60; // 2026-12-20 23:00 UTC
          DisplayStats s = stats;
          mock_fill_heat(now, &chart, &s.heat);
          float room = 15, share = 0;
          int n = 0, last = INT_MIN;
          for (int k = 1 - 3 * 1440; k <= 0; k++)
          {
            const int of_day = (minute + k + 3 * 1440) % 1440;
            const float target = of_day >= 11 * 60 && of_day < 22 * 60 ? comfort : 14;
            if (of_day % 15 == 0)
              share = fmaxf(0, fminf(1, (target - room) * 1.5f + (room - 9) / 36));
            const bool on = of_day % 15 < share * 15;
            room += (on ? 1.2f / 60 : 0) - (room - 9) / 30 / 60;
            if (k > -HEAT_CHART_MINUTES)
            {
              chart.target_x10[k + HEAT_CHART_MINUTES - 1] = lroundf(target * 10);
              chart.on[k + HEAT_CHART_MINUTES - 1] = on;
            }
            s.heat.target_c = target;
            const int reading = lroundf((room + noise * (rand() % 201 - 100) / 100) * 10);
            if (k > -1500 && k % 5 == 0 && reading != last && n < TEMP_HISTORY_SIZE)
              history[n++] = {(uint32_t)(now + k * 60), (int16_t)(last = reading)};
          }
          s.temp_history = history;
          s.history_count = n;
          CurveProbe canvas(cfg.w, cfg.h);
          canvas.fillScreen(0xFFFF);
          struct tm t;
          localtime_r(&now, &t);
          render_dashboard(canvas, cfg.w, cfg.h, last / 10.0f, 3842, false, now, &t, s);
          frames++;
          covered += canvas.covered > 0;
          wrong += canvas.tags != 1 || canvas.outside;
        }
    const bool ok = !covered && !wrong;
    printf("%s %s: the target's value covers the curve in %d of %d frames, is missing or out of place in %d\n",
           ok ? "ok  " : "FAIL", cfg.name, covered, frames, wrong);
    failed += !ok;
  }
  return failed;
}

// Combinations the named scenarios leave out: any badges, battery, reading and clock,
// with and without heating.
static void digest_mixes(const char *size_name, int16_t w, int16_t h, time_t now, const DisplayStats &stats)
{
  auto one_in = [](int n) { return rand() % n == 0; };
  static HeatChart chart;
  GFXcanvas16 canvas(w, h);
  for (int n = 0; n < 300; n++)
  {
    DisplayStats s = stats;
    const bool reading = !one_in(5);
    const time_t at = one_in(5) ? 1000 : now; // the clock was never set
    if (!one_in(4))
      mock_fill_heat(now, &chart, &s.heat);
    if (one_in(2))
      random_badges(s, now);
    s.heat.no_heat = one_in(5);
    s.heat.percent = one_in(5) ? 0 : rand() % 101;
    s.heat.target_c = 5 + rand() % 250 / 10.0f;
    const HeatSign signs[] = {HEAT_SIGN_NONE, HEAT_SIGN_WAITING, HEAT_SIGN_ON};
    s.heat.sign = signs[rand() % 3];
    if (heat_sign_fault(s.heat, reading, at != now)) // the mock's schedule has hours
      s.heat.sign = HEAT_SIGN_FAULT;
    struct tm t;
    localtime_r(&at, &t);
    canvas.fillScreen(0xFFFF);
    render_dashboard(canvas, w, h, reading ? -20 + rand() % 600 / 10.0f : TEMP_NO_PREVIOUS,
                      2900 + rand() % 1300, one_in(3), at, &t, s);
    char suffix[16];
    snprintf(suffix, sizeof(suffix), "_mix%d", n);
    print_digest(size_name, suffix, canvas);
  }
}

int main(int argc, char **argv)
{
  time_t now = time(NULL);
  if (argc > 1 && strcmp(argv[1], "--digest") == 0)
  {
    digest = true;
    now = 1797792720; // 2026-12-20 18:52 UTC
    setenv("TZ", "CET-1CEST,M3.5.0,M10.5.0/3", 1);
    tzset();
    argc = 1;
  }
  bool filter = (argc > 1);

  // Shared mock data buffers
  TempReading mock_history[TEMP_HISTORY_SIZE];
  static HourlyEntry mock_hourly[HOURLY_HISTORY_SIZE]; // static: 4320 bytes, avoid stack overflow
  DisplayStats stats = mock_make_stats(now, mock_history, mock_hourly);

  if (argc > 1 && strcmp(argv[1], "--check") == 0)
    return check_badges(now, stats) + check_low_battery(now, stats) + check_switched_off(now) + check_target_value(stats) ? 1 : 0;

  // Noisy variant: exercises smart eviction (TempHistory.h) with more
  // delta-triggered readings than the buffer holds
  TempReading noisy_history[TEMP_HISTORY_SIZE];
  DisplayStats noisy_stats = stats;
  mock_fill_sparkline_noisy(now, noisy_history, &noisy_stats.history_count);
  noisy_stats.temp_history = noisy_history;

  struct tm nowtm;
  localtime_r(&now, &nowtm);

  int num_displays = sizeof(displays) / sizeof(displays[0]);
  for (int d = 0; d < num_displays; d++)
  {
    auto &cfg = displays[d];

    if (filter)
    {
      bool found = false;
      for (int i = 1; i < argc; i++)
        if (strcmp(argv[i], cfg.name) == 0) { found = true; break; }
      if (!found) continue;
    }

    if (digest)
      digest_mixes(cfg.name, cfg.w, cfg.h, now, stats);

    GFXcanvas16 canvas(cfg.w, cfg.h);
    canvas.fillScreen(0xFFFF); // white

    // Scenario 1: Normal dashboard
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, stats);
    save_and_convert(cfg.name, "", canvas);

    // Scenario 1b: Hot temperature (>=30C renders red on tri-color panels)
    canvas.fillScreen(0xFFFF);
    render_dashboard(canvas, cfg.w, cfg.h,
                      31.5f, 3842, false,
                      now, &nowtm, stats);
    save_and_convert(cfg.name, "_hot", canvas);

    // Scenario 1c: Noisy 24h history (smart eviction keeps full-width span)
    canvas.fillScreen(0xFFFF);
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, noisy_stats);
    save_and_convert(cfg.name, "_noisy", canvas);

    // Scenario 2: Low battery warning (badge, and a red icon where there is red)
    canvas.fillScreen(0xFFFF);
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3150, true,
                      now, &nowtm, stats);
    save_and_convert(cfg.name, "_lowbat", canvas);

    // Scenario 3: WiFi failure + sensor error
    canvas.fillScreen(0xFFFF);
    DisplayStats err_stats = stats;
    err_stats.wifi_ok = false;
    err_stats.ntp_synced = false;
    err_stats.sensor_ok = false;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, err_stats);
    save_and_convert(cfg.name, "_nowifi", canvas);

    // Scenario 4: WiFi connected but NTP failed
    canvas.fillScreen(0xFFFF);
    err_stats.wifi_ok = true;
    err_stats.ntp_synced = false;
    err_stats.sensor_ok = true;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, err_stats);
    save_and_convert(cfg.name, "_nontp", canvas);

    // Scenario 4b: first screens, with no history yet and with no clock
    TempReading first = stats.temp_history[stats.history_count - 1];
    first.timestamp = now;
    DisplayStats first_stats = stats;
    first_stats.boot_count = first_stats.display_refresh_count = 1;
    first_stats.lp_wake_count = 0;
    first_stats.first_boot_time = first_stats.last_sync_time = now;
    first_stats.temp_history = &first;
    first_stats.history_count = 1;
    first_stats.hourly_count = 0;
    canvas.fillScreen(0xFFFF);
    render_dashboard(canvas, cfg.w, cfg.h, 20.6f, 4120, false, now, &nowtm, first_stats);
    save_and_convert(cfg.name, "_first", canvas);

    const time_t unset = 12;
    struct tm unset_tm;
    localtime_r(&unset, &unset_tm);
    first_stats.first_boot_time = unset;
    first_stats.last_sync_time = 0;
    first_stats.wifi_ok = first_stats.ntp_synced = false;
    first_stats.history_count = 0;
    first_stats.has_current_hour = false;
    canvas.fillScreen(0xFFFF);
    render_dashboard(canvas, cfg.w, cfg.h, 20.6f, 4120, false, unset, &unset_tm, first_stats);
    save_and_convert(cfg.name, "_noclock", canvas);

    // Scenario 5: Empty battery shutdown screen
    canvas.fillScreen(0xFFFF);
    render_empty_battery(canvas, cfg.w, cfg.h,
                          2950, now, stats);
    save_and_convert(cfg.name, "_empty", canvas);
    canvas.fillScreen(0xFFFF);
    DisplayStats empty_heat = stats;
    static HeatChart empty_chart;
    mock_fill_heat(now, &empty_chart, &empty_heat.heat);
    render_empty_battery(canvas, cfg.w, cfg.h, 3496, now, empty_heat);
    save_and_convert(cfg.name, "_empty-heat", canvas);

    // Drawn on the second try, after a reset wiped the counters
    canvas.fillScreen(0xFFFF);
    DisplayStats empty_retry = stats;
    empty_retry.first_boot_time = 0;
    empty_retry.ntp_synced = false;
    empty_retry.boot_count = 1;
    empty_retry.display_refresh_count = 0;
    empty_retry.lp_wake_count = 0;
    render_empty_battery(canvas, cfg.w, cfg.h, 3496, now, empty_retry);
    save_and_convert(cfg.name, "_empty-retry", canvas);

    // Scenario 5b: switched off with the button
    canvas.fillScreen(0xFFFF);
    render_switched_off(canvas, cfg.w, cfg.h, now);
    save_and_convert(cfg.name, "_off", canvas);

    // Scenario 6: Crash forensics indicator + uN footer field
    canvas.fillScreen(0xFFFF);
    DisplayStats crash_stats = stats;
    crash_stats.ulp_reinit_count = 3;
    crash_stats.crash_count = 2;
    snprintf(crash_stats.crash_reason, sizeof(crash_stats.crash_reason), "PANIC");
    crash_stats.crash_stage = STAGE_RENDER;
    crash_stats.crash_boot_count = 273;
    crash_stats.crash_time = (uint32_t)(now - 3 * 3600);
    crash_stats.crash_pc = 0x42008a3c;
    snprintf(crash_stats.crash_task, sizeof(crash_stats.crash_task), "main");
    snprintf(crash_stats.crash_elf_sha, sizeof(crash_stats.crash_elf_sha), "ab12cd34");
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, crash_stats);
    save_and_convert(cfg.name, "_crash", canvas);

    // Scenario 7: clock drift badge, as seen on the ESP32-E 2026-07-25 —
    // -9559s accrued over 21d because the day-7 and day-14 resyncs failed.
    canvas.fillScreen(0xFFFF);
    // One long post-boot window, then three at the 1-day interval floor.
    static const int16_t drift_ppm[] = {-5268, -5102, -5390, -5241};
    static const uint16_t drift_win[] = {21 * 1440, 1440, 1440, 1440};
    DisplayStats drift_stats = stats;
    drift_stats.dummy_sensor = false;
    drift_stats.mock_data = false;
    drift_stats.power_efficient = true;
    drift_stats.clock_drift_ms = -9559000;
    drift_stats.drift_window_s = 21 * 86400;
    drift_stats.last_sync_time = now - 60;
    drift_stats.drift_ppm_hist = drift_ppm;
    drift_stats.drift_win_min = drift_win;
    drift_stats.drift_ppm_count = 4;
    drift_stats.drift_comp_ppm = -5250;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, drift_stats);
    save_and_convert(cfg.name, "_drift", canvas);

    // Scenario 7b: a pinned-cadence bench arm. Worst case for the status line,
    // which is why it is built on the drift scenario rather than a clean one:
    // on the 200x200 the lab badge, the drift badge, its ppm summary and the
    // repeated hash all compete for three lines. The lab badge must survive —
    // it is the only thing saying the refresh cadence is not field behaviour.
    canvas.fillScreen(0xFFFF);
    DisplayStats exp_stats = drift_stats;
    exp_stats.experiment_arm = 2;
    exp_stats.power_efficient = false;   // a resync override always forces this
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, exp_stats);
    save_and_convert(cfg.name, "_exp", canvas);

    // Scenario 7c: a PPK2-instrumented build. Same worst-case status line as
    // 7b and for the same reason, but this badge answers a different question:
    // not "is the cadence field behaviour" but "is this build's own
    // instrumentation on the trace". It is, and it costs an ungated ~40ms
    // selftest per boot plus a 3x50ms preamble on archive flushes, so any
    // charge figure harvested from such a build reads high. A photo of the
    // panel has to be enough to disqualify the number.
    canvas.fillScreen(0xFFFF);
    DisplayStats ppk2_stats = drift_stats;
    ppk2_stats.ppk2_instrumented = true;
    ppk2_stats.power_efficient = false;   // PPK2_DEBUG always forces this
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, ppk2_stats);
    save_and_convert(cfg.name, "_ppk2", canvas);

    // Scenario 7d: every lab flag at once, on the drift base. Not a build
    // anyone would flash — it is the width test. The lab token can never be
    // dropped to the overflow marker, so it is the one thing that can push the
    // rest of the status line off a 200x200, and adding flags to it is exactly
    // what makes that possible. If this renders, no realistic combination bites.
    canvas.fillScreen(0xFFFF);
    DisplayStats labmax_stats = drift_stats;
    labmax_stats.power_efficient = false;
    labmax_stats.ppk2_instrumented = true;
    labmax_stats.resync_overridden = true;
    labmax_stats.lut_overridden = true;
    labmax_stats.refresh_overridden = true;
    labmax_stats.dummy_sensor = true;
    labmax_stats.mock_data = true;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, labmax_stats);
    save_and_convert(cfg.name, "_labmax", canvas);

    // Scenario 8: resync failing right now — two attempts lost in a row, so
    // the clock has been free-running since it was last set 14d ago.
    canvas.fillScreen(0xFFFF);
    DisplayStats nosync_stats = drift_stats;
    nosync_stats.clock_drift_ms = 0;
    nosync_stats.drift_window_s = 0;
    nosync_stats.resync_fail_count = 2;
    nosync_stats.last_sync_time = now - 14 * 86400;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, nosync_stats);
    save_and_convert(cfg.name, "_nosync", canvas);

    // Scenario 9: the archive stopped recording — what a device looks like
    // after being flashed with a firmware that speaks a different on-flash
    // format. Everything else works, so this badge is the only sign that
    // history is being lost; render it in an otherwise clean field build to
    // confirm it survives on the narrowest panel.
    canvas.fillScreen(0xFFFF);
    DisplayStats noarch_stats = stats;
    noarch_stats.dummy_sensor = false;
    noarch_stats.mock_data = false;
    noarch_stats.power_efficient = true;
    noarch_stats.archive_fault = HS_FAULT_FOREIGN_FORMAT;
    noarch_stats.archive_flash_format = 3;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, noarch_stats);
    save_and_convert(cfg.name, "_noarch", canvas);

    // Scenario 10: the sensor read was rejected as implausible — a loose ground
    // or an unpowered device. The point of the variant is that NO number is
    // drawn: a plausible-looking value for a rejected read is the failure the
    // gate exists to prevent, so confirm the gap plus "! SENSOR" reads as a
    // fault at every panel size rather than as a rendering glitch.
    canvas.fillScreen(0xFFFF);
    DisplayStats nosensor_stats = stats;
    nosensor_stats.dummy_sensor = false;
    nosensor_stats.mock_data = false;
    nosensor_stats.power_efficient = true;
    nosensor_stats.sensor_ok = false;
    render_dashboard(canvas, cfg.w, cfg.h,
                      TEMP_NO_PREVIOUS, 3842, false,
                      now, &nowtm, nosensor_stats);
    save_and_convert(cfg.name, "_nosensor", canvas);

    // Scenario 11: parked awake for a USB host, so the port stays enumerated
    // for a reflash. An otherwise clean field build, USB-powered: the badge is
    // the only thing saying the board is burning milliamps and that its own CPU
    // is warming the sensor, so check it survives on the narrowest panel.
    canvas.fillScreen(0xFFFF);
    DisplayStats usb_stats = stats;
    usb_stats.dummy_sensor = false;
    usb_stats.mock_data = false;
    usb_stats.power_efficient = true;
    usb_stats.usb_window = true;
    usb_stats.wake_cause = 3;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 4180, false,
                      now, &nowtm, usb_stats);
    save_and_convert(cfg.name, "_usb", canvas);

    // 121 days on one battery, with the counters of a panel photographed 2026-12-22:
    // the footer leaves out what does not fit.
    canvas.fillScreen(0xFFFF);
    DisplayStats long_stats = stats;
    long_stats.dummy_sensor = false;
    long_stats.mock_data = false;
    long_stats.power_efficient = true;
    long_stats.boot_count = 6434;
    long_stats.display_refresh_count = 5225;
    long_stats.lp_wake_count = 174271;
    long_stats.first_boot_time = now - 121 * 86400;
    long_stats.last_sync_time = now - 13 * 86400;
    render_dashboard(canvas, cfg.w, cfg.h,
                      19.4f, 3626, false,
                      now, &nowtm, long_stats);
    save_and_convert(cfg.name, "_longrun", canvas);

    // Scenario 12: heater control (docs/heater-display-design.md). The sign is
    // set by hand, as what the mock day gives depends on the hour.
    canvas.fillScreen(0xFFFF);
    static HeatChart heat_chart;
    DisplayStats heat_stats = stats;
    heat_stats.dummy_sensor = false;
    heat_stats.mock_data = false;
    heat_stats.power_efficient = true;
    mock_fill_heat(now, &heat_chart, &heat_stats.heat);
    heat_stats.heat.percent = 45;
    heat_stats.heat.sign = HEAT_SIGN_ON;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, heat_stats);
    save_and_convert(cfg.name, "_heat", canvas);

    // A room held at its target, so the curve runs along the dashed line at the end.
    canvas.fillScreen(0xFFFF);
    static HeatChart held_chart;
    held_chart = heat_chart;
    for (int i = 22 * 60; i < HEAT_CHART_MINUTES; i++)
      held_chart.target_x10[i] = 205;
    DisplayStats held_stats = heat_stats;
    held_stats.heat.chart = &held_chart;
    held_stats.heat.target_c = 20.5f;
    held_stats.heat.sign = HEAT_SIGN_WAITING;
    render_dashboard(canvas, cfg.w, cfg.h,
                      20.6f, 3842, false,
                      now, &nowtm, held_stats);
    save_and_convert(cfg.name, "_heathold", canvas);

    canvas.fillScreen(0xFFFF);
    heat_stats.heat.sign = HEAT_SIGN_WAITING;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, heat_stats);
    save_and_convert(cfg.name, "_heatwait", canvas);

    // No heat planned: no sign at all.
    canvas.fillScreen(0xFFFF);
    heat_stats.heat.percent = 0;
    heat_stats.heat.sign = HEAT_SIGN_NONE;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, heat_stats);
    save_and_convert(cfg.name, "_heatoff", canvas);

    // Scenario 12b: targets far above and far below the room, which run along
    // the edges, and a log that only goes back 8 hours.
    canvas.fillScreen(0xFFFF);
    static HeatChart far_chart;
    far_chart = heat_chart;
    for (int i = 0; i < HEAT_CHART_MINUTES; i++)
    {
      const bool known = i >= HEAT_CHART_MINUTES - 8 * 60;
      far_chart.target_x10[i] = !known ? HEAT_NO_TARGET : i < HEAT_CHART_MINUTES - 2 * 60 ? 140 : 280;
      far_chart.on[i] = known && far_chart.on[i];
    }
    memset(far_chart.day, HEAT_NO_DAY, HEAT_CHART_DAYS - 1);
    DisplayStats far_stats = heat_stats;
    far_stats.heat.chart = &far_chart;
    far_stats.heat.target_c = 28.0f;
    far_stats.heat.percent = 100;
    far_stats.heat.sign = HEAT_SIGN_ON;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, far_stats);
    save_and_convert(cfg.name, "_heatfar", canvas);

    // Scenario 12c: the sensor failed, so the heat is off and should not be.
    canvas.fillScreen(0xFFFF);
    heat_stats.sensor_ok = false;
    heat_stats.heat.sign = HEAT_SIGN_FAULT; // until the last scenario
    render_dashboard(canvas, cfg.w, cfg.h,
                      TEMP_NO_PREVIOUS, 3842, false,
                      now, &nowtm, heat_stats);
    save_and_convert(cfg.name, "_heatnosensor", canvas);
    heat_stats.sensor_ok = true;

    // Scenario 12d: the radio stopped answering and the room gave up on its
    // target, on a debug build: the widest these badges get, and they must stop
    // short of the sign. "-18.8" is the widest reading.
    canvas.fillScreen(0xFFFF);
    heat_stats.power_efficient = false;
    heat_stats.heat.radio_fault = true;
    heat_stats.heat.no_heat = true;
    heat_stats.heat.no_log = true;
    heat_stats.heat.percent = 100;
    render_dashboard(canvas, cfg.w, cfg.h,
                      -18.8f, 3842, false,
                      now, &nowtm, heat_stats);
    save_and_convert(cfg.name, "_norf", canvas);

    // Scenario 12e: the hourly airtime is used up.
    canvas.fillScreen(0xFFFF);
    heat_stats.power_efficient = true;
    heat_stats.heat.radio_fault = false;
    heat_stats.heat.no_heat = false;
    heat_stats.heat.no_log = false;
    heat_stats.heat.duty_limited = true;
    heat_stats.heat.percent = 0;
    render_dashboard(canvas, cfg.w, cfg.h,
                      22.3f, 3842, false,
                      now, &nowtm, heat_stats);
    save_and_convert(cfg.name, "_rflim", canvas);
  }

  return 0;
}
