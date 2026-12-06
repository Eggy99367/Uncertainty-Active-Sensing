#include <Arduino.h>
#include <WiFi.h>
#include <ESP32Ping.h>
#include <esp_wifi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include "SensingConfig.h"
#include "SensingCore.h"
#include "Ina226Monitor.h"
#include "DynamicMemory.h"

#include "SensingInference.h"
#include "RadarPowerSwitch.h"

HardwareSerial radar(2);
Sensing::RadarPowerSwitch radarPower(radar);
struct CsiPacket {
    uint32_t timestamp;
    int8_t rssi;
    uint16_t length;
    bool invalid;
    int8_t iq[640];
};
QueueHandle_t csiQueue;
volatile uint32_t csiDropped = 0;
uint32_t latePackets = 0, bootId = 0, radarOnTotal = 0, previousTick = 0;
bool modelsReady = false, csiReady = false, rawEnabled = true, uartPowered = false;
bool resultLedActive = false;
uint32_t resultLedStartedAt = 0;
Sensing::Policy policy;
Sensing::DynamicMemory dynamicMemory;
Sensing::Window window;
Sensing::RollingAmplitude rolling;
Ina226Monitor monitor;
uint8_t radarBytes[30];
size_t radarIndex = 0;

const char* modeName() {
    switch (policy.mode) {
        case Sensing::Mode::Collect: return "COLLECT";
        case Sensing::Mode::Shadow: return "SHADOW";
        case Sensing::Mode::Csi: return "CSI";
        case Sensing::Mode::Fusion: return "FUSION";
        case Sensing::Mode::Dynamic: return "DYNAMIC";
    }
    return "UNKNOWN";
}

const char* radarName() {
    if (policy.state == Sensing::RadarState::Off) return "OFF";
    return policy.state == Sensing::RadarState::Warming ? "WARMING" : "ACTIVE";
}

bool validateModels() {
    return Sensing::modelsCompatible();
}

void applyPower() {
    bool desired = !policy.relayInstalled || policy.powered();
    digitalWrite(Config::RadarLedPin, policy.mode == Sensing::Mode::Dynamic && desired ? HIGH : LOW);
    if (!radarPower.set(desired, policy.relayInstalled)) return;
    radarIndex = 0;
    uartPowered = desired;
    Serial.printf("EVENT,%lu,%lu,RADAR_POWER,%d\n", static_cast<unsigned long>(bootId),
                  static_cast<unsigned long>(millis()), desired ? 1 : 0);
}

void csiCallback(void*, wifi_csi_info_t* info) {
    if (!info || !info->buf || !csiQueue) return;
    if (info->len > 640 || info->len % 2) { csiDropped = csiDropped + 1; return; }
    CsiPacket packet{};
    packet.timestamp = millis();
    packet.rssi = info->rx_ctrl.rssi;
    packet.length = info->len;
    packet.invalid = info->first_word_invalid;
    memcpy(packet.iq, info->buf, packet.length);
    if (xQueueSend(csiQueue, &packet, 0) != pdTRUE) csiDropped = csiDropped + 1;
}

void pingTask(void*) {
    while (true) {
        if (WiFi.status() == WL_CONNECTED) Ping.ping(WiFi.gatewayIP(), 1);
        vTaskDelay(pdMS_TO_TICKS(Config::PingIntervalMs));
    }
}

int largest(const float* values) {
    return Sensing::classIndex(values);
}

void displayState(const char* label, const char* source) {
    bool valid = strcmp(source, "CSI") == 0 || strcmp(source, "FUSION") == 0
        || strcmp(source, "FUSION_HELD") == 0;
    digitalWrite(Config::EmptyLedPin, LOW);
    digitalWrite(Config::SittingLedPin, LOW);
    digitalWrite(Config::LyingLedPin, LOW);
    if (!valid) return;
    if (strcmp(label, "EMPTY") == 0) digitalWrite(Config::EmptyLedPin, HIGH);
    else if (strcmp(label, "SITTING") == 0) digitalWrite(Config::SittingLedPin, HIGH);
    else if (strcmp(label, "LYING") == 0) digitalWrite(Config::LyingLedPin, HIGH);
}

