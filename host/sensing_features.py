import csv
import math
from collections import Counter, deque
from dataclasses import dataclass, field

import numpy as np

from select_posture_features import CSI, RADAR
from sensing_config import FEATURE_VERSION, in_roi


WINDOW_MS = 2000
FEATURES = CSI + RADAR
LABELS = ("EMPTY", "SITTING", "LYING")


def csi_amplitude(iq, invalid):
    values = np.asarray(iq, dtype=np.int16)
    if invalid not in (0, 1) or len(values) % 2 or len(values) > 640:
        raise ValueError("Invalid CSI length or flag")
    if np.any((values < -128) | (values > 127)):
        raise ValueError("CSI values outside int8 range")
    values = values[4 if invalid else 0:]
    if not len(values):
        raise ValueError("No valid CSI pairs")
    pairs = values.reshape(-1, 2).astype(np.float64)
    return float(np.hypot(pairs[:, 0], pairs[:, 1]).mean())


def average(values):
    return float(np.mean(values)) if values else math.nan


def deviation(values):
    return float(np.std(values, ddof=1)) if len(values) > 1 else math.nan


@dataclass
class FeatureWindow:
    epoch: int
    start_ms: int
    labels: set = field(default_factory=set)
    rounds: set = field(default_factory=set)
    amplitudes: list = field(default_factory=list)
    variances: list = field(default_factory=list)
    rssi: list = field(default_factory=list)
    hits: list = field(default_factory=list)
    frames: int = 0
    roi_frames: int = 0
    host_start: str = ""

    def mark(self, stage, round_id, host):
        self.labels.add(stage)
        self.rounds.add(round_id)
        if not self.host_start:
            self.host_start = host

    def frame(self, targets):
        self.frames += 1
        hits = [t for t in targets if t[5] and in_roi(t[0], t[1])]
        self.roi_frames += bool(hits)
        self.hits.extend(hits)

    def row(self):
        distances = [math.hypot(t[0], t[1]) for t in self.hits]
        values = [average(self.amplitudes), deviation(self.amplitudes),
                  min(self.amplitudes, default=math.nan), max(self.amplitudes, default=math.nan),
                  average(self.variances), deviation(self.variances), average(self.rssi), deviation(self.rssi),
                  self.roi_frames / self.frames if self.frames else math.nan, len(self.hits),
                  average(distances), deviation(distances), min(distances, default=math.nan),
                  average([t[0] for t in self.hits]), average([t[1] for t in self.hits]),
                  average([abs(t[2]) for t in self.hits]), average([t[3] for t in self.hits])]
        stage = next(iter(self.labels)) if len(self.labels) == 1 else "MIXED"
        round_id = next(iter(self.rounds)) if len(self.rounds) == 1 else -1
        return {"epoch": self.epoch, "window": self.start_ms // WINDOW_MS,
                "window_start_ms": self.start_ms, "window_end_ms": self.start_ms + WINDOW_MS,
                "host_start": self.host_start, "stage": stage, "round": round_id,
                "csi_samples": len(self.amplitudes), "radar_frames": self.frames,
                "quality_ok": len(self.amplitudes) >= 10 and self.frames >= 10
                              and stage in LABELS and round_id >= 0,
                "feature_version": FEATURE_VERSION, **dict(zip(FEATURES, values))}


class FeatureBuilder:
    def __init__(self):
        self.windows = {}
        self.rolling = deque(maxlen=20)
        self.pending = {}
        self.epoch = 0
        self.boot = None
        self.latest_ms = None
        self.epoch_latest = {}
        self.closed_windows = set()
        self.counts = Counter()

    def reset(self):
        self.epoch += 1
        self.latest_ms = None
        self.rolling.clear()
        self.pending.clear()

    def feed(self, line, stage, round_id, host=""):
        try:
            fields = next(csv.reader([line]))
            if not fields:
                return
            if fields[0] == "STATUS" and len(fields) >= 3:
                if fields[1] == "BOOT":
                    if self.boot is not None:
                        self.reset()
                    self.boot = fields[2]
                if fields[1] == "MODE":
                    self.reset()
                return
            if fields[0] == "FEATURES" and len(fields) == 22:
                self.closed_windows.add((self.epoch, int(fields[2]) // WINDOW_MS))
                return
            if fields[0] not in ("CSI_DATA", "RADAR_DATA"):
                if fields[0] not in ("STATUS", "FEATURES", "PRED", "POWER", "EVENT", "ERROR"):
                    self.counts["unknown"] += 1
                return
            if (fields[0] == "CSI_DATA" and len(fields) != 6) or (fields[0] == "RADAR_DATA" and len(fields) != 8):
                raise ValueError("Invalid field count")
            ms = int(fields[1])
            if not 0 <= ms <= 0xFFFFFFFF:
                raise ValueError("Invalid device timestamp")
            if self.latest_ms is not None and ms + 10000 < self.latest_ms:
                self.reset()
                self.counts["device_resets_or_wraps"] += 1
            self.latest_ms = max(ms, self.latest_ms if self.latest_ms is not None else ms)
            self.epoch_latest[self.epoch] = self.latest_ms
            key = (self.epoch, ms // WINDOW_MS)
            if key not in self.windows:
                self.windows[key] = FeatureWindow(self.epoch, ms // WINDOW_MS * WINDOW_MS)
            window = self.windows[key]
            window.mark(stage, int(round_id), host)
            if fields[0] == "CSI_DATA":
                signal, length, invalid = map(int, fields[2:5])
                iq = [int(value) for value in fields[5].split()]
                if length != len(iq) or not -128 <= signal <= 127:
                    raise ValueError("Invalid CSI length")
                amplitude = csi_amplitude(iq, invalid)
                self.rolling.append(amplitude)
                window.amplitudes.append(amplitude)
                window.variances.append(float(np.var(self.rolling)))
                window.rssi.append(signal)
                self.counts["csi"] += 1
            else:
                target, x, y, speed, resolution, detected = map(int, fields[2:])
                if (target not in (1, 2, 3) or detected not in (0, 1) or not 0 <= resolution <= 65535
                        or any(abs(v) > 32767 for v in (x, y, speed))):
                    raise ValueError("Invalid radar target")
                frame_key = (self.epoch, ms)
                targets = self.pending.setdefault(frame_key, {})
                if target in targets:
                    self.counts["duplicate_radar_slots"] += 1
                    self.pending.pop(frame_key)
                    return
                targets[target] = (x, y, speed, resolution, target, detected)
                if len(targets) == 3:
                    window.frame(list(targets.values()))
                    self.pending.pop(frame_key)
                    self.counts["complete_radar_frames"] += 1
                if len(self.pending) > 100:
                    oldest = next(iter(self.pending))
                    self.pending.pop(oldest)
                    self.counts["incomplete_radar_frames"] += 1
        except (ValueError, IndexError, csv.Error, OverflowError):
            self.counts["bad_packets"] += 1

    def rows(self):
        result = []
        for key in sorted(self.windows):
            row = self.windows[key].row()
            complete = key in self.closed_windows or row["window_end_ms"] <= self.epoch_latest.get(key[0], -1)
            row["complete_window"] = complete
            row["quality_ok"] = row["quality_ok"] and complete
            result.append(row)
        return result
