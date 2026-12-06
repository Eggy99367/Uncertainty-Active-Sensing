#pragma once
#include <cstdint>
#include "SensingFeatureConfig.h"
#include "RadarHardwareConfig.h"
#include "Ina226Config.h"
#include "DynamicConfig.h"

#if __has_include("WifiCredentials.h")
#include "WifiCredentials.h"
#endif
#ifndef SENSING_WIFI_SSID
#define SENSING_WIFI_SSID "YOUR_WIFI_SSID"
#endif
#ifndef SENSING_WIFI_PASSWORD
#define SENSING_WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
#endif

namespace Config {
constexpr const char* WifiSsid = SENSING_WIFI_SSID;
constexpr const char* WifiPassword = SENSING_WIFI_PASSWORD;
constexpr uint32_t SerialBaud = 921600;
constexpr int EmptyLedPin = 18;
constexpr int SittingLedPin = 19;
constexpr int LyingLedPin = 21;
constexpr int RadarLedPin = 23;
constexpr int ResultLedPin = 22;
constexpr uint32_t ResultLedPulseMs = 120;
constexpr uint32_t PingIntervalMs = 100;
constexpr bool RelayInstalled = false;
}
