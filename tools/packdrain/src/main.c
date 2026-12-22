// Runs a LiPo pack down to about 3.7 V at rest, then stops. FireBeetle 2 ESP32-E,
// pack on the battery connector, USB out: with USB in the charger refills it.
//
// Load: both cores busy, the radio listening (it never transmits), and a 100 ohm
// resistor from each LOAD_PINS pin to GND, optional.
//
// LED: on until the target is reached, then a flash every second. Off for good, in
// deep sleep, once the pack is down to FLOOR_MV.
#ifdef IDLE_ONLY
// To leave a board harmless: nothing on, deep sleep with no wake source.
#include "esp_log.h"
#include "esp_sleep.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

void app_main(void)
{
  ESP_LOGI("idle", "nothing to do, sleeping until reset");
  vTaskDelay(pdMS_TO_TICKS(50)); // the log drains
  esp_deep_sleep_start();
}

#else
#include "driver/gpio.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_sleep.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define LED GPIO_NUM_2
#define BATTERY_ADC ADC_CHANNEL_6 // GPIO34, behind the board's 1M/1M divider
static const gpio_num_t LOAD_PINS[] = {LOAD_PIN_A, LOAD_PIN_B};

#define TARGET_MV 3700      // after a 30 s rest: go and check with a long one
#define ACCEPT_MV 3750      // after a 10 min rest: done
#define NEAR_MV 3820        // under this, drain in short steps
#define STOP_LOADED_MV 3400 // ends a step early
#define FLOOR_MV 3500       // at rest: done whatever else

static const char *TAG = "packdrain";
static volatile bool s_burn;
static adc_oneshot_unit_handle_t s_adc;
static adc_cali_handle_t s_cali;

static int battery_mv(void)
{
  int sum = 0;
  for (int i = 0; i < 32; i++)
  {
    int raw, mv;
    ESP_ERROR_CHECK(adc_oneshot_read(s_adc, BATTERY_ADC, &raw));
    ESP_ERROR_CHECK(adc_cali_raw_to_voltage(s_cali, raw, &mv));
    sum += mv;
    vTaskDelay(1);
  }
  return sum * 2 / 32;
}

static void burn_task(void *arg)
{
  volatile float x = 1.1f;
  for (;;)
  {
    if (!s_burn)
      vTaskDelay(10);
    else
      for (int i = 0; i < 10000; i++)
        x = x * 1.0001f + 0.0001f;
  }
}

static void load(bool on)
{
  if (on)
  {
    ESP_ERROR_CHECK(esp_wifi_start());
    esp_wifi_set_ps(WIFI_PS_NONE);
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous(true));
  }
  else
  {
    esp_wifi_set_promiscuous(false);
    esp_wifi_stop();
  }
  for (int i = 0; i < 2; i++)
    gpio_set_level(LOAD_PINS[i], on);
  s_burn = on;
}

static void nap(int ms)
{
  esp_sleep_enable_timer_wakeup(ms * 1000ULL);
  esp_light_sleep_start();
}

static void rest(int seconds)
{
  vTaskDelay(pdMS_TO_TICKS(50)); // the burn tasks park, the log drains
  nap(seconds * 1000);
}

static void done(int mv)
{
  ESP_LOGI(TAG, "done at %d mV", mv);
  vTaskDelay(pdMS_TO_TICKS(50));
  for (int s = 0;; s++)
  {
    // The flashing drains the pack too: stop for good at the floor
    if (s % 60 == 0 && battery_mv() <= FLOOR_MV)
    {
      gpio_set_level(LED, 0);
      esp_sleep_disable_wakeup_source(ESP_SLEEP_WAKEUP_ALL);
      esp_deep_sleep_start();
    }
    gpio_set_level(LED, 1);
    nap(150);
    gpio_set_level(LED, 0);
    nap(850);
  }
}

void app_main(void)
{
  gpio_config_t out = {.pin_bit_mask = BIT64(LED), .mode = GPIO_MODE_OUTPUT};
  for (int i = 0; i < 2; i++)
    out.pin_bit_mask |= BIT64(LOAD_PINS[i]);
  ESP_ERROR_CHECK(gpio_config(&out));
  gpio_set_level(LED, 1);
  for (int i = 0; i < 2; i++)
    gpio_set_drive_capability(LOAD_PINS[i], GPIO_DRIVE_CAP_3);

  adc_oneshot_unit_init_cfg_t unit = {.unit_id = ADC_UNIT_1};
  ESP_ERROR_CHECK(adc_oneshot_new_unit(&unit, &s_adc));
  adc_oneshot_chan_cfg_t chan = {.atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
  ESP_ERROR_CHECK(adc_oneshot_config_channel(s_adc, BATTERY_ADC, &chan));
  adc_cali_line_fitting_config_t fit = {.unit_id = ADC_UNIT_1, .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
  ESP_ERROR_CHECK(adc_cali_create_scheme_line_fitting(&fit, &s_cali));

  ESP_ERROR_CHECK(esp_event_loop_create_default());
  wifi_init_config_t wifi = WIFI_INIT_CONFIG_DEFAULT();
  wifi.nvs_enable = 0;
  ESP_ERROR_CHECK(esp_wifi_init(&wifi));
  ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_NULL));

  for (int core = 0; core < 2; core++)
    xTaskCreatePinnedToCore(burn_task, "burn", 2048, NULL, tskIDLE_PRIORITY, NULL, core);

  for (;;)
  {
    rest(30);
    int mv = battery_mv();
    ESP_LOGI(TAG, "%d mV after 30 s at rest, up %d min", mv, (int)(esp_timer_get_time() / 60000000));
    if (mv <= TARGET_MV)
    {
      if (mv > FLOOR_MV)
      {
        rest(600);
        mv = battery_mv();
      }
      if (mv <= ACCEPT_MV)
        done(mv);
    }

    const int seconds = mv < NEAR_MV ? 60 : 300;
    load(true);
    for (int s = 0; s < seconds; s++)
    {
      vTaskDelay(pdMS_TO_TICKS(1000));
      if (battery_mv() < STOP_LOADED_MV)
        break;
    }
    load(false);
  }
}

#endif // IDLE_ONLY
