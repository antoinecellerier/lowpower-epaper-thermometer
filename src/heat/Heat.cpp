// Device glue: the SPI bus, RTC memory and settings under the portable parts.
#include "Heat.h"
#ifdef USE_RADIO_SX1231

#include "app_common.h"
#include "AirtimeGuard.h"
#include "SPI.h"
#include "Sx1231.h"
#include "esp_attr.h"
#include <math.h>
#include <string.h>
#include "esp_rom_sys.h"
#include "esp_rtc_time.h"
#ifdef USE_HEATER_CONTROL
#include "HeatHistory.h"
#include "HeatLog.h"
#include "HeatLoop.h"
#include "RtcHistory.h" // time_is_plausible()
#include "esp_partition.h"
#include "git_hash.h"
#endif

RTC_NOINIT_ATTR static AirtimeLog s_airtime_log;
RTC_DATA_ATTR static uint8_t s_radio_result = 0; // RadioResult of the last contact

namespace {

// Attached only for as long as it is used. The panel driver owns the bus and may
// tear it down, which fails while a second device is registered on it.
class SpiRadioBus : public RadioBus
{
public:
  SpiRadioBus()
  {
    SPI.begin(RADIO_SCK, RADIO_MISO, RADIO_MOSI, -1);
    spi_device_interface_config_t cfg = {};
    cfg.clock_speed_hz = 1000000;
    cfg.mode = 0;
    cfg.spics_io_num = RADIO_NSS;
    cfg.queue_size = 1;
    _ok = spi_bus_add_device(SPI2_HOST, &cfg, &_dev) == ESP_OK;
  }
  ~SpiRadioBus()
  {
    if (!_ok)
      return;
    spi_bus_remove_device(_dev);
    // Removing the device releases the pin; keep the radio deselected while the
    // panel uses the bus, with or without the external pull-up.
    gpio_set_level((gpio_num_t)RADIO_NSS, 1);
    gpio_set_direction((gpio_num_t)RADIO_NSS, GPIO_MODE_OUTPUT);
  }
  SpiRadioBus(const SpiRadioBus &) = delete;
  SpiRadioBus &operator=(const SpiRadioBus &) = delete;

  bool transfer(const uint8_t *tx, uint8_t *rx, size_t n) override
  {
    if (!_ok || n > sizeof(_tx))
      return false;
    memcpy(_tx, tx, n);
    spi_transaction_t t = {};
    t.length = n * 8;
    t.tx_buffer = _tx;
    t.rx_buffer = rx ? _rx : nullptr;
    if (spi_device_polling_transmit(_dev, &t) != ESP_OK)
      return false;
    if (rx)
      memcpy(rx, _rx, n);
    return true;
  }
  int64_t now_us() override { return esp_timer_get_time(); }
  void wait_us(uint32_t us) override
  {
    const int64_t until = now_us() + us;
    // vTaskDelay(n) ends between n-1 and n ticks from now, so this never
    // overshoots; the rest is too short for the scheduler.
    const TickType_t ticks = pdMS_TO_TICKS(us / 1000);
    if (ticks > 1)
      vTaskDelay(ticks);
    const int64_t left = until - now_us();
    if (left > 0)
      esp_rom_delay_us((uint32_t)left);
  }
  int64_t clock_s() override { return (int64_t)(esp_rtc_get_time_us() / 1000000ULL); }

private:
  spi_device_handle_t _dev = nullptr;
  bool _ok = false;
  // The driver moves whole words.
  alignas(4) uint8_t _tx[64];
  alignas(4) uint8_t _rx[64];
};

} // namespace

void heat_radio_boot_guard()
{
  SpiRadioBus bus;
  AirtimeGuard airtime(s_airtime_log);
  Sx1231 radio(bus, airtime);
  const RadioResult r = radio.sleep();
  s_radio_result = (uint8_t)r;
  LOGI("Radio: boot guard: %s, version %02x", r == RadioResult::Ok ? "asleep" : radio_result_name(r),
       radio.version());
}

#ifdef USE_HEATER_CONTROL

