// Bench test of the pins that rev B reuses, on a rev A board's J5. See README.md.
// The radio never transmits.
#include <stdio.h>
#include <string.h>
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "driver/usb_serial_jtag.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_rtc_time.h"
#include "esp_sleep.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs.h"
#include "nvs_flash.h"

#define PIN_LED 15

static void wait_ms(uint32_t ms) { vTaskDelay(pdMS_TO_TICKS(ms)); }

static void blink(int times, int on_ms, int off_ms)
{
  for (int i = 0; i < times; i++)
  {
    gpio_set_level(PIN_LED, 1);
    wait_ms(on_ms);
    gpio_set_level(PIN_LED, 0);
    wait_ms(off_ms);
  }
}

static bool host_connected(void)
{
  // Reads as connected for the first few ticks of a boot.
  wait_ms(200);
  for (int i = 0; i < 30; i++)
  {
    if (usb_serial_jtag_is_connected())
      return true;
    wait_ms(100);
  }
  return false;
}

#ifdef TEST_RADIO

#define PIN_NSS 8   // J5 pin 8, 10k to 3V3
#define PIN_MISO 16 // J5 pin 4
#define PIN_SCK 17  // J5 pin 5
#define PIN_MOSI 5  // J5 pin 7
#define PIN_DIO0 4  // J5 pin 6, USB out only
#define VERSION 0x24
#define SLEEPS 5
#define FALLBACK_US 5000000

typedef struct
{
  uint32_t boots, boots_ok; // power-ups and RST: the chip reports both alike
  uint32_t flashed;         // boots after a flash or a serial port reset
  uint32_t bus_ok, bus_bad; // version reads between DMA blocks
  uint32_t sleeps, woke_dio0, woke_timer, no_payload;
  uint32_t last_ms, last_version;
} results_t;

static results_t s_res;
static nvs_handle_t s_nvs;
RTC_DATA_ATTR static int s_sleep_n;
RTC_DATA_ATTR static uint64_t s_slept_at;

static spi_device_handle_t s_radio, s_panel;

static void save(void)
{
  ESP_ERROR_CHECK(nvs_set_blob(s_nvs, "results", &s_res, sizeof(s_res)));
  ESP_ERROR_CHECK(nvs_commit(s_nvs));
}

static uint8_t reg(uint8_t address, int value) // value < 0 reads
{
  spi_transaction_t t = {.flags = SPI_TRANS_USE_TXDATA | SPI_TRANS_USE_RXDATA, .length = 16};
  t.tx_data[0] = value < 0 ? address : address | 0x80;
  t.tx_data[1] = value < 0 ? 0 : (uint8_t)value;
  ESP_ERROR_CHECK(spi_device_polling_transmit(s_radio, &t));
  return t.rx_data[1];
}

// The panel's settings on the radio's bus: 13.3 MHz blocks by DMA, no chip select.
static void bus_test(void)
{
  uint8_t *block = heap_caps_malloc(4092, MALLOC_CAP_DMA);
  assert(block);
  for (int i = 0; i < 4092; i++)
    block[i] = (uint8_t)(i * 37);
  uint32_t ok = 0, bad = 0;
  for (int i = 0; i < 200; i++)
  {
    spi_transaction_t t = {.length = 4092 * 8, .tx_buffer = block};
    ESP_ERROR_CHECK(spi_device_transmit(s_panel, &t));
    // SyncValue1 is a plain byte: it shows whether the blocks wrote to the radio.
    const uint8_t want = (uint8_t)(i ^ 0xA5);
    if (i > 0 && reg(0x2F, -1) != (uint8_t)((i - 1) ^ 0xA5))
      bad++;
    else if (reg(0x10, -1) != VERSION)
      bad++;
    else
      ok++;
    reg(0x2F, want);
  }
  free(block);
  s_res.bus_ok += ok;
  s_res.bus_bad += bad;
}

// Receive noise: no sync word, threshold at the bottom, 64 bytes at the lowest rate.
// PayloadReady rises about a second later, when the chip is asleep.
static void start_receiving(void)
{
  const uint8_t settings[][2] = {
      {0x01, 0x04},               // standby
      {0x02, 0x00},               // packet mode, FSK
      {0x03, 0xFF}, {0x04, 0xFF}, // 488 bit/s
      {0x25, 0x40},               // DIO0: PayloadReady in receive
      {0x26, 0x07},               // no clock output
      {0x29, 0xFF},               // RSSI threshold -127.5 dBm
      {0x2E, 0x40},               // no sync word, fill the buffer regardless
      {0x37, 0x00},               // fixed length, no CRC
      {0x38, 64},
      {0x3D, 0x00},
  };
  for (size_t i = 0; i < sizeof(settings) / sizeof(settings[0]); i++)
    reg(settings[i][0], settings[i][1]);
  for (int i = 0; i < 20 && !(reg(0x27, -1) & 0x80); i++)
    wait_ms(1);
  reg(0x28, 0x10); // empty the buffer
  reg(0x01, 0x10); // receive
}