void closeWindow(uint32_t now) {
    float values[17], outputProbability[3] = {NAN, NAN, NAN};
    window.features(values);
    bool csiValid = window.amp.count >= 10;
    const char* csiLabel = "UNKNOWN";
    const char* label = "UNKNOWN";
    const char* source = "INVALID";
    float confidence = 0;
    bool fused = false;
    bool confirmed = false;
    uint32_t requestAge = policy.requested ? now - policy.requestAt : 0;
    uint32_t began = micros();
#if SENSING_MODELS
    float csiProbability[3] = {NAN, NAN, NAN};
    bool radarValid = policy.radarUsable(window.start, window.radarFrames);
    if (modelsReady && csiValid && policy.mode != Sensing::Mode::Collect) {
        Sensing::predictCsi(values, csiProbability);
        int selected = largest(csiProbability);
        csiLabel = EmbeddedCsi::kLabels[selected];
        confidence = csiProbability[selected];
        memcpy(outputProbability, csiProbability, sizeof(outputProbability));
        label = csiLabel;
        source = "CSI";
        bool useFusion = policy.mode == Sensing::Mode::Fusion || policy.mode == Sensing::Mode::Dynamic
            || policy.mode == Sensing::Mode::Shadow;
        if (useFusion && radarValid) {
            Sensing::predictFusion(values, outputProbability);
            label = EmbeddedFusion::kLabels[largest(outputProbability)];
            source = "FUSION";
            fused = true;
        } else if (useFusion && (confidence < policy.threshold || policy.mode == Sensing::Mode::Fusion)) source = "CSI_PENDING";
    }
#endif
    if (policy.mode == Sensing::Mode::Dynamic) {
#if SENSING_MODELS
        confirmed = dynamicMemory.observe(now, csiValid, csiProbability, values,
                                          fused ? outputProbability : nullptr);
        if (!fused && dynamicMemory.current(now)) {
            memcpy(outputProbability, dynamicMemory.probability, sizeof(outputProbability));
            label = EmbeddedFusion::kLabels[largest(outputProbability)];
            source = "FUSION_HELD";
        } else if (!fused) {
            label = "UNKNOWN";
            for (float& value : outputProbability) value = NAN;
            source = "RADAR_PENDING";
        }
#endif
    }
    uint32_t inferenceUs = micros() - began;
#if SENSING_MODELS
    if (confirmed) Serial.printf("EVENT,%lu,%lu,RADAR_CONFIRMED,%s\n",
        static_cast<unsigned long>(bootId), static_cast<unsigned long>(now),
        EmbeddedFusion::kLabels[largest(dynamicMemory.probability)]);
#endif
    if (policy.mode == Sensing::Mode::Collect) source = "COLLECT";
    displayState(label, source);
#if SENSING_MODELS
    if ((strcmp(source, "RADAR_PENDING") == 0 || strcmp(source, "CSI_PENDING") == 0)
        && modelsReady && csiValid && Sensing::DynamicMemory::finiteProbability(csiProbability)) {
        displayState(csiLabel, "CSI");
    }
#endif
    bool dynamic = policy.mode == Sensing::Mode::Dynamic;
    bool need = policy.decide(confidence, csiValid, dynamic ? confirmed : fused, now,
                             dynamic && dynamicMemory.needsConfirmation(now, csiValid), dynamic);
    Serial.printf("FEATURES,%lu,%lu,%lu,%lu", static_cast<unsigned long>(bootId), static_cast<unsigned long>(window.start),
                  static_cast<unsigned long>(window.amp.count), static_cast<unsigned long>(window.radarFrames));
    for (float value : values) Serial.printf(",%.9g", static_cast<double>(value));
    Serial.println();
    Serial.printf("PRED,%lu,%lu,%lu,%s,%s,%s,%s,%.7f,%d,%lu,%lu,%lu,%s,%.7f,%.7f,%.7f,%.7f,%lu,%d\n",
        static_cast<unsigned long>(bootId), static_cast<unsigned long>(now), static_cast<unsigned long>(window.start),
        modeName(), radarName(), source, label, static_cast<double>(outputProbability[largest(outputProbability)]),
        need ? 1 : 0, static_cast<unsigned long>(inferenceUs), static_cast<unsigned long>(window.amp.count),
        static_cast<unsigned long>(window.radarFrames), csiLabel, static_cast<double>(confidence),
        static_cast<double>(outputProbability[0]), static_cast<double>(outputProbability[1]), static_cast<double>(outputProbability[2]),
        static_cast<unsigned long>(requestAge), fused && requestAge > Config::ResponseTargetMs ? 1 : 0);
    if (policy.mode != Sensing::Mode::Collect) {
        resultLedStartedAt = millis();
        resultLedActive = true;
        digitalWrite(Config::ResultLedPin, HIGH);
    }
    applyPower();
}

