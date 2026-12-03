import argparse
import csv
import json
import math
import os
import statistics
import tempfile
import time
from collections import deque
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

import serial


HEADERS = {
    "all_packets": ["host_iso", "elapsed_s", "stage", "round", "raw_line"],
    "csi_features": ["host_iso", "elapsed_s", "stage", "round", "esp_ms", "rssi_dbm",
                     "csi_len", "first_word_invalid", "mean_amplitude", "rolling_variance"],
    "radar_targets": ["host_iso", "elapsed_s", "stage", "round", "esp_ms", "target_id",
                      "x_mm", "y_mm", "speed_cm_s", "resolution_mm", "detected", "distance_mm"],
    "radar_presence": ["host_iso", "elapsed_s", "stage", "round", "esp_ms",
                       "raw_targets_in_roi", "filtered_human_present"],
}
STATE_NAMES = {
    "empty": "EMPTY",
    "sitting": "SITTING",
    "lying": "LYING",
}


def parse_state(value):
    try:
        return STATE_NAMES[value.strip().lower()]
    except KeyError:
        raise argparse.ArgumentTypeError("state must be empty, sitting, or lying")


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


class PacketWriter:
    def __init__(self, writers, state):
        self.writers = writers
        self.state = state
        self.counts = {"CSI": 0, "RADAR": 0, "BAD": 0}
        self.history = {key: deque(maxlen=10000) for key in
                        ("csi", "radar_1", "radar_2", "radar_3", "presence")}
        self.reset_stream()

    def reset_stream(self):
        self.amplitudes = deque(maxlen=20)
        self.frame = None
        self.hits = 0
        self.candidate = None
        self.absent = None
        self.present = False

    def finish_frame(self):
        if self.frame is None:
            return
        base, esp_ms = self.frame
        elapsed = base[1]
        if self.hits:
            self.absent = None
            if self.candidate is None:
                self.candidate = elapsed
            if elapsed - self.candidate >= 0.8:
                self.present = True
        else:
            self.candidate = None
            if self.absent is None:
                self.absent = elapsed
            if elapsed - self.absent >= 1.5:
                self.present = False
        self.writers["radar_presence"].writerow(
            base + [esp_ms, self.hits, int(self.present)])
        self.history["presence"].append((elapsed, int(self.present)))
        self.frame = None
        self.hits = 0

    def write(self, line, host, elapsed):
        base = [host, round(elapsed, 4), self.state, 1]
        self.writers["all_packets"].writerow(base + [line])
        try:
            fields = next(csv.reader([line]))
            if fields[0] == "CSI_DATA":
                if len(fields) != 6:
                    raise ValueError("CSI field count")
                esp_ms, rssi, n, invalid = map(int, fields[1:5])
                iq = list(map(int, fields[5].split()))
                if n != len(iq) or n < 4 or n % 2 or invalid not in (0, 1):
                    raise ValueError("CSI length/flag")
                if any(v < -128 or v > 127 for v in iq):
                    raise ValueError("CSI range")
                pairs = list(zip(iq[::2], iq[1::2]))[1 if invalid else 0:]
                amp = statistics.mean(math.hypot(i, q) for i, q in pairs)
                self.amplitudes.append(amp)
                self.writers["csi_features"].writerow(
                    base + [esp_ms, rssi, n, invalid, amp, statistics.pvariance(self.amplitudes)])
                self.history["csi"].append(
                    (elapsed, amp, statistics.pvariance(self.amplitudes), rssi))
                self.counts["CSI"] += 1
            elif fields[0] == "RADAR_DATA":
                if len(fields) != 8:
                    raise ValueError("radar field count")
                esp_ms, target, x, y, speed, resolution, detected = map(int, fields[1:])
                if target not in (1, 2, 3) or detected not in (0, 1):
                    raise ValueError("radar target/flag")
                if self.frame is not None and self.frame[1] != esp_ms:
                    self.finish_frame()
                self.frame = (base, esp_ms)
                if detected and -1000 <= x <= 1000 and 600 <= y <= 2100:
                    self.hits += 1
                self.writers["radar_targets"].writerow(
                    base + [esp_ms, target, x, y, speed, resolution, detected,
                            math.hypot(x, y) if detected else math.nan])
                self.history[f"radar_{target}"].append(
                    (elapsed, math.hypot(x, y) if detected else math.nan))
                self.counts["RADAR"] += 1
                if target == 3:
                    self.finish_frame()
            elif fields[0] != "STATUS":
                raise ValueError("Unknown packet type")
        except (ValueError, IndexError, csv.Error):
            self.counts["BAD"] += 1


