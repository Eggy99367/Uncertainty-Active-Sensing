#pragma once
#include "DynamicConfig.h"
#include "SensingFeatures.h"
#include "RadarPowerState.h"

namespace Sensing {
enum class Mode { Collect, Shadow, Csi, Fusion, Dynamic };

struct Policy : RadarPowerState {
    Mode mode = Mode::Collect;
    bool relayInstalled = false;
    float threshold = 0.5f;
    uint32_t minimumOnMs = Config::RadarMinimumOnMs;
    uint32_t maximumOnMs = Config::RadarMaximumOnMs;
    uint32_t minimumOffMs = Config::RadarMinimumOffMs;
    uint32_t auditMs = Config::RadarAuditMs;
    uint32_t requestAt = 0;
    uint32_t lastAudit = 0;
    bool requested = false;
    bool timedOut = false;
    void setMode(Mode value, uint32_t now) {
        mode = value;
        requested = false;
        timedOut = false;
        switchedAt = now;
        lastAudit = now;
        warmFrames = 0;
        if (value == Mode::Csi || value == Mode::Dynamic) state = RadarState::Off;
        else { state = RadarState::Warming; validAfter = now + warmupMs; }
    }
    void tick(uint32_t now) {
        if (mode == Mode::Dynamic && powered() && now - switchedAt >= maximumOnMs) {
            state = RadarState::Off;
            switchedAt = now;
            requested = false;
            timedOut = true;
        }
    }
    bool decide(float confidence, bool csiValid, bool fused, uint32_t now,
                bool forceRequest = false, bool ignoreConfidence = false) {
        bool need = forceRequest || !csiValid || (!ignoreConfidence && confidence < threshold);
        if (mode != Mode::Dynamic) return need;
        bool audit = now - lastAudit >= auditMs;
        if (!powered() && now - switchedAt >= minimumOffMs && (need || audit)) {
            state = RadarState::Warming;
            switchedAt = requestAt = now;
            lastAudit = now;
            validAfter = now + warmupMs;
            warmFrames = 0;
            requested = true;
            timedOut = false;
        } else if (powered() && fused && now - switchedAt >= minimumOnMs) {
            state = RadarState::Off;
            switchedAt = now;
            requested = false;
        }
        return need;
    }
};
}