bool advance(uint32_t timestamp) {
    if (static_cast<int32_t>(timestamp - window.start) < 0) { ++latePackets; return false; }
    while (timestamp - window.start >= Sensing::WindowMs) {
        closeWindow(window.start + Sensing::WindowMs);
        uint32_t next = window.start + Sensing::WindowMs;
        window = Sensing::Window{};
        window.start = next;
    }
    return true;
}

int16_t signedMagnitude(uint8_t lo, uint8_t hi) {
    uint16_t raw = static_cast<uint16_t>(lo) | (static_cast<uint16_t>(hi) << 8);
    return raw & 0x8000 ? static_cast<int16_t>(raw & 0x7FFF) : -static_cast<int16_t>(raw & 0x7FFF);
}

void radarFrame() {
    uint32_t now = millis();
    Sensing::Target targets[3];
    for (int i = 0; i < 3; ++i) {
        int offset = 4 + i * 8;
        auto& target = targets[i];
        target.x = signedMagnitude(radarBytes[offset], radarBytes[offset + 1]);
        target.y = signedMagnitude(radarBytes[offset + 2], radarBytes[offset + 3]);
        target.speed = signedMagnitude(radarBytes[offset + 4], radarBytes[offset + 5]);
        target.resolution = radarBytes[offset + 6] | (static_cast<uint16_t>(radarBytes[offset + 7]) << 8);
        target.detected = target.x || target.y || target.speed || target.resolution;
        if (rawEnabled) Serial.printf("RADAR_DATA,%lu,%d,%d,%d,%d,%u,%d\n", static_cast<unsigned long>(now),
            i + 1, target.x, target.y, target.speed, target.resolution, target.detected ? 1 : 0);
    }
    policy.frame(now);
    if (advance(now)) window.radar(targets);
}

void processRadar() {
    if (!uartPowered) return;
    while (radar.available()) {
        uint8_t value = radar.read();
        if (radarIndex == 0 && value != 0xAA) continue;
        radarBytes[radarIndex++] = value;
        if (radarIndex == 2 && value != 0xFF) radarIndex = value == 0xAA ? 1 : 0;
        else if (radarIndex == 3 && value != 0x03) radarIndex = 0;
        else if (radarIndex == 4 && value != 0x00) radarIndex = 0;
        else if (radarIndex == 30) {
            if (radarBytes[28] == 0x55 && radarBytes[29] == 0xCC) radarFrame();
            radarIndex = 0;
        }
    }
}