class LivePlot:
    def __init__(self, state, window):
        import matplotlib.pyplot as plt

        self.plt = plt
        self.window = window
        self.fig, self.axes = plt.subplots(5, 1, figsize=(12, 10), sharex=True)
        self.fig.suptitle(f"Continuous recording | Label: {state}")
        self.csi_lines = [self.axes[i].plot([], [], linewidth=1)[0] for i in range(3)]
        self.radar_lines = [self.axes[3].plot([], [], linewidth=1, label=f"Target {i}")[0]
                            for i in range(1, 4)]
        self.presence_line, = self.axes[4].step([], [], where="post", linewidth=1)
        for axis, label in zip(self.axes, ["CSI amplitude", "CSI variance (20 samples)",
                                          "RSSI (dBm)", "Radar distance (mm)",
                                          "Presence in bed ROI"]):
            axis.set_ylabel(label)
            axis.grid(alpha=0.25)
        self.axes[3].legend(loc="upper right", ncol=3)
        self.axes[4].set_ylim(-0.1, 1.1)
        self.axes[4].set_yticks([0, 1])
        self.axes[4].set_xlabel("Seconds since recording started")
        self.status = self.fig.text(0.02, 0.015, "Waiting for data", fontsize=9)
        self.fig.tight_layout(rect=(0, 0.04, 1, 0.96))
        self.plt.show(block=False)

    def update(self, packets, elapsed, connected):
        if not self.plt.fignum_exists(self.fig.number):
            return False
        left = max(0, elapsed - self.window)
        csi = [r for r in packets.history["csi"] if r[0] >= left]
        for index, line in enumerate(self.csi_lines, 1):
            line.set_data([r[0] for r in csi], [r[index] for r in csi])
        for target, line in enumerate(self.radar_lines, 1):
            rows = [r for r in packets.history[f"radar_{target}"] if r[0] >= left]
            line.set_data([r[0] for r in rows], [r[1] for r in rows])
        rows = [r for r in packets.history["presence"] if r[0] >= left]
        self.presence_line.set_data([r[0] for r in rows], [r[1] for r in rows])
        for axis in self.axes[:4]:
            axis.relim()
            axis.autoscale_view(scalex=False)
        self.axes[-1].set_xlim(left, max(self.window, elapsed))
        self.status.set_text(f"{'Connected' if connected else 'Disconnected'} | "
                             f"{packets.counts} | Close plot to keep recording without a window")
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()
        return True

    def save(self, folder):
        self.fig.savefig(folder / "live_plot.png", dpi=150)
        self.plt.close(self.fig)