RTC_NOINIT_ATTR static HeatControlState s_control;
RTC_DATA_ATTR static HeatLinkState s_link;
RTC_DATA_ATTR static int64_t s_sampled_s = 0;
RTC_DATA_ATTR static int64_t s_next_s = 0;
RTC_DATA_ATTR static HeatLogState s_log;
RTC_DATA_ATTR static HeatDayCache s_days;

class PartitionFlash : public LogFlash
{
public:
  PartitionFlash()
      : _part(esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "heatlog")) {}
  uint32_t size() override { return _part ? _part->size : 0; }
  bool read(uint32_t off, void *dst, size_t n) override
  {
    return _part && esp_partition_read(_part, off, dst, n) == ESP_OK;
  }
  bool write(uint32_t off, const void *src, size_t n) override
  {
    return _part && esp_partition_write(_part, off, src, n) == ESP_OK;
  }
  bool erase_sector(uint32_t off) override
  {
    return _part && esp_partition_erase_range(_part, off, HEAT_LOG_SECTOR) == ESP_OK;
  }

private:
  const esp_partition_t *_part;
};

struct HeatSettings {
  HeatSchedule schedule;
  X2dConfig link;
  PiConfig control;
};

static HeatSettings heat_settings()
{
  HeatSettings s;
  s.schedule = {HEAT_COMFORT_C, HEAT_ECO_C, HEAT_COMFORT_START, HEAT_COMFORT_END};
  s.link.address = {HEAT_X2D_HOUSE, HEAT_X2D_SRC};
  return s;
}

void heat_step(const HeatInputs &in)
{
  heat_state_check(s_control);
  heat_state_check(s_link);
  const HeatSettings settings = heat_settings();
  const HeatSchedule &schedule = settings.schedule;
  const HeatTargets targets = {heat_schedule_target(schedule, in.second_of_day), schedule.eco_c, HEAT_MAX_C,
                               fmaxf(schedule.comfort_c, schedule.eco_c)};
  SpiRadioBus bus;
  AirtimeGuard airtime(s_airtime_log);
  Sx1231 radio(bus, airtime);
  PiController controller(s_control.control, settings.control);
  X2dLink link(s_link.link, settings.link);

  const int64_t now_s = bus.clock_s();
  const int64_t start_us = bus.now_us();
  PartitionFlash flash;
  const HeatLogSettings logged = {schedule, HEAT_MAX_C, settings.control, SLEEP_INTERVAL_S,
                                  HEAT_X2D_HOUSE != HEAT_X2D_TEST_HOUSE, GIT_HASH};
  HeatRecorder recorder(flash, s_log, logged, {in.wall_ms, in.wake_cause, in.refreshes});
  const HeatStep step = heat_loop_step(now_s, {in.reading_ok, in.temp_c}, targets, controller, s_control, link,
                                       radio, &recorder);
  const int64_t change_s = now_s + heat_schedule_wait_s(schedule, in.second_of_day);
  s_next_s = step.next_s < change_s ? step.next_s : change_s;
  if (step.link.tried)
    s_radio_result = (uint8_t)step.link.result;

  LOGI("Heat: t=%lld %.2fC target %.1f %s %u%% integral %.3f%s next in %lld s", (long long)now_s,
       in.temp_c, targets.target_c, step.request.demand == HeatDemand::On ? "ON" : "off",
       step.request.percent, s_control.control.integral, step.request.no_heat ? " NOHEAT" : "",
       (long long)(s_next_s - now_s));
  if (step.link.tried)
    LOGI("Heat: sent %s: %s, tx%u, %u ms on air this hour, took %lld us", heat_order_name(step.link.order),
         radio_result_name(step.link.result), (unsigned)s_link.link.bursts,
         (unsigned)airtime.used_ms(now_s), (long long)(bus.now_us() - start_us));
  if (step.link.tried && step.link.result != RadioResult::Ok)
    LOGI("Heat: radio version reads %02x", radio.version());
  if (s_log.result)
    LOGI("Heat: the log did not take the last record: %u", s_log.result);
}

void heat_log_restart(uint8_t reset_reason, uint8_t crash_stage, uint32_t crash_address)
{
  uint8_t data[8] = {reset_reason, crash_stage, heat_state_check(s_control)};
  memcpy(data + 4, &crash_address, sizeof(crash_address));
  PartitionFlash flash;
  HeatLog(flash, s_log).restart((int64_t)(esp_rtc_get_time_us() / 1000000ULL), data);
}