void resetWindows() {
    resultLedActive = false;
    digitalWrite(Config::ResultLedPin, LOW);
    displayState("UNKNOWN", "INVALID");
    xQueueReset(csiQueue);
    rolling = Sensing::RollingAmplitude{};
    dynamicMemory = Sensing::DynamicMemory{};
    window = Sensing::Window{};
    window.start = millis() / Sensing::WindowMs * Sensing::WindowMs;
}

void command(char* text) {
    if (strncmp(text, "MODE,", 5) == 0) {
        const char* value = text + 5;
        Sensing::Mode mode;
        if (strcmp(value, "COLLECT") == 0) mode = Sensing::Mode::Collect;
        else if (strcmp(value, "SHADOW") == 0) mode = Sensing::Mode::Shadow;
        else if (strcmp(value, "CSI") == 0) mode = Sensing::Mode::Csi;
        else if (strcmp(value, "FUSION") == 0) mode = Sensing::Mode::Fusion;
        else if (strcmp(value, "DYNAMIC") == 0) mode = Sensing::Mode::Dynamic;
        else { Serial.println("ERROR,MODE,UNKNOWN"); return; }
        if (mode != Sensing::Mode::Collect && !modelsReady) { Serial.println("ERROR,MODE,MODELS_NOT_READY"); return; }
        if ((mode == Sensing::Mode::Csi || mode == Sensing::Mode::Dynamic) && !policy.relayInstalled) {
            Serial.println("ERROR,MODE,RELAY_NOT_ENABLED"); return;
        }
        policy.setMode(mode, millis());
        rawEnabled = mode == Sensing::Mode::Collect;
        resetWindows();
        applyPower();
        monitor.reset();
        Serial.printf("STATUS,MODE,%s\n", modeName());
    } else if (strcmp(text, "RADAR,ON") == 0 || strcmp(text, "RADAR,OFF") == 0) {
        if (!policy.relayInstalled || policy.mode != Sensing::Mode::Collect) {
            Serial.println("ERROR,RADAR,REQUIRES_COLLECT_AND_RELAY"); return;
        }
        bool on = strcmp(text, "RADAR,ON") == 0;
        policy.switchedAt = millis();
        policy.validAfter = policy.switchedAt + policy.warmupMs;
        policy.warmFrames = 0;
        policy.state = on ? Sensing::RadarState::Warming : Sensing::RadarState::Off;
        applyPower();
        Serial.printf("STATUS,RADAR,%s,%lu\n", on ? "ON" : "OFF", static_cast<unsigned long>(policy.switchedAt));
    } else if (strcmp(text, "SET,RELAY,1") == 0) {
        policy.relayInstalled = true;
        digitalWrite(Config::RelayPin, Config::RelayActiveHigh ? uartPowered : !uartPowered);
        Serial.println("STATUS,RELAY,1");
    } else if (strcmp(text, "SET,INA,1") == 0) {
        monitor.enabled = monitor.begin();
        Serial.printf("STATUS,INA,DETAIL,%s,0x%02X,%u,%u\n", monitor.initializationError,
                      monitor.address, monitor.acknowledgedAddresses, monitor.identifiedAddresses);
        if (monitor.enabled) Serial.println("STATUS,INA,1");
        else Serial.printf("ERROR,INA,%s\n", monitor.initializationError);
    } else if (strncmp(text, "SET,THRESHOLD,", 14) == 0) {
        char* end = nullptr;
        float value = strtof(text + 14, &end);
        if (!end || *end || !std::isfinite(value) || value < 0 || value > 1) { Serial.println("ERROR,THRESHOLD,RANGE"); return; }
        policy.threshold = value;
        Serial.printf("STATUS,THRESHOLD,%.6f\n", static_cast<double>(value));
    } else if (strcmp(text, "SET,RAW,1") == 0 || strcmp(text, "SET,RAW,0") == 0) {
        rawEnabled = text[8] == '1';
        Serial.printf("STATUS,RAW,%d\n", rawEnabled ? 1 : 0);
    } else if (strcmp(text, "RESET,ENERGY") == 0) {
        monitor.reset();
        Serial.println("STATUS,ENERGY,RESET");
    } else if (strcmp(text, "GET,STATUS") == 0) {
        const char* modelId = "NONE";
#if SENSING_MODELS
        modelId = EmbeddedConfig::ModelId;
#endif
        Serial.printf("STATUS,POLICY,%s,%lu,%lu,%lu,%lu,%.6f,%.6f,%.6f,%lu,%lu,%lu,%lu\n",
                      Config::DynamicPolicyVersion,
                      static_cast<unsigned long>(Config::ConfirmationTtlMs),
                      static_cast<unsigned long>(Config::ConfirmationRefreshMs),
                      static_cast<unsigned long>(Config::FusionConfirmWindows),
                      static_cast<unsigned long>(Config::CsiChangeWindows),
                      static_cast<double>(Config::CsiProbabilityChange),
                      static_cast<double>(Config::CsiAmplitudeChange),
                      static_cast<double>(Config::CsiRssiChangeDb),
                      static_cast<unsigned long>(policy.auditMs),
                      static_cast<unsigned long>(policy.minimumOnMs),
                      static_cast<unsigned long>(policy.maximumOnMs),
                      static_cast<unsigned long>(policy.minimumOffMs));
        Serial.printf("STATUS,CONFIG,%lu,%s,%s,%d,%d,%d,%s,%.6f,%s,READY\n", static_cast<unsigned long>(bootId),
                      modeName(), radarName(), policy.relayInstalled, monitor.enabled, modelsReady,
                      Sensing::FeatureVersion, static_cast<double>(policy.threshold), modelId);
    } else Serial.println("ERROR,COMMAND,UNKNOWN");
}

