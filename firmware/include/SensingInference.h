#pragma once
#include <cstring>
#include "SensingFeatures.h"

#if __has_include("generated/csi_model.h") && __has_include("generated/fusion_model.h") && __has_include("generated/model_config.h")
#define SENSING_MODELS 1
#include "generated/csi_model.h"
#include "generated/fusion_model.h"
#include "generated/model_config.h"
#else
#define SENSING_MODELS 0
#endif

namespace Sensing {
inline bool modelsCompatible() {
#if SENSING_MODELS
    if (std::strcmp(EmbeddedConfig::FeatureVersion, FeatureVersion) != 0
        || EmbeddedConfig::WindowMs != WindowMs
        || EmbeddedCsi::kInputCount != 8 || EmbeddedFusion::kInputCount != FeatureCount
        || EmbeddedCsi::kClassCount != 3 || EmbeddedFusion::kClassCount != 3
        || EmbeddedConfig::Roi[0] != Config::RoiXMin || EmbeddedConfig::Roi[1] != Config::RoiXMax
        || EmbeddedConfig::Roi[2] != Config::RoiYMin || EmbeddedConfig::Roi[3] != Config::RoiYMax) return false;
    for (int i = 0; i < 3; ++i) {
        if (std::strcmp(EmbeddedCsi::kLabels[i], EmbeddedFusion::kLabels[i]) != 0) return false;
    }
    return true;
#else
    return false;
#endif
}

inline int classIndex(const float* probability) {
    int result = 0;
    for (int i = 1; i < 3; ++i) if (probability[i] > probability[result]) result = i;
    return result;
}

inline void predictCsi(const float* features, float* probability) {
#if SENSING_MODELS
    EmbeddedCsi::predict(features, probability);
#else
    for (int i = 0; i < 3; ++i) probability[i] = missing();
#endif
}

inline void predictFusion(const float* features, float* probability) {
#if SENSING_MODELS
    EmbeddedFusion::predict(features, probability);
#else
    for (int i = 0; i < 3; ++i) probability[i] = missing();
#endif
}
}
