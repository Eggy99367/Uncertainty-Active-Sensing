#pragma once
#include "SensingCore.h"

namespace Sensing {
struct DynamicMemory {
    bool valid = false;
    uint32_t confirmedAt = 0, lastFusionAt = 0, candidateWindows = 0, changeWindows = 0;
    int candidateLabel = -1;
    float probability[3] = {};
    float baselineCsi[3] = {};
    float baselineAmplitude = 0, baselineRssi = 0;

    static bool finiteProbability(const float* values) {
        if (!values) return false;
        float sum = 0;
        for (int i = 0; i < 3; ++i) {
            if (!std::isfinite(values[i]) || values[i] < 0 || values[i] > 1) return false;
            sum += values[i];
        }
        return std::fabs(sum - 1.0f) < 0.01f;
    }
    bool current(uint32_t now) const {
        return valid && now - confirmedAt < Config::ConfirmationTtlMs;
    }
    bool needsConfirmation(uint32_t now, bool csiValid) const {
        return !csiValid || !current(now) || now - confirmedAt >= Config::ConfirmationRefreshMs;
    }
    bool observe(uint32_t now, bool csiValid, const float* csi, const float* features,
                 const float* fusion) {
        bool usableCsi = csiValid && finiteProbability(csi)
            && std::isfinite(features[0]) && std::isfinite(features[6]);
        if (usableCsi && current(now)) {
            float distance = 0;
            for (int i = 0; i < 3; ++i) distance += std::fabs(csi[i] - baselineCsi[i]) * 0.5f;
            float amplitudeChange = std::fabs(features[0] - baselineAmplitude)
                / std::fmax(1.0f, std::fabs(baselineAmplitude));
            bool changed = distance >= Config::CsiProbabilityChange
                || amplitudeChange >= Config::CsiAmplitudeChange
                || std::fabs(features[6] - baselineRssi) >= Config::CsiRssiChangeDb;
            changeWindows = changed ? changeWindows + 1 : 0;
            if (changeWindows >= Config::CsiChangeWindows) valid = false;
        } else {
            changeWindows = 0;
        }
        if (!usableCsi || !finiteProbability(fusion)) {
            candidateWindows = 0;
            candidateLabel = -1;
            return false;
        }
        int selected = 0;
        for (int i = 1; i < 3; ++i) if (fusion[i] > fusion[selected]) selected = i;
        if (selected != candidateLabel || now - lastFusionAt != WindowMs) candidateWindows = 0;
        candidateLabel = selected;
        lastFusionAt = now;
        ++candidateWindows;
        if (candidateWindows < Config::FusionConfirmWindows) return false;
        for (int i = 0; i < 3; ++i) {
            probability[i] = fusion[i];
            baselineCsi[i] = csi[i];
        }
        baselineAmplitude = features[0];
        baselineRssi = features[6];
        confirmedAt = now;
        valid = true;
        changeWindows = 0;
        return true;
    }
};
}
