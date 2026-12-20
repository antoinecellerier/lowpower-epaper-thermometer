#include "HeatConfig.h"
#ifdef USE_RADIO_SX1231

#include "Sx1231.h"
#include <string.h>

#define REG_FIFO 0x00
#define REG_OPMODE 0x01
#define REG_DATAMODUL 0x02
#define REG_BITRATE_MSB 0x03
#define REG_BITRATE_LSB 0x04
#define REG_FRF_MSB 0x07
#define REG_FRF_MID 0x08
#define REG_FRF_LSB 0x09
#define REG_VERSION 0x10
#define REG_PALEVEL 0x11
#define REG_OCP 0x13
#define REG_DIOMAPPING1 0x25
#define REG_DIOMAPPING2 0x26
#define REG_IRQFLAGS1 0x27
#define REG_IRQFLAGS2 0x28
#define REG_PREAMBLE_MSB 0x2C
#define REG_PREAMBLE_LSB 0x2D
#define REG_SYNCCONFIG 0x2E
#define REG_PACKETCONFIG1 0x37
#define REG_PAYLOADLENGTH 0x38
#define REG_AUTOMODES 0x3B
#define REG_FIFOTHRESH 0x3C
#define REG_PACKETCONFIG2 0x3D

#define VERSION_SX1231 0x24
#define OPMODE_SLEEP 0x00
#define OPMODE_STANDBY 0x04
#define DATAMODUL_OOK_PACKET 0x08
#define IRQ1_MODEREADY 0x80
#define IRQ1_AUTOMODE 0x02
#define IRQ2_FIFOLEVEL 0x20
#define IRQ2_FIFOOVERRUN 0x10 // writing it empties the buffer
// Enter on buffer not empty, leave on packet sent, transmit in between.
#define AUTOMODES_AUTOTX 0x3B
#define FIFOTHRESH_LEVEL 15

#define FXOSC_MHZ 32
#define FIFO_SIZE 66
#define FRAME_DATA 63 // the SPI peripheral takes 64 bytes without DMA

#define BAND_MIN_HZ 868000000u
#define BAND_MAX_HZ 868600000u
// The module's EN 300 220 report was made at this setting, and its harmonics
// passed by about 4 dB only.
#define POWER_MAX_DBM 10
#define POWER_MIN_DBM (-18)

// Bus traffic disturbs the carrier, so the end is polled for only from here on.
#define QUIET_END_US 1000
#define END_MARGIN_US 20000 // start-up and ramps
// From the end of the burst to sleep in the mode register: 195 to 337 us seen.
#define RAMP_DOWN_US 2000

static uint32_t frf_of(uint32_t hz)
{
  return (uint32_t)((((uint64_t)hz << 19) + FXOSC_MHZ * 500000ull) / (FXOSC_MHZ * 1000000ull));
}

// tools/heatlog.py's RESULTS.
const char *radio_result_name(RadioResult r)
{
  switch (r)
  {
  case RadioResult::Ok: return "ok";
  case RadioResult::NoRadio: return "no radio";
  case RadioResult::BadRequest: return "bad request";
  case RadioResult::BadConfig: return "registers wrong";
  case RadioResult::DutyLimit: return "duty limit";
  case RadioResult::NotLoaded: return "buffer not loaded";
  case RadioResult::NotSent: return "not sent";
  case RadioResult::Stuck: return "stuck in transmit";
  }
  return "?";
}

uint8_t Sx1231::read(uint8_t reg)
{
  const uint8_t tx[2] = {(uint8_t)(reg & 0x7F), 0};
  uint8_t rx[2] = {0, 0};
  return _bus.transfer(tx, rx, 2) ? rx[1] : 0;
}

void Sx1231::write(uint8_t reg, uint8_t value)
{
  const uint8_t tx[2] = {(uint8_t)(reg | 0x80), value};
  _bus.transfer(tx, nullptr, 2);
}

bool Sx1231::wait_ready()
{
  for (int i = 0; i < 20; i++)
  {
    if (read(REG_IRQFLAGS1) & IRQ1_MODEREADY)
      return true;
    _bus.wait_us(500);
  }
  return false;
}

uint8_t Sx1231::version() { return read(REG_VERSION); }

bool Sx1231::present() { return version() == VERSION_SX1231; }

// Sleep reads back as 0x00, which is also what a dead bus reads, so the version
// register has to vouch for it.
bool Sx1231::force_sleep()
{
  for (int i = 0; i < 20; i++)
  {
    write(REG_AUTOMODES, 0);
    write(REG_OPMODE, OPMODE_SLEEP);
    if (read(REG_OPMODE) == OPMODE_SLEEP && present())
      return true;
    _bus.wait_us(100);
  }
  return false;
}

RadioResult Sx1231::sleep() { return force_sleep() ? RadioResult::Ok : RadioResult::NoRadio; }

