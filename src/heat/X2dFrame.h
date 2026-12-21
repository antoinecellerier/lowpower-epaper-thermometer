#pragma once
#include <stddef.h>
#include <stdint.h>

// The made-up house code no heater answers to (HeatConfig.h).
#define HEAT_X2D_TEST_HOUSE 0x1234

// X2D messages and their on-air form. The format is documented in the
// acova-x2d repository (https://github.com/antoinecellerier/acova-x2d,
// FINDINGS.md); x2d_encode.py there is the reference, and tools/heattest holds
// this to it byte for byte.

struct X2dAddress {
  uint16_t house;
  uint8_t src;
};

#define X2D_TYPE_ENROL 0x00
#define X2D_TYPE_LEVEL 0x01
#define X2D_TYPE_DEMAND 0x0C
#define X2D_LEVEL_COMFORT 0x03
#define X2D_DEMAND_ON 0x1C
#define X2D_DEMAND_OFF 0x00

#define X2D_CHIP_US 208
#define X2D_MAX_MESSAGE 12

// Both return the number of bytes written, 0 if they do not fit `cap`.
size_t x2d_message(X2dAddress a, uint8_t type, const uint8_t *value, size_t value_len,
                   uint8_t *out, size_t cap);
size_t x2d_burst(const uint8_t *msg, size_t msg_len, int copies, uint8_t *out, size_t cap);
