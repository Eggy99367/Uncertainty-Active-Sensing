import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description="Run the collection, training, deployment, and measurement workflow")
    parser.add_argument("action", choices=["collect", "prepare", "train", "build", "upload", "analyze", "verify"])
    parser.add_argument("--layout-id", default="room_v1")
    parser.add_argument("--data-root", type=Path, default=ROOT / "experiment_results")
    parser.add_argument("--evaluate-test", action="store_true")
    args, remaining = parser.parse_known_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.layout_id):
        parser.error("Layout ID must contain only letters, numbers, underscores, or hyphens")
    features = ROOT / "host/features" / args.layout_id
    models = ROOT / "host/results" / args.layout_id
    command = [sys.executable, "-B"]
    if args.action == "collect":
        command += [str(ROOT / "host/capture_sensing.py"), "--layout-id", args.layout_id,
                    "--output", str(args.data_root)] + remaining
    elif args.action == "prepare":
        if remaining:
            parser.error("prepare does not accept additional options")
        command += [str(ROOT / "host/prepare_sensing_dataset.py"), "--layout-id", args.layout_id,
                    "--output", str(features)]
        found = {s: 0 for s in ("train", "validation", "test")}
        for path in sorted(args.data_root.glob("*/session.json")):
            metadata = json.loads(path.read_text())
            split = metadata.get("split")
            if metadata.get("layout_id") == args.layout_id and split in found and metadata.get("status") == "completed":
                command += [f"--{split}-session", str(path.parent)]
                found[split] += 1
        if not all(found.values()):
            parser.error(f"Completed train, validation, and test captures are required: {found}")
    elif args.action == "train":
        command += [str(ROOT / "host/train_embedded_models.py"), "--windows", str(features / "windows_2s.csv"),
                    "--output", str(models), "--install-firmware", str(ROOT / "firmware")] + remaining
        if args.evaluate_test:
            command += ["--evaluate-test"]
    elif args.action in ("build", "upload"):
        pio = shutil.which("pio") or shutil.which("platformio")
        if not pio:
            candidate = Path.home() / ".platformio/penv/bin/pio"
            if candidate.exists():
                pio = str(candidate)
        if not pio:
            parser.error("PlatformIO CLI was not found")
        command = [pio, "run", "-d", str(ROOT / "firmware")]
        if args.action == "upload":
            command += ["-t", "upload"]
        command += remaining
    elif args.action == "analyze":
        command += [str(ROOT / "host/analyze_sensing.py")]
        if "--session" not in remaining:
            selected = []
            for path in sorted(args.data_root.glob("*/session.json")):
                metadata = json.loads(path.read_text())
                if (metadata.get("layout_id") == args.layout_id and metadata.get("ina226_requested")
                        and metadata.get("mode") in ("CSI", "FUSION", "DYNAMIC")
                        and metadata.get("status") == "completed"):
                    selected += ["--session", str(path.parent)]
            if not selected:
                parser.error("No completed INA226 measurement captures found")
            command += selected
        if "--output" not in remaining:
            command += ["--output", str(ROOT / "host/results" / f"{args.layout_id}_measurements")]
        command += remaining
    else:
        command += [str(ROOT / "host/verify_device_features.py")]
        if "--session" not in remaining:
            selected = []
            for path in sorted(args.data_root.glob("*/session.json")):
                metadata = json.loads(path.read_text())
                if (metadata.get("layout_id") == args.layout_id and metadata.get("raw_requested")
                        and metadata.get("status") in ("completed", "interrupted")):
                    selected.append(path.parent)
            if not selected:
                parser.error("No raw capture found for device feature verification")
            command += ["--session", str(selected[-1])]
        if "--output" not in remaining:
            command += ["--output", str(ROOT / "host/results" / f"{args.layout_id}_device_verification")]
        if "--model-dir" not in remaining and models.exists():
            command += ["--model-dir", str(models)]
        command += remaining
    print("Running:", " ".join(command), flush=True)
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode:
        raise SystemExit(result.returncode if result.returncode > 0 else 1)


if __name__ == "__main__":
    main()