void heat_wake_done()
{
  static int64_t started_us = 0; // a board parked on USB has many wakes in one boot
  const int64_t now_us = esp_timer_get_time();
  const int64_t tenths = (now_us - started_us + 50000) / 100000;
  s_log.awake = tenths > 255 ? 255 : (uint8_t)tenths;
  started_us = now_us;
}

void heat_log_sensor_id(uint8_t id) { s_log.sensor_id = id; }

void heat_shutdown()
{
  {
    PartitionFlash flash;
    HeatLog(flash, s_log).event((int64_t)(esp_rtc_get_time_us() / 1000000ULL), HeatEvent::Shutdown);
  }
  heat_state_check(s_link);
  SpiRadioBus bus;
  AirtimeGuard airtime(s_airtime_log);
  Sx1231 radio(bus, airtime);
  X2dLink link(s_link.link, heat_settings().link);
  const LinkReport r = heat_loop_stop(bus.clock_s(), link, radio);
  LOGI("Heat: shutdown: %s", r.tried ? radio_result_name(r.result) : "already off");
}

bool heat_sampling_stopped(uint32_t samples)
{
  const int64_t limit_s = 5 * SLEEP_INTERVAL_S > 60 ? 5 * SLEEP_INTERVAL_S : 60;
  const int64_t now_s = (int64_t)(esp_rtc_get_time_us() / 1000000ULL);
  const bool stopped = heat_samples_stopped(s_sampled_s, now_s, samples, limit_s);
  if (stopped)
    LOGI("Heat: the coprocessor has stopped sampling, its last reading is not used");
  return stopped;
}

uint64_t heat_limit_sleep_us(uint64_t sleep_us)
{
  const int64_t now_s = (int64_t)(esp_rtc_get_time_us() / 1000000ULL);
  // A second late rather than early: an early wake finds nothing due and costs
  // another one.
  int64_t wait_s = s_next_s - now_s + 1;
  if (wait_s < 1)
    wait_s = 1;
  const uint64_t wait_us = (uint64_t)wait_s * 1000000ULL;
  return wait_us < sleep_us ? wait_us : sleep_us;
}

#endif // USE_HEATER_CONTROL

void heat_fill_display(HeatDisplay *out, time_t now)
{
  *out = {};
  const RadioResult r = (RadioResult)s_radio_result;
  out->duty_limited = r == RadioResult::DutyLimit;
  out->radio_fault = r != RadioResult::Ok && !out->duty_limited;
#ifdef USE_HEATER_CONTROL
  // A screen may be drawn before the first step after a power-on.
  heat_state_check(s_control);
  heat_state_check(s_link);
  out->enabled = true;
  out->target_c = s_control.control.running ? s_control.control.target_c : HEAT_ECO_C;
  if (s_control.control.stalled == PI_HOLDING_ECO)
    out->target_c = fminf(HEAT_ECO_C, out->target_c);
  out->percent = s_control.control.percent;
  out->no_heat = s_control.control.stalled != PI_FOLLOWS;
  out->bursts = s_link.link.bursts;
  out->no_log = s_log.result != (uint8_t)HeatLogResult::Ok;

  const int64_t clock_s = (int64_t)(esp_rtc_get_time_us() / 1000000ULL);
  out->activity = out->percent == 0 ? HEAT_IS_OFF
                  : clock_s < s_control.control.cycle_start_s + s_control.control.on_s ? HEAT_IS_ON
                                                                                       : HEAT_IS_WAITING;
  static HeatChart chart;
  out->chart = &chart;
  if (!time_is_plausible(now))
  {
    out->no_clock = heat_schedule_has_hours(heat_settings().schedule);
    heat_history_clear(&chart);
    return;
  }
  const int64_t start_us = esp_timer_get_time();
  PartitionFlash flash;
  heat_history_read(flash, s_log, clock_s, now, s_days, &chart);
  LOGI("Heat: read the charts from the log in %lld us", (long long)(esp_timer_get_time() - start_us));
#endif
}

#endif // USE_RADIO_SX1231
