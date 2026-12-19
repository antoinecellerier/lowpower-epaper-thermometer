#include "HeatConfig.h"
#ifdef USE_HEATER_CONTROL

#include "X2dFrame.h"
#include <string.h>

static const uint8_t TX_DATA = 0x05;
static const uint8_t TX_ENROL = 0x85;
static const uint8_t CONTROL = 0x90;
static const uint8_t FLAG = 0x7E;
static const int MARK_CHIPS = 10;

size_t x2d_message(X2dAddress a, uint8_t type, const uint8_t *value, size_t value_len,
                   uint8_t *out, size_t cap)
{
  const size_t n = 7 + value_len + 2;
  if (n > cap)
    return 0;
  out[0] = (uint8_t)(a.house >> 8);
  out[1] = (uint8_t)a.house;
  out[2] = a.src;
  out[3] = 0; // zone
  out[4] = type == X2D_TYPE_ENROL ? TX_ENROL : TX_DATA;
  out[5] = CONTROL;
  out[6] = type;
  if (value_len)
    memcpy(out + 7, value, value_len);
  // Two's complement of the byte sum, big-endian.
  uint16_t sum = 0;
  for (size_t i = 0; i < n - 2; i++)
    sum = (uint16_t)(sum + out[i]);
  sum = (uint16_t)-sum;
  out[n - 2] = (uint8_t)(sum >> 8);
  out[n - 1] = (uint8_t)sum;
  return n;
}

namespace {

// Line code: the carrier toggles at every bit boundary, and a 1 toggles again
// mid-bit.
class ChipWriter
{
public:
  ChipWriter(uint8_t *out, size_t cap) : _out(out), _cap_chips(cap * 8) { memset(out, 0, cap); }

  void chip(bool on)
  {
    if (on)
    {
      if (_n < _cap_chips)
        _out[_n / 8] |= (uint8_t)(0x80 >> (_n % 8));
      else
        _overflow = true;
      _used = _n + 1;
    }
    _n++;
    _level = on;
  }
  void bit(bool one)
  {
    chip(!_level);
    chip(one ? !_level : _level);
  }
  // Trailing carrier-off chips are not part of the burst.
  size_t bytes() const { return _overflow ? 0 : (_used + 7) / 8; }

private:
  uint8_t *_out;
  size_t _cap_chips;
  size_t _n = 0, _used = 0;
  bool _level = false, _overflow = false;
};

} // namespace

size_t x2d_burst(const uint8_t *msg, size_t msg_len, int copies, uint8_t *out, size_t cap)
{
  ChipWriter w(out, cap);
  for (int i = 0; i < MARK_CHIPS; i++)
    w.chip(true);
  for (int i = 0; i < 8; i++)
    w.bit(false);
  for (int c = 0; c < copies; c++)
  {
    for (int k = 0; k < 8; k++)
      w.bit((FLAG >> k) & 1);
    // LSB first, a 0 stuffed after five 1s so the flag cannot occur inside.
    int ones = 0;
    for (size_t i = 0; i < msg_len; i++)
      for (int k = 0; k < 8; k++)
      {
        const bool one = (msg[i] >> k) & 1;
        w.bit(one);
        ones = one ? ones + 1 : 0;
        if (ones == 5)
        {
          w.bit(false);
          ones = 0;
        }
      }
    for (int k = 0; k < 8; k++)
      w.bit(true);
  }
  return w.bytes();
}

#endif // USE_HEATER_CONTROL
