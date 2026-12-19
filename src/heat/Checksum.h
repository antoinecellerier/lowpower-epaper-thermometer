#pragma once
#include <stddef.h>
#include <stdint.h>

// FNV-1a. For blocks in .rtc_noinit, which hold noise after a power-on.
inline uint32_t heat_checksum(const void *data, size_t len)
{
  const uint8_t *p = (const uint8_t *)data;
  uint32_t h = 2166136261u;
  for (size_t i = 0; i < len; i++)
    h = (h ^ p[i]) * 16777619u;
  return h;
}