def record(args):
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(
        prefix=f"{datetime.now():%Y%m%d_%H%M%S}_{args.state}_", dir=output)).resolve()
    metadata = {"started_at": timestamp(), "state": args.state,
                "label_source": "command-line --state", "port": args.port, "baud": args.baud,
                "bed_roi_mm": [-1000, 1000, 600, 2100], "status": "recording"}
    metadata_path = folder / "session.json"
    metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    started = time.monotonic()
    ser = None
    status = "stopped"
    next_retry = next_report = next_sync = next_plot = 0
    pending = b""
    discard_until_newline = False
    print(f"State: {args.state} | Output: {folder}", flush=True)
    print("Recording continuously; press Ctrl+C to stop. Close other serial monitors.", flush=True)
    with ExitStack() as stack:
        files = []
        writers = {}
        for name, header in HEADERS.items():
            handle = stack.enter_context((folder / f"{name}.csv").open(
                "w", newline="", buffering=1, encoding="utf-8"))
            files.append(handle)
            writers[name] = csv.writer(handle)
            writers[name].writerow(header)
        packets = PacketWriter(writers, args.state)
        plot = None
        plot_active = False
        try:
            if not args.no_plot:
                plot = LivePlot(args.state, args.plot_window)
                plot_active = True
            while True:
                mono = time.monotonic()
                if plot_active and mono >= next_plot:
                    plot_active = plot.update(packets, mono - started, ser is not None)
                    next_plot = time.monotonic() + 0.5
                if mono >= next_sync:
                    for handle in files:
                        handle.flush()
                        os.fsync(handle.fileno())
                    next_sync = mono + 30
                if mono >= next_report:
                    print(f"{timestamp()} | {'Connected' if ser else 'Disconnected'} | "
                          f"{packets.counts}", flush=True)
                    next_report = mono + 60
                if ser is None:
                    if mono < next_retry:
                        time.sleep(0.2)
                        continue
                    try:
                        ser = serial.Serial(args.port, args.baud, timeout=0.25)
                        ser.reset_input_buffer()
                        packets.reset_stream()
                        pending = b""
                        discard_until_newline = True
                        print(f"{timestamp()} | Connected {args.port}", flush=True)
                    except (serial.SerialException, OSError) as exc:
                        if ser is not None:
                            ser.close()
                            ser = None
                        print(f"Serial unavailable; retry in 5s: {exc}", flush=True)
                        next_retry = time.monotonic() + 5
                        continue
                try:
                    incoming = ser.readline(8192)
                except (serial.SerialException, OSError) as exc:
                    print(f"Serial disconnected; retry in 5s: {exc}", flush=True)
                    packets.finish_frame()
                    ser.close()
                    ser = None
                    next_retry = time.monotonic() + 5
                    continue
                if not incoming:
                    continue
                if discard_until_newline:
                    if incoming.endswith(b"\n"):
                        discard_until_newline = False
                    continue
                pending += incoming
                if len(pending) > 8192:
                    packets.counts["BAD"] += 1
                    pending = b""
                    discard_until_newline = not incoming.endswith(b"\n")
                    continue
                if not pending.endswith(b"\n"):
                    continue
                line = pending.decode("utf-8", errors="replace").strip()
                pending = b""
                if line:
                    if line.startswith("STATUS,"):
                        print(f"{timestamp()} | {line}", flush=True)
                    packets.write(line, timestamp(), time.monotonic() - started)
        except KeyboardInterrupt:
            print("\nStopping recording and saving data.", flush=True)
        except Exception:
            status = "error"
            raise
        finally:
            if ser is not None:
                ser.close()
            packets.finish_frame()
            for handle in files:
                handle.flush()
                os.fsync(handle.fileno())
            metadata.update({"stopped_at": timestamp(), "status": status, "counts": packets.counts})
            metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
            if plot is not None:
                if plot_active:
                    plot.update(packets, time.monotonic() - started, False)
                plot.save(folder)
    print(f"Saved: {folder}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Continuously record ESP32 CSI and LD2450 radar data")
    parser.add_argument("--state", type=parse_state, required=True,
                        metavar="{empty,sitting,lying}", help="Use this state label for the entire session")
    parser.add_argument("--port", default="/dev/cu.usbserial-0001")
    parser.add_argument("--baud", type=int, default=921600)
    parser.add_argument("--output", default="experiment_results")
    parser.add_argument("--no-plot", action="store_true", help="Record without a live plot")
    parser.add_argument("--plot-window", type=float, default=60,
                        help="Visible time range in seconds (default: 60; maximum: 600)")
    args = parser.parse_args()
    if not 0 < args.plot_window <= 600:
        parser.error("--plot-window must be greater than 0 and at most 600")
    record(args)


if __name__ == "__main__":
    main()
