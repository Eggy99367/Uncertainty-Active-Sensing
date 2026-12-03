import argparse
import csv
import json
import math
import queue
import random
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

import serial

from sensing_features import FEATURES, FEATURE_VERSION
from sensing_config import ROI


BASE = ["host_iso", "elapsed_s", "stage", "round"]
TELEMETRY = {
    "FEATURES": ("device_features", ["boot_id", "window_start_ms", "csi_samples", "radar_frames"] + FEATURES),
    "PRED": ("predictions", ["boot_id", "device_ms", "window_start_ms", "mode", "radar_state", "source",
                             "predicted_stage", "confidence", "radar_requested", "inference_us", "csi_samples",
                             "radar_frames", "csi_predicted_stage", "csi_confidence", "p_empty", "p_lying",
                             "p_sitting", "request_age_ms", "radar_request_deadline_missed"]),
    "POWER": ("power", ["boot_id", "device_ms", "bus_v", "shunt_mv", "current_a", "power_w", "device_energy_j",
                         "valid", "clipped", "mode", "radar_on"]),
    "EVENT": ("device_events", ["boot_id", "device_ms", "event", "value"]),
    "HEALTH": ("health", ["boot_id", "device_ms", "csi_dropped", "late_packets", "radar_on_total_ms",
                           "free_heap_bytes", "radar_state", "power_failures"]),
}


def iso():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def parse_policy(fields):
    if len(fields) != 14 or fields[:2] != ["STATUS", "POLICY"]:
        return None
    keys = ["confirmation_ttl_ms", "confirmation_refresh_ms", "fusion_confirm_windows",
            "csi_change_windows", "csi_probability_change", "csi_amplitude_change",
            "csi_rssi_change_db", "audit_ms", "minimum_on_ms", "maximum_on_ms", "minimum_off_ms"]
    try:
        values = [float(v) if i in (4, 5, 6) else int(v) for i, v in enumerate(fields[3:])]
        if not fields[2] or not all(math.isfinite(v) and v > 0 for v in values):
            return None
        if values[1] >= values[0] or values[8] > values[9]:
            return None
        return {"version": fields[2], **dict(zip(keys, values))}
    except ValueError:
        return None


def make_schedule(rounds, prep, record, shuffle=False, seed=42):
    result = []
    elapsed = 0.0
    rng = random.Random(seed)
    for round_id in range(1, rounds + 1):
        states = ["EMPTY", "SITTING", "LYING"]
        if shuffle:
            rng.shuffle(states)
        for state in states:
            result.append({"start": elapsed, "end": elapsed + prep, "stage": "TRANSITION",
                           "next_stage": state, "round": round_id})
            elapsed += prep
            result.append({"start": elapsed, "end": elapsed + record, "stage": state,
                           "next_stage": state, "round": round_id})
            elapsed += record
    return result


def phase_at(schedule, elapsed, state):
    if not schedule:
        return {"stage": state, "round": 1, "next_stage": state}
    for phase in schedule:
        if phase["start"] <= elapsed < phase["end"]:
            return phase
    return {"stage": "DONE", "round": 0, "next_stage": "DONE"}