bool Sx1231::configure(uint32_t frf, uint16_t divider, int8_t power_dbm)
{
  write(REG_AUTOMODES, 0);
  write(REG_OPMODE, OPMODE_STANDBY);
  if (!wait_ready())
    return false;
  write(REG_IRQFLAGS2, IRQ2_FIFOOVERRUN);

  const uint8_t settings[][2] = {
      {REG_DATAMODUL, DATAMODUL_OOK_PACKET},
      {REG_BITRATE_MSB, (uint8_t)(divider >> 8)},
      {REG_BITRATE_LSB, (uint8_t)divider},
      {REG_FRF_MSB, (uint8_t)(frf >> 16)},
      {REG_FRF_MID, (uint8_t)(frf >> 8)},
      {REG_FRF_LSB, (uint8_t)frf},
      {REG_PALEVEL, (uint8_t)(0x80 | (power_dbm + 18))}, // PA0, the RFM69CW's only output
      {REG_OCP, 0x1A},
      {REG_DIOMAPPING1, 0x08}, // DIO2 without a function: its edge can disturb NSS
      {REG_DIOMAPPING2, 0x07}, // no clock output
      {REG_PREAMBLE_MSB, 0},
      {REG_PREAMBLE_LSB, 0},
      {REG_SYNCCONFIG, 0},    // no sync word
      {REG_PACKETCONFIG1, 0}, // fixed length, no encoding, no CRC
      {REG_PACKETCONFIG2, 0x02}, // no encryption
      {REG_FIFOTHRESH, 0x80 | FIFOTHRESH_LEVEL},
  };
  for (const auto &s : settings)
    write(s[0], s[1]);
  for (const auto &s : settings)
    if (read(s[0]) != s[1])
      return false;
  return true;
}

// Asks the radio itself, not the request: this is what the carrier will do.
bool Sx1231::guard_band()
{
  const uint32_t frf = (uint32_t)read(REG_FRF_MSB) << 16 | (uint32_t)read(REG_FRF_MID) << 8 | read(REG_FRF_LSB);
  return read(REG_DATAMODUL) == DATAMODUL_OOK_PACKET && frf >= frf_of(BAND_MIN_HZ) &&
         frf <= frf_of(BAND_MAX_HZ) && (read(REG_PALEVEL) & 0x1F) <= POWER_MAX_DBM + 18;
}

// Writing the buffer starts the transmission, so the check comes after. If NSS
// is disturbed during that long frame the radio takes the rest of it as register
// settings, the carrier frequency possibly among them (seen on the bench).
bool Sx1231::load(const uint8_t *data, size_t len)
{
  uint8_t frame[1 + FRAME_DATA];
  frame[0] = REG_FIFO | 0x80;
  for (size_t done = 0; done < len;)
  {
    const size_t part = len - done < FRAME_DATA ? len - done : FRAME_DATA;
    memcpy(frame + 1, data + done, part);
    if (!_bus.transfer(frame, nullptr, part + 1))
      return false;
    done += part;
  }
  // +2: some may be on their way out already.
  if (len > FIFOTHRESH_LEVEL + 2 && !(read(REG_IRQFLAGS2) & IRQ2_FIFOLEVEL))
    return false;
  return guard_band() && read(REG_PAYLOADLENGTH) == len;
}

RadioResult Sx1231::send(const RadioBurst &b)
{
  const uint32_t divider = (uint32_t)FXOSC_MHZ * b.chip_us;
  if (!b.chips || b.len == 0 || b.len > FIFO_SIZE || divider == 0 || divider > UINT16_MAX ||
      b.freq_hz < BAND_MIN_HZ || b.freq_hz > BAND_MAX_HZ)
    return RadioResult::BadRequest;
  if (!present())
  {
    force_sleep();
    return RadioResult::NoRadio;
  }

  int8_t power = b.power_dbm;
  if (power > POWER_MAX_DBM)
    power = POWER_MAX_DBM;
  if (power < POWER_MIN_DBM)
    power = POWER_MIN_DBM;

  if (!configure(frf_of(b.freq_hz), (uint16_t)divider, power) || !guard_band())
  {
    force_sleep();
    return RadioResult::BadConfig;
  }

  const uint32_t total_us = (uint32_t)b.len * 8 * b.chip_us;
  if (!_airtime.book(_bus.clock_s(), (total_us + 999) / 1000))
  {
    force_sleep();
    return RadioResult::DutyLimit;
  }

  write(REG_OPMODE, OPMODE_SLEEP);
  wait_ready();
  write(REG_PAYLOADLENGTH, (uint8_t)b.len);
  write(REG_AUTOMODES, AUTOMODES_AUTOTX);

  const int64_t start = _bus.now_us();
  bool entered = false, left = false;
  const bool loaded = load(b.chips, b.len);
  if (loaded)
  {
    entered = read(REG_IRQFLAGS1) & IRQ1_AUTOMODE;
    const int64_t quiet_until = start + total_us - QUIET_END_US;
    const int64_t now = _bus.now_us();
    if (quiet_until > now)
      _bus.wait_us((uint32_t)(quiet_until - now));
    do
    {
      const bool on_air = read(REG_IRQFLAGS1) & IRQ1_AUTOMODE;
      left = entered && !on_air;
      entered = entered || on_air;
      if (!left)
        _bus.wait_us(100);
    } while (!left && _bus.now_us() - start < (int64_t)total_us + END_MARGIN_US);
  }
  bool asleep = read(REG_OPMODE) == OPMODE_SLEEP;
  for (int waited = 0; left && !asleep && waited < RAMP_DOWN_US; waited += 100)
  {
    _bus.wait_us(100);
    asleep = read(REG_OPMODE) == OPMODE_SLEEP;
  }
  const bool off = force_sleep();

  // Airtime past what was booked still counts against the hour.
  const int64_t over_us = _bus.now_us() - start - total_us;
  if (entered && !left && over_us > 0)
    _airtime.add(_bus.clock_s(), (uint32_t)(over_us / 1000));

  if (!loaded)
    return RadioResult::NotLoaded;
  if (!entered)
    return RadioResult::NotSent;
  return left && asleep && off ? RadioResult::Ok : RadioResult::Stuck;
}

#endif // USE_RADIO_SX1231
