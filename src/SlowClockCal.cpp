#include "sdkconfig.h"

#if CONFIG_RTC_CLK_SRC_EXT_CRYS
#include "esp_attr.h"
#include "esp_rom_sys.h"
#include "soc/reset_reasons.h"
#include "soc/rtc.h"

// The startup code measures the 32 kHz crystal twice on every boot, for
// CONFIG_RTC_CLK_CAL_CYCLES each: 92 ms a time at 3000. That long a check gives a
// crystal that was off time to start. One that was already the clock keeps running
// in deep sleep, so a wake needs only 500 cycles, 15 ms, which repeat within 1 ppm
// (docs/notes.md). If they fail, the rest of the boot uses the full check: the
// watchdog allows 1.6 s for all of the framework's attempts.
// The linker sends every call of rtc_clk_cal() here, see CMakeLists.txt. In IRAM
// because the sleep code calls it with the flash cache off.
extern "C" uint32_t __real_rtc_clk_cal(soc_clk_freq_calculation_src_t clk, uint32_t cycles);

extern "C" uint32_t IRAM_ATTR __wrap_rtc_clk_cal(soc_clk_freq_calculation_src_t clk, uint32_t cycles)
{
  static bool short_failed = false;
  if (cycles == CONFIG_RTC_CLK_CAL_CYCLES && !short_failed
      && esp_rom_get_reset_reason(0) == RESET_REASON_CORE_DEEP_SLEEP
      && rtc_clk_slow_src_get() == SOC_RTC_SLOW_CLK_SRC_XTAL32K)
  {
    const uint32_t period = __real_rtc_clk_cal(clk, 500);
    if (period != 0)
      return period;
    short_failed = true;
  }
  return __real_rtc_clk_cal(clk, cycles);
}
#endif