def speak(text, enabled):
    print(text, flush=True)
    if enabled and sys.platform == "darwin":
        subprocess.Popen(["say", "-v", "Samantha", text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def input_worker(events):
    while True:
        try:
            value = input().strip().lower()
        except EOFError:
            return
        events.put((time.monotonic(), iso(), value))
        if value == "q":
            return


def read_line(ser, pending):
    incoming = ser.readline(8192)
    pending += incoming
    if len(pending) > 8192:
        raise ValueError("Serial line exceeds 8192 bytes")
    if not pending.endswith(b"\n"):
        return None, pending
    return pending.decode("utf-8", errors="replace").strip(), b""


def parse_device_config(line):
    try:
        fields = next(csv.reader([line]))
        if len(fields) != 12 or fields[:2] != ["STATUS", "CONFIG"] or fields[11] != "READY":
            return None
        boot_id = int(fields[2])
        threshold = float(fields[9])
        if (not 0 <= boot_id <= 0xFFFFFFFF or not 0 <= threshold <= 1
                or any(fields[i] not in ("0", "1") for i in (5, 6, 7))
                or fields[3] not in ("COLLECT", "SHADOW", "CSI", "FUSION", "DYNAMIC")
                or fields[4] not in ("OFF", "WARMING", "ACTIVE") or not fields[8] or not fields[10]):
            return None
        return {"boot_id": str(boot_id), "device_relay_enabled": fields[5] == "1",
                "device_ina_enabled": fields[6] == "1", "device_models_ready": fields[7] == "1",
                "device_feature_version": fields[8], "threshold": threshold, "model_id": fields[10]}
    except (ValueError, IndexError, csv.Error):
        return None


def send_command(ser, text, expected, on_line, pending=b"", timeout=3, attempts=3, accept=None, on_retry=None):
    for attempt in range(attempts):
        if attempt:
            pending = b""
            print(f"No valid acknowledgment for {text}; retry {attempt + 1}/{attempts}.", flush=True)
            if on_retry:
                on_retry()
        ser.write((("\n" if attempt else "") + text + "\n").encode("ascii"))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            line, pending = read_line(ser, pending)
            if not line:
                continue
            on_line(line)
            if line.startswith("ERROR,"):
                raise RuntimeError(line)
            if line.startswith(expected) and (accept is None or accept(line)):
                return pending
    raise TimeoutError(f"Firmware did not provide a valid acknowledgment for {text} after {attempts} attempts")


def capture(args):
    schedule = make_schedule(args.rounds, args.prep, args.record, args.shuffle, args.seed)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=f"{datetime.now():%Y%m%d_%H%M%S}_{args.mode}_{args.split}_", dir=output)).resolve()
    metadata = {"started_at": iso(), "mode": args.mode, "split": args.split, "layout_id": args.layout_id,
                "feature_version": FEATURE_VERSION, "bed_roi_mm": list(ROI),
                "schedule": schedule, "port": args.port, "baud": args.baud,
                "relay_installed": args.relay_installed, "ina226_requested": args.ina226,
                "power_scope": args.power_scope, "legacy": args.legacy, "status": "connecting",
                "raw_requested": args.mode == "COLLECT" or args.raw_for_verification,
                "annotation_reference": "Manual input marks observed state changes; timing includes operator uncertainty"}
    metadata["constant_state"] = args.state.upper()
    events = queue.Queue()
    start = None
    status = "stopped"
    pending = b""
    counts = {"lines": 0, "bad_telemetry": 0, "command_retries": 0}
    print(f"Output: {folder}", flush=True)
    with ExitStack() as stack:
        ser = stack.enter_context(serial.Serial(args.port, args.baud, timeout=0.2))
        raw = csv.writer(stack.enter_context((folder / "all_packets.csv").open("w", newline="", buffering=1)))
        raw.writerow(BASE + ["raw_line"])
        annotations = csv.writer(stack.enter_context((folder / "annotations.csv").open("w", newline="", buffering=1)))
        annotations.writerow(["host_iso", "elapsed_s", "stage", "kind"])
        phase_writer = csv.writer(stack.enter_context((folder / "phase_events.csv").open("w", newline="", buffering=1)))
        phase_writer.writerow(BASE + ["next_stage"])
        writers = {}
        for kind, (filename, fields) in TELEMETRY.items():
            writer = csv.writer(stack.enter_context((folder / f"{filename}.csv").open("w", newline="", buffering=1)))
            writer.writerow(BASE + fields)
            writers[kind] = writer
        metadata_path = folder / "session.json"
        metadata_path.write_text(json.dumps(metadata, indent=2) + "\n")

        def save_line(line, elapsed, phase):
            base = [iso(), round(elapsed, 6), phase["stage"], phase["round"]]
            raw.writerow(base + [line])
            counts["lines"] += 1
            fields = next(csv.reader([line]))
            if fields[:2] == ["STATUS", "POLICY"]:
                configuration = parse_policy(fields)
                if configuration is None:
                    counts["bad_telemetry"] += 1
                else:
                    metadata["dynamic_policy"] = configuration
            if fields[:2] == ["STATUS", "CONFIG"]:
                config = parse_device_config(line)
                if config is not None:
                    metadata.update(config)
                else:
                    counts["bad_telemetry"] += 1
            if fields[:2] == ["STATUS", "HEALTH"]:
                fields = fields[1:]
            if fields and fields[0] in TELEMETRY:
                kind = fields[0]
                if len(fields) - 1 == len(TELEMETRY[kind][1]):
                    writers[kind].writerow(base + fields[1:])
                else:
                    counts["bad_telemetry"] += 1
            return fields

        def send(text, expected):
            nonlocal pending
            def retry():
                counts["command_retries"] += 1
            pending = send_command(ser, text, expected,
                lambda line: save_line(line, -1, {"stage": "WAITING", "round": 0}), pending,
                accept=parse_device_config if text == "GET,STATUS" else None, on_retry=retry)

        try:
            time.sleep(2)
            ser.reset_input_buffer()
            if not args.legacy:
                if args.relay_installed:
                    send("SET,RELAY,1", "STATUS,RELAY,1")
                if args.ina226:
                    send("SET,INA,1", "STATUS,INA,1")
                if args.threshold is not None:
                    send(f"SET,THRESHOLD,{args.threshold}", "STATUS,THRESHOLD,")
                send(f"MODE,{args.mode}", f"STATUS,MODE,{args.mode}")
                send("SET,RAW,0", "STATUS,RAW,0")
                send("GET,STATUS", "STATUS,CONFIG,")
                if metadata.get("device_feature_version") != FEATURE_VERSION:
                    raise RuntimeError("Firmware feature version does not match this collector; upload matching firmware")
                if args.mode == "COLLECT" or args.raw_for_verification:
                    send("SET,RAW,1", "STATUS,RAW,1")
            ready_deadline = time.monotonic() + 35
            seen = set()
            while time.monotonic() < ready_deadline:
                line, pending = read_line(ser, pending)
                if not line:
                    continue
                fields = save_line(line, -1, {"stage": "WAITING", "round": 0})
                if fields[0] in ("CSI_DATA", "RADAR_DATA"):
                    seen.add(fields[0])
                if fields[0] == "FEATURES" and len(fields) == 22 and int(fields[3]) >= 10:
                    if args.mode == "CSI" or int(fields[4]) >= 10 or args.mode == "DYNAMIC":
                        seen.update(("CSI_DATA", "RADAR_DATA"))
                if seen == {"CSI_DATA", "RADAR_DATA"}:
                    break
            else:
                raise TimeoutError("Sensor streams did not become ready")
            if args.ina226:
                send("RESET,ENERGY", "STATUS,ENERGY,RESET")
            start = time.monotonic()
            metadata.update({"recording_started_at": iso(), "status": "recording"})
            metadata_path.write_text(json.dumps(metadata, indent=2) + "\n")
            if args.interactive:
                print("Enter e/s/l when the actual state changes; t marks a transition; q stops.", flush=True)
                threading.Thread(target=input_worker, args=(events,), daemon=True).start()
            previous_phase = None
            current_state = args.state.upper()
            duration = schedule[-1]["end"] if schedule else args.duration
            last_line = time.monotonic()
            next_report = 60
            while True:
                elapsed = time.monotonic() - start
                if duration and elapsed + 1e-9 >= duration:
                    status = "completed"
                    break
                while not events.empty():
                    marked, host, value = events.get_nowait()
                    if value == "q":
                        raise KeyboardInterrupt
                    states = {"e": "EMPTY", "s": "SITTING", "l": "LYING", "t": "TRANSITION"}
                    if value in states:
                        current_state = states[value]
                        annotations.writerow([host, round(marked - start, 6), current_state, "manual"])
                phase = phase_at(schedule, elapsed, current_state)
                identity = (phase["stage"], phase["round"], phase["next_stage"])
                if identity != previous_phase:
                    previous_phase = identity
                    phase_writer.writerow([iso(), round(elapsed, 6), phase["stage"], phase["round"], phase["next_stage"]])
                    text = f"Round {phase['round']}. Prepare for {phase['next_stage'].lower()}." if phase["stage"] == "TRANSITION" else f"Recording {phase['stage'].lower()}."
                    speak(text, not args.no_voice)
                line, pending = read_line(ser, pending)
                received = time.monotonic() - start
                if duration and received + 1e-9 >= duration:
                    status = "completed"
                    break
                if line:
                    last_line = time.monotonic()
                    save_line(line, received, phase_at(schedule, received, current_state))
                    if line.startswith("STATUS,BOOT,"):
                        raise RuntimeError("Device rebooted during recording; start a new session")
                if received >= next_report:
                    print(f"{args.mode} | elapsed={received:.1f}s | lines={counts['lines']} | bad_telemetry={counts['bad_telemetry']}", flush=True)
                    next_report = received + 60
                if time.monotonic() - last_line > 6:
                    raise TimeoutError("No serial data for six seconds")
        except KeyboardInterrupt:
            status = "interrupted"
            print("Stopping and preserving recorded data.", flush=True)
        except BaseException as exc:
            status = "error"
            metadata["error"] = {"type": type(exc).__name__, "message": str(exc)}
            raise
        finally:
            metadata.update({"status": status, "stopped_at": iso(), "counts": counts,
                             "recorded_seconds": time.monotonic() - start if start is not None else 0})
            metadata_path.write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"Saved: {folder}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Capture labeled rounds, device inference, power, and manual state-change annotations")
    parser.add_argument("--mode", type=str.upper, choices=["COLLECT", "SHADOW", "CSI", "FUSION", "DYNAMIC"], default="COLLECT")
    parser.add_argument("--split", choices=["train", "validation", "test", "evaluation"], default="train")
    parser.add_argument("--layout-id", required=True)
    parser.add_argument("--rounds", type=int, default=10, help="Use 0 for continuous or manual capture")
    parser.add_argument("--prep", type=float, default=15)
    parser.add_argument("--record", type=float, default=30)
    parser.add_argument("--duration", type=float, default=0, help="Continuous capture duration; 0 runs until interrupted")
    parser.add_argument("--state", choices=["empty", "sitting", "lying", "unknown"], default="unknown")
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--shuffle", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-voice", action="store_true")
    parser.add_argument("--relay-installed", action="store_true")
    parser.add_argument("--ina226", action="store_true")
    parser.add_argument("--power-scope", default="unverified", help="Record what the INA226 actually measures")
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--legacy", action="store_true", help="Collect raw packets from the original acquisition firmware")
    parser.add_argument("--raw-for-verification", action="store_true", help="Stream raw packets during inference parity checks; changes logging overhead")
    parser.add_argument("--port", default="/dev/cu.usbserial-0001")
    parser.add_argument("--baud", type=int, default=921600)
    parser.add_argument("--output", default="experiment_results")
    args = parser.parse_args()
    if args.rounds < 0 or args.prep <= 0 or args.record <= 0 or args.duration < 0:
        parser.error("Rounds and duration must be nonnegative; prep and record must be positive")
    if args.threshold is not None and not 0 <= args.threshold <= 1:
        parser.error("Threshold must be between 0 and 1")
    if args.mode in ("CSI", "DYNAMIC") and not args.relay_installed:
        parser.error("CSI and DYNAMIC require --relay-installed")
    if args.legacy and (args.mode != "COLLECT" or args.ina226 or args.relay_installed):
        parser.error("Legacy mode supports raw collection only")
    try:
        capture(args)
    except (TimeoutError, RuntimeError, OSError, ValueError, csv.Error) as exc:
        print(f"Capture failed: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
