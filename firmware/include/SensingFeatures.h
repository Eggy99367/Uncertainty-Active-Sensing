#pragma once
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include "SensingFeatureConfig.h"

namespace Sensing {
constexpr uint32_t WindowMs = 2000;
constexpr int FeatureCount = 17;
constexpr const char* FeatureVersion = Config::FeatureVersion;
inline double missing() { return std::numeric_limits<double>::quiet_NaN(); }

struct Stats {
    uint32_t count = 0;
    double mean = 0;
    double m2 = 0;
    double minimum = INFINITY;
    double maximum = -INFINITY;
    void add(double value) {
        ++count;
        double delta = value - mean;
        mean += delta / count;
        m2 += delta * (value - mean);
        if (value < minimum) minimum = value;
        if (value > maximum) maximum = value;
    }
    double average() const { return count ? mean : missing(); }
    double deviation() const { return count > 1 ? std::sqrt(std::fmax(0.0, m2 / (count - 1))) : missing(); }
};

struct RollingAmplitude {
    double values[20] = {};
    size_t count = 0;
    size_t next = 0;
    double add(double value) {
        values[next] = value;
        next = (next + 1) % 20;
        if (count < 20) ++count;
        Stats stats;
        for (size_t i = 0; i < count; ++i) stats.add(values[i]);
        return std::fmax(0.0, stats.m2 / stats.count);
    }
};

struct Target {
    int16_t x = 0;
    int16_t y = 0;
    int16_t speed = 0;
    uint16_t resolution = 0;
    bool detected = false;
};

inline double amplitude(const int8_t* iq, size_t length, bool invalid) {
    size_t begin = invalid ? 4 : 0;
    if (length % 2 || length <= begin) return missing();
    double total = 0;
    for (size_t i = begin; i < length; i += 2) {
        total += std::hypot(static_cast<double>(iq[i]), static_cast<double>(iq[i + 1]));
    }
    return total / ((length - begin) / 2);
}

struct Window {
    uint32_t start = 0;
    Stats amp, variance, rssi, distance, x, y, speed, resolution;
    uint32_t radarFrames = 0;
    uint32_t roiFrames = 0;
    uint32_t hits = 0;
    void csi(double value, double rollingVariance, int signal) {
        amp.add(value);
        variance.add(rollingVariance);
        rssi.add(signal);
    }
    void radar(const Target* targets) {
        ++radarFrames;
        bool hit = false;
        for (int i = 0; i < 3; ++i) {
            const Target& target = targets[i];
            if (!target.detected || target.x < Config::RoiXMin || target.x > Config::RoiXMax
                    || target.y < Config::RoiYMin || target.y > Config::RoiYMax) continue;
            hit = true;
            ++hits;
            distance.add(std::hypot(static_cast<double>(target.x), static_cast<double>(target.y)));
            x.add(target.x);
            y.add(target.y);
            speed.add(std::abs(static_cast<int>(target.speed)));
            resolution.add(target.resolution);
        }
        if (hit) ++roiFrames;
    }
    void features(float* result) const {
        result[0] = amp.average();
        result[1] = amp.deviation();
        result[2] = amp.count ? amp.minimum : missing();
        result[3] = amp.count ? amp.maximum : missing();
        result[4] = variance.average();
        result[5] = variance.deviation();
        result[6] = rssi.average();
        result[7] = rssi.deviation();
        result[8] = radarFrames ? static_cast<double>(roiFrames) / radarFrames : missing();
        result[9] = hits;
        result[10] = distance.average();
        result[11] = distance.deviation();
        result[12] = distance.count ? distance.minimum : missing();
        result[13] = x.average();
        result[14] = y.average();
        result[15] = speed.average();
        result[16] = resolution.average();
    }
};

}