static void sleep_until_dio0(void)
{
  gpio_config_t dio = {.pin_bit_mask = 1ULL << PIN_DIO0, .mode = GPIO_MODE_INPUT};
  ESP_ERROR_CHECK(gpio_config(&dio));
  start_receiving();
  if (gpio_get_level(PIN_DIO0))
    printf("DIO0 is already high before sleep\n");
  s_sleep_n++;
  s_res.sleeps++;
  save();
  s_slept_at = esp_rtc_get_time_us();
  ESP_ERROR_CHECK(esp_sleep_enable_gpio_wakeup_on_hp_periph_powerdown(1ULL << PIN_DIO0, ESP_GPIO_WAKEUP_GPIO_HIGH));
  ESP_ERROR_CHECK(esp_sleep_enable_timer_wakeup(FALLBACK_US));
  esp_deep_sleep_start();
}

static void print_results(void)
{
  printf("\nradio version 0x%02lx (want 0x24)\n", (unsigned long)s_res.last_version);
  printf("power-ups and resets: %lu, radio answered on %lu; after a flash or port reset: %lu\n",
         (unsigned long)s_res.boots, (unsigned long)s_res.boots_ok, (unsigned long)s_res.flashed);
  printf("reads between DMA blocks: %lu good, %lu bad\n", (unsigned long)s_res.bus_ok,
         (unsigned long)s_res.bus_bad);
  printf("deep sleeps: %lu, woken by DIO0 %lu, by the timer %lu (%lu of those without PayloadReady), "
         "last sleep %lu ms\n",
         (unsigned long)s_res.sleeps, (unsigned long)s_res.woke_dio0, (unsigned long)s_res.woke_timer,
         (unsigned long)s_res.no_payload, (unsigned long)s_res.last_ms);
  printf("send c to clear the counts\n");
}

void app_main(void)
{
  gpio_hold_dis(PIN_DIO0); // deep sleep leaves its wake pin held
  gpio_reset_pin(PIN_LED);
  gpio_set_direction(PIN_LED, GPIO_MODE_OUTPUT);
  esp_err_t err = nvs_flash_init(); // never erased here: the thermometer uses it too
  if (err != ESP_OK)
  {
    printf("NVS: %s\n", esp_err_to_name(err));
    blink(1000, 50, 50);
    return;
  }
  ESP_ERROR_CHECK(nvs_open("pintest", NVS_READWRITE, &s_nvs));
  size_t size = sizeof(s_res);
  if (nvs_get_blob(s_nvs, "results", &s_res, &size) != ESP_OK || size != sizeof(s_res))
    memset(&s_res, 0, sizeof(s_res));

  spi_bus_config_t bus = {.sclk_io_num = PIN_SCK, .mosi_io_num = PIN_MOSI, .miso_io_num = PIN_MISO,
                          .quadwp_io_num = -1, .quadhd_io_num = -1};
  ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_CH_AUTO));
  spi_device_interface_config_t radio = {.clock_speed_hz = 1000000, .spics_io_num = PIN_NSS, .queue_size = 1};
  ESP_ERROR_CHECK(spi_bus_add_device(SPI2_HOST, &radio, &s_radio));
  spi_device_interface_config_t panel = {.clock_speed_hz = 13400000, .spics_io_num = -1, .queue_size = 1,
                                         .flags = SPI_DEVICE_NO_DUMMY};
  ESP_ERROR_CHECK(spi_bus_add_device(SPI2_HOST, &panel, &s_panel));

  const esp_reset_reason_t reason = esp_reset_reason();
  if (reason == ESP_RST_DEEPSLEEP)
  {
    s_res.last_ms = (uint32_t)((esp_rtc_get_time_us() - s_slept_at) / 1000);
    const bool payload = reg(0x28, -1) & 0x04;
    if (esp_sleep_get_gpio_wakeup_status() & (1ULL << PIN_DIO0))
      s_res.woke_dio0++;
    else
    {
      s_res.woke_timer++;
      s_res.no_payload += !payload;
    }
    save();
    if (s_sleep_n < SLEEPS)
      sleep_until_dio0();
    reg(0x01, 0x00); // radio asleep
  }
  else
  {
    wait_ms(20); // the radio's own start-up
    s_res.last_version = reg(0x10, -1);
    const bool ok = s_res.last_version == VERSION;
    if (reason == ESP_RST_USB || reason == ESP_RST_JTAG)
      s_res.flashed++;
    else
    {
      s_res.boots++;
      s_res.boots_ok += ok;
    }
    save();
    blink(ok ? 1 : 10, ok ? 1000 : 50, 50);
    if (ok)
    {
      bus_test();
      reg(0x01, 0x00);
      save();
    }
    if (ok && !host_connected())
    {
      s_sleep_n = 0;
      sleep_until_dio0();
    }
  }

  // The results, for whoever opens the port. On battery, the last sleep decides
  // the LED: slow flashes for DIO0, fast for the timer.
  const bool dio0 = reason == ESP_RST_DEEPSLEEP && (esp_sleep_get_gpio_wakeup_status() & (1ULL << PIN_DIO0));
  while (true)
  {
    print_results();
    if (reason == ESP_RST_DEEPSLEEP)
      blink(dio0 ? 2 : 20, dio0 ? 500 : 50, dio0 ? 500 : 50);
    else
      wait_ms(2000);
    clearerr(stdin); // an empty port reads as end of file
    if (getchar() == 'c')
    {
      memset(&s_res, 0, sizeof(s_res));
      save();
      printf("cleared\n");
    }
  }
}