void processCommands() {
    static char buffer[96];
    static size_t length = 0;
    static bool discard = false;
    while (Serial.available()) {
        char value = Serial.read();
        if (value == '\r') continue;
        if (value == '\n') {
            if (!discard && length) { buffer[length] = 0; command(buffer); }
            length = 0;
            discard = false;
        } else if (!discard) {
            if (length < sizeof(buffer) - 1) buffer[length++] = value;
            else { discard = true; Serial.println("ERROR,COMMAND,TOO_LONG"); }
        }
    }
}

void setup() {
    Serial.begin(Config::SerialBaud);
    pinMode(Config::EmptyLedPin, OUTPUT);
    pinMode(Config::SittingLedPin, OUTPUT);
    pinMode(Config::LyingLedPin, OUTPUT);
    pinMode(Config::RadarLedPin, OUTPUT);
    pinMode(Config::ResultLedPin, OUTPUT);
    digitalWrite(Config::ResultLedPin, LOW);
    digitalWrite(Config::RadarLedPin, LOW);
    displayState("UNKNOWN", "INVALID");
    pinMode(Config::RelayPin, OUTPUT);
    digitalWrite(Config::RelayPin, Config::RelayActiveHigh ? LOW : HIGH);
    bootId = esp_random();
    csiQueue = xQueueCreate(48, sizeof(CsiPacket));
    if (!csiQueue) { Serial.println("ERROR,QUEUE,ALLOCATION"); abort(); }
    policy.relayInstalled = Config::RelayInstalled;
    policy.warmupMs = Config::RadarWarmupMs;
    policy.minimumOnMs = Config::RadarMinimumOnMs;
    policy.maximumOnMs = Config::RadarMaximumOnMs;
    policy.minimumOffMs = Config::RadarMinimumOffMs;
    policy.auditMs = Config::RadarAuditMs;
    modelsReady = validateModels();
#if SENSING_MODELS
    if (modelsReady) policy.threshold = EmbeddedConfig::Threshold;
#endif
    policy.setMode(Sensing::Mode::Collect, millis());
    Wire.begin(Config::Sda, Config::Scl);
    Wire.setTimeOut(20);
    monitor.address = Config::InaAddress;
    monitor.shuntOhms = Config::ShuntOhms;
    if (Config::InaEnabled) monitor.enabled = monitor.begin();
    applyPower();
    resetWindows();
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false);
    WiFi.setAutoReconnect(true);
    WiFi.begin(Config::WifiSsid, Config::WifiPassword);
    if (xTaskCreate(pingTask, "sensing_ping", 4096, nullptr, 1, nullptr) != pdPASS) Serial.println("ERROR,PING,TASK_ALLOCATION");
    previousTick = millis();
    Serial.printf("STATUS,BOOT,%lu,%s,%d\n", static_cast<unsigned long>(bootId), Sensing::FeatureVersion, modelsReady);
}

