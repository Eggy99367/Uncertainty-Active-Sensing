#pragma once
#include <cstdint>

namespace Config {
constexpr uint32_t ResponseTargetMs = 5000;
constexpr uint32_t RadarWarmupMs = 1000;
constexpr uint32_t RadarMinimumOnMs = 3000;
constexpr uint32_t RadarMaximumOnMs = 10000;
constexpr uint32_t RadarMinimumOffMs = 3000;
constexpr uint32_t RadarAuditMs = 30000;
constexpr const char* DynamicPolicyVersion = "radar_hold_v1";
constexpr uint32_t ConfirmationTtlMs = 12000;
constexpr uint32_t ConfirmationRefreshMs = 8000;
constexpr uint32_t FusionConfirmWindows = 2;
constexpr uint32_t CsiChangeWindows = 2;
constexpr float CsiProbabilityChange = 0.20f;
constexpr float CsiAmplitudeChange = 0.15f;
constexpr float CsiRssiChangeDb = 4.0f;
}
