#pragma once
#include <cstdint>

namespace Config {
constexpr uint32_t RadarBaud = 256000;
constexpr int RadarRx = 16;
constexpr int RadarTx = 17;
constexpr int RelayPin = 25;
constexpr bool RelayActiveHigh = true;
}
