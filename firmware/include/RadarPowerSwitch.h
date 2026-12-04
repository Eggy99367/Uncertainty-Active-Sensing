#pragma once
#include <Arduino.h>
#include "RadarHardwareConfig.h"

namespace Sensing {
class RadarPowerSwitch {
    HardwareSerial& serial;
    bool on = false;
public:
    explicit RadarPowerSwitch(HardwareSerial& port) : serial(port) {}
    bool powered() const { return on; }
    bool set(bool requestedOn, bool relayInstalled) {
        bool desired = !relayInstalled || requestedOn;
        if (desired == on) return false;
        if (desired) {
            if (relayInstalled) digitalWrite(Config::RelayPin, Config::RelayActiveHigh ? HIGH : LOW);
            serial.begin(Config::RadarBaud, SERIAL_8N1, Config::RadarRx, Config::RadarTx);
        } else {
            serial.end();
            pinMode(Config::RadarRx, INPUT);
            pinMode(Config::RadarTx, INPUT);
            digitalWrite(Config::RelayPin, Config::RelayActiveHigh ? LOW : HIGH);
        }
        on = desired;
        return true;
    }
};
}
