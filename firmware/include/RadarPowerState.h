#pragma once
#include <cstdint>

namespace Sensing {
enum class RadarState { Off, Warming, Active };

struct RadarPowerState {
    RadarState state = RadarState::Active;
    uint32_t warmupMs = 1000;
    uint32_t switchedAt = 0;
    uint32_t validAfter = 0;
    uint32_t warmFrames = 0;
    bool powered() const { return state != RadarState::Off; }
    void powerOn(uint32_t now) {
        state = RadarState::Warming;
        switchedAt = now;
        validAfter = now + warmupMs;
        warmFrames = 0;
    }
    void powerOff(uint32_t now) {
        state = RadarState::Off;
        switchedAt = now;
        warmFrames = 0;
    }
    void frame(uint32_t now) {
        if (state == RadarState::Warming && static_cast<int32_t>(now - switchedAt) >= static_cast<int32_t>(warmupMs)) {
            if (++warmFrames >= 3) { state = RadarState::Active; validAfter = now; }
        }
    }
    bool radarUsable(uint32_t windowStart, uint32_t frames) const {
        return state == RadarState::Active && frames >= 10 && static_cast<int32_t>(windowStart - validAfter) >= 0;
    }
};
}
