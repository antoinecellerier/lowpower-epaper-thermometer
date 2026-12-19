#pragma once
// Pins the host test's rig, shadowing include/generated/rig_config.h because
// -Istubs precedes -I../../include.
#define RIG_NAME "heattest"
#define USE_RADIO_SX1231
#define RADIO_SCK 19
#define RADIO_MOSI 18
#define RADIO_MISO 23
#define RADIO_NSS 22
#define USE_HEATER_CONTROL