#else // TEST_BUTTONS

#define PIN_BTN 5 // J5 pin 7, ADC1 channel 5

static const char *name_of(int mv)
{
  if (mv < 150)
    return "MODE";
  if (mv < 450)
    return "MINUS";
  if (mv < 825)
    return "PLUS";
  return "none";
}

static int read_mv(adc_oneshot_unit_handle_t adc, adc_cali_handle_t cali)
{
  int sum = 0;
  for (int i = 0; i < 32; i++)
  {
    int raw, mv;
    ESP_ERROR_CHECK(adc_oneshot_read(adc, ADC_CHANNEL_5, &raw));
    ESP_ERROR_CHECK(adc_cali_raw_to_voltage(cali, raw, &mv));
    sum += mv;
  }
  return sum / 32;
}

void app_main(void)
{
  gpio_hold_dis(PIN_BTN); // deep sleep leaves its wake pin held
  const bool woken = esp_reset_reason() == ESP_RST_DEEPSLEEP;
  adc_oneshot_unit_handle_t adc;
  adc_cali_handle_t cali;
  const adc_oneshot_unit_init_cfg_t unit = {.unit_id = ADC_UNIT_1};
  const adc_oneshot_chan_cfg_t channel = {.atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
  const adc_cali_curve_fitting_config_t curve = {
      .unit_id = ADC_UNIT_1, .chan = ADC_CHANNEL_5, .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT};
  ESP_ERROR_CHECK(adc_oneshot_new_unit(&unit, &adc));
  ESP_ERROR_CHECK(adc_oneshot_config_channel(adc, ADC_CHANNEL_5, &channel));
  ESP_ERROR_CHECK(adc_cali_create_scheme_curve_fitting(&curve, &cali));
  const int woke_mv = read_mv(adc, cali); // before anything slow: the button may be let go

  gpio_reset_pin(PIN_LED);
  gpio_set_direction(PIN_LED, GPIO_MODE_OUTPUT);
  if (woken) // one flash MODE, two MINUS, three PLUS, ten fast ones no button
  {
    const int n = woke_mv < 150 ? 1 : woke_mv < 450 ? 2 : woke_mv < 825 ? 3 : 0;
    blink(n ? n : 10, n ? 300 : 50, n ? 300 : 50);
  }
  while (host_connected())
  {
    const int mv = read_mv(adc, cali);
    printf("%4d mV %s\n", mv, name_of(mv));
    wait_ms(300);
  }
  while (read_mv(adc, cali) < 1000)
    wait_ms(20); // released, or the wake would fire at once
  wait_ms(50);
  ESP_ERROR_CHECK(adc_cali_delete_scheme_curve_fitting(cali));
  ESP_ERROR_CHECK(adc_oneshot_del_unit(adc));
  gpio_reset_pin(PIN_LED);
  gpio_config_t button = {.pin_bit_mask = 1ULL << PIN_BTN, .mode = GPIO_MODE_INPUT};
  ESP_ERROR_CHECK(gpio_config(&button));
  ESP_ERROR_CHECK(esp_sleep_enable_gpio_wakeup_on_hp_periph_powerdown(1ULL << PIN_BTN, ESP_GPIO_WAKEUP_GPIO_LOW));
  esp_deep_sleep_start();
}
#endif
