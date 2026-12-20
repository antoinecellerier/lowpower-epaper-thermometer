#pragma once
#include <stddef.h>
#include <stdint.h>

// IEEE CRC-32 (zlib), with a nibble table: 64 bytes of rodata, and the convention
// of zlib.crc32(), which the host tools call. Portable: the heating log's host
// tests compile it natively.

static const uint32_t kCrc32Nib[16] = {
  0x00000000, 0x1DB71064, 0x3B6E20C8, 0x26D930AC,
  0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
  0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C,
  0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C,
};

static inline uint32_t crc32_up(uint32_t crc, const void *buf, size_t len)
{
  const uint8_t *p = (const uint8_t *)buf;
  while (len--)
  {
    crc ^= *p++;
    crc = (crc >> 4) ^ kCrc32Nib[crc & 0x0F];
    crc = (crc >> 4) ^ kCrc32Nib[crc & 0x0F];
  }
  return crc;
}
static inline uint32_t crc32_begin(void) { return 0xFFFFFFFFu; }
static inline uint32_t crc32_end(uint32_t crc) { return crc ^ 0xFFFFFFFFu; }
static inline uint32_t crc32_of(const void *buf, size_t len)
{
  return crc32_end(crc32_up(crc32_begin(), buf, len));
}
// Records are tiny; fold the 32-bit result rather than carrying a second table.
// tools/history.py's crc16().
static inline uint16_t crc16_of(const void *buf, size_t len)
{
  uint32_t c = crc32_of(buf, len);
  return (uint16_t)(c ^ (c >> 16));
}
