#pragma once
#include <Arduino.h>
#include <Wire.h>
#include <cmath>
#include "Ina226Config.h"

class Ina226Monitor {
public:
    uint8_t address = Config::InaAddress;
    double shuntOhms = Config::ShuntOhms;
    double energyJ = 0;
    double chargeC = 0;
    uint32_t failures = 0;
    bool enabled = false;
    bool initialized = false;
    uint32_t lastMs = 0;
    bool previousValid = false;
    double previousPower = 0;
    double previousCurrent = 0;
    const char* initializationError = "NOT_INITIALIZED";
    uint8_t acknowledgedAddresses = 0;
    uint8_t identifiedAddresses = 0;

    struct RegisterRead {
        uint8_t endStatus = 255;
        uint8_t received = 0;
        uint16_t value = 0;
        bool valid = false;
        const char* stage = "NOT_STARTED";
    };

    static RegisterRead readOnce(uint8_t target, uint8_t reg, bool stop) {
        RegisterRead result;
        Wire.beginTransmission(target);
        Wire.write(reg);
        result.endStatus = Wire.endTransmission(stop);
        result.stage = "POINTER_TRANSFER";
        if (result.endStatus != 0) return result;
        result.stage = stop ? "DATA_READ" : "COMBINED_TRANSFER";
        result.received = Wire.requestFrom(target, static_cast<uint8_t>(2));
        if (result.received != 2) return result;
        int high = Wire.read();
        int low = Wire.read();
        result.stage = "BUFFER_READ";
        if (high < 0 || low < 0) return result;
        result.value = (static_cast<uint16_t>(high) << 8) | static_cast<uint16_t>(low);
        result.valid = true;
        result.stage = "OK";
        return result;
    }
    static bool readAt(uint8_t target, uint8_t reg, uint16_t& value) {
        RegisterRead result = readOnce(target, reg, false);
        if (!result.valid) result = readOnce(target, reg, true);
        if (result.valid) value = result.value;
        return result.valid;
    }
    bool read(uint8_t reg, uint16_t& value) { return readAt(address, reg, value); }
    bool begin() {
        initialized = false;
        previousValid = false;
        acknowledgedAddresses = identifiedAddresses = 0;
        bool readFailed = false;
        uint8_t selected = address;
        for (uint8_t candidate = 0x40; candidate <= 0x4F; ++candidate) {
            Wire.beginTransmission(candidate);
            if (Wire.endTransmission() != 0) continue;
            ++acknowledgedAddresses;
            uint16_t manufacturer = 0, die = 0;
            if (!readAt(candidate, 0xFE, manufacturer) || !readAt(candidate, 0xFF, die)) {
                readFailed = true;
                continue;
            }
            if (manufacturer == 0x5449 && (die == 0x2260 || die == 0x2261)) {
                selected = candidate;
                ++identifiedAddresses;
            }
        }
        if (identifiedAddresses != 1) {
            initializationError = identifiedAddresses > 1 ? "MULTIPLE_INA226" :
                !acknowledgedAddresses ? "NO_ACK" : readFailed ? "REGISTER_READ_FAILED" : "ID_MISMATCH";
            return false;
        }
        address = selected;
        Wire.beginTransmission(address);
        Wire.write(0x00);
        Wire.write(0x43);
        Wire.write(0x27);
        initialized = Wire.endTransmission() == 0;
        initializationError = initialized ? "OK" : "CONFIG_WRITE_FAILED";
        return initialized;
    }
    void reset() {
        energyJ = chargeC = 0;
        previousValid = false;
    }
    bool sample(uint32_t now, double& voltage, double& shuntMv, double& current, double& power, bool& clipped) {
        uint16_t shunt = 0, bus = 0;
        bool valid = initialized && read(0x01, shunt) && read(0x02, bus);
        clipped = valid && std::abs(static_cast<int>(static_cast<int16_t>(shunt))) >= 32760;
        valid = valid && !clipped && shuntOhms > 0;
        if (!valid) {
            ++failures;
            previousValid = false;
            voltage = shuntMv = current = power = NAN;
            return false;
        }
        voltage = bus * 0.00125;
        shuntMv = static_cast<int16_t>(shunt) * 0.0025;
        current = shuntMv * 0.001 / shuntOhms;
        power = voltage * current;
        if (previousValid && now - lastMs <= 200) {
            double dt = (now - lastMs) / 1000.0;
            energyJ += (previousPower + power) * 0.5 * dt;
            chargeC += (previousCurrent + current) * 0.5 * dt;
        }
        lastMs = now;
        previousPower = power;
        previousCurrent = current;
        previousValid = true;
        return true;
    }
};