void loop() {
    processCommands();
    if (WiFi.status() == WL_CONNECTED && !csiReady) {
        wifi_csi_config_t config{};
        config.lltf_en = config.htltf_en = config.stbc_htltf2_en = true;
        config.ltf_merge_en = true;
        esp_err_t a = esp_wifi_set_csi_rx_cb(csiCallback, nullptr);
        esp_err_t b = esp_wifi_set_csi_config(&config);
        esp_err_t c = esp_wifi_set_csi(true);
        csiReady = a == ESP_OK && b == ESP_OK && c == ESP_OK;
        Serial.printf("STATUS,CSI_INIT,%d,%d,%d\n", a, b, c);
    }
    CsiPacket packet;
    int processed = 0;
    while (processed++ < 48 && xQueueReceive(csiQueue, &packet, 0) == pdTRUE) {
        double value = Sensing::amplitude(packet.iq, packet.length, packet.invalid);
        if (!std::isfinite(value)) continue;
        double variance = rolling.add(value);
        if (advance(packet.timestamp)) window.csi(value, variance, packet.rssi);
        if (rawEnabled) {
            Serial.printf("CSI_DATA,%lu,%d,%u,%d,\"", static_cast<unsigned long>(packet.timestamp), packet.rssi,
                          packet.length, packet.invalid ? 1 : 0);
            for (uint16_t i = 0; i < packet.length; ++i) {
                if (i) Serial.write(' ');
                Serial.print(static_cast<int>(packet.iq[i]));
            }
            Serial.println('"');
        }
    }
    processRadar();
    uint32_t now = millis();
    if (uartPowered) radarOnTotal += now - previousTick;
    previousTick = now;
    policy.tick(now);
    applyPower();
    advance(now);
    static uint32_t lastPower = 0, lastStatus = 0;
    if (monitor.enabled && now - lastPower >= Config::PowerIntervalMs) {
        lastPower = now;
        double voltage, shunt, current, power;
        bool clipped;
        bool valid = monitor.sample(now, voltage, shunt, current, power, clipped);
        Serial.printf("POWER,%lu,%lu,%.6f,%.6f,%.7f,%.7f,%.8f,%d,%d,%s,%d\n",
            static_cast<unsigned long>(bootId), static_cast<unsigned long>(now), voltage, shunt, current,
            power, monitor.energyJ, valid ? 1 : 0, clipped ? 1 : 0, modeName(), uartPowered ? 1 : 0);
    }
    if (now - lastStatus >= 5000) {
        lastStatus = now;
        Serial.printf("STATUS,HEALTH,%lu,%lu,%lu,%lu,%lu,%lu,%s,%lu\n", static_cast<unsigned long>(bootId),
            static_cast<unsigned long>(now), static_cast<unsigned long>(csiDropped), static_cast<unsigned long>(latePackets),
            static_cast<unsigned long>(radarOnTotal), static_cast<unsigned long>(ESP.getFreeHeap()), radarName(), static_cast<unsigned long>(monitor.failures));
    }
    if (resultLedActive && millis() - resultLedStartedAt >= Config::ResultLedPulseMs) {
        digitalWrite(Config::ResultLedPin, LOW);
        resultLedActive = false;
    }
    delay(1);
}
