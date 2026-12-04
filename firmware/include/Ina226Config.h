#pragma once
#include <cstdint>

namespace Config {
constexpr int Sda = 26;
constexpr int Scl = 27;
constexpr uint8_t InaAddress = 0x44;
constexpr double ShuntOhms = 0.1;
constexpr uint32_t PowerIntervalMs = 20;
constexpr bool InaEnabled = false;
}
