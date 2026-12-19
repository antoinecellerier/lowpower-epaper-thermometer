#include "X2dFrame.h"
#include "fakes.h"
#include "heattest.h"
#include "vectors.h"

std::vector<std::vector<uint8_t>> x2d_decode(const uint8_t *data, size_t len)
{
  std::string chips;
  for (size_t i = 0; i < len; i++)
    for (int k = 7; k >= 0; k--)
      chips += (data[i] >> k) & 1 ? '1' : '0';
  std::vector<std::vector<uint8_t>> out;
  const size_t mark = chips.find('0');
  if (mark == std::string::npos)
    return out;
  // Two equal chips are a 0, two different ones a 1.
  std::string bits;
  for (size_t i = mark; i + 1 < chips.size(); i += 2)
    bits += chips[i] == chips[i + 1] ? '0' : '1';
  const std::string flag = "01111110";
  for (size_t at = bits.find(flag); at != std::string::npos; at = bits.find(flag, at + 1))
  {
    std::vector<uint8_t> msg;
    int ones = 0, n = 0;
    uint8_t byte = 0;
    for (size_t i = at + 8; i < bits.size(); i++)
    {
      const bool one = bits[i] == '1';
      if (ones == 5)
      {
        if (one)
          break; // six 1s: the trailer
        ones = 0;
        continue;
      }
      ones = one ? ones + 1 : 0;
      byte |= (uint8_t)(one << n);
      if (++n == 8)
      {
        msg.push_back(byte);
        byte = 0;
        n = 0;
      }
    }
    // The trailer's first five 1s may have completed another byte.
    for (; msg.size() > 2; msg.pop_back())
    {
      unsigned sum = 0;
      for (size_t i = 0; i + 2 < msg.size(); i++)
        sum += msg[i];
      const unsigned check = msg[msg.size() - 2] << 8 | msg[msg.size() - 1];
      if (((sum + check) & 0xFFFF) == 0)
      {
        out.push_back(msg);
        break;
      }
    }
  }
  return out;
}

void test_x2d_frame()
{
  CASE("bursts equal the reference encoder's");
  for (const auto &v : X2D_VECTORS)
  {
    uint8_t out[256];
    const size_t n = x2d_burst(v.msg.data(), v.msg.size(), v.copies, out, sizeof(out));
    CHECK(n == v.burst.size(), "%s x%d: %zu", v.name, v.copies, n);
    CHECK(n == v.burst.size() && !memcmp(out, v.burst.data(), n), "%s x%d", v.name, v.copies);
  }

  CASE("messages equal the reference encoder's");
  const X2dAddress a = {0x1234, 0x00};
  const struct
  {
    const char *name;
    uint8_t type, value;
    size_t len;
  } messages[] = {{"demand on", X2D_TYPE_DEMAND, X2D_DEMAND_ON, 1},
                  {"demand off", X2D_TYPE_DEMAND, X2D_DEMAND_OFF, 1},
                  {"level comfort", X2D_TYPE_LEVEL, X2D_LEVEL_COMFORT, 1},
                  {"association", X2D_TYPE_ENROL, 0, 0}};
  for (const auto &m : messages)
  {
    uint8_t out[X2D_MAX_MESSAGE];
    const size_t n = x2d_message(a, m.type, &m.value, m.len, out, sizeof(out));
    bool found = false;
    for (const auto &v : X2D_VECTORS)
      if (!strcmp(v.name, m.name))
        found = n == v.msg.size() && !memcmp(out, v.msg.data(), n);
    CHECK(found, "%s", m.name);
  }

  CASE("round trip through the decoder");
  for (const auto &v : X2D_VECTORS)
  {
    const auto got = x2d_decode(v.burst.data(), v.burst.size());
    CHECK((int)got.size() == v.copies, "%s x%d: %zu", v.name, v.copies, got.size());
    for (const auto &msg : got)
      CHECK(msg == v.msg, "%s x%d", v.name, v.copies);
  }

  CASE("every byte value survives, in every position");
  for (int value = 0; value < 256; value++)
    for (int pos = 0; pos < 3; pos++)
    {
      uint8_t msg[X2D_MAX_MESSAGE], out[66];
      const X2dAddress addr = {(uint16_t)(pos == 0 ? value << 8 : pos == 1 ? value : 0xFFFF),
                               (uint8_t)(pos == 2 ? value : 0x1F)};
      const uint8_t v = (uint8_t)~value;
      const size_t n = x2d_message(addr, X2D_TYPE_DEMAND, &v, 1, msg, sizeof(msg));
      const size_t len = x2d_burst(msg, n, 2, out, sizeof(out));
      const auto got = x2d_decode(out, len);
      CHECK(len > 0 && got.size() == 2 && got[0] == std::vector<uint8_t>(msg, msg + n), "%02x at %d", value, pos);
    }

  CASE("too small a buffer is refused, not truncated");
  {
    const auto &v = X2D_VECTORS[1]; // demand on x2
    std::vector<uint8_t> out(v.burst.size());
    CHECK(x2d_burst(v.msg.data(), v.msg.size(), 2, out.data(), out.size()) == out.size());
    CHECK(x2d_burst(v.msg.data(), v.msg.size(), 2, out.data(), out.size() - 1) == 0);
    uint8_t msg[9];
    const uint8_t value = 0;
    CHECK(x2d_message(a, X2D_TYPE_DEMAND, &value, 1, msg, sizeof(msg)) == 0);
  }
}
