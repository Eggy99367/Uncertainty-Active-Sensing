import argparse
import csv
import json
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path


SESSIONS = {
    "EMPTY": "20261202_234557_EMPTY_1pzua248",
    "LYING": "20261203_092631_LYING_dt5j8bif",
    "SITTING": "20261203_103455_SITTING_v_5l0btm",
}
CSV_FILES = ("all_packets.csv", "csi_features.csv", "radar_targets.csv", "radar_presence.csv")


def parse_time(value):
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError(f"Timestamp has no timezone: {value}")
    return result


def bounds(path):
    first = last = previous = None
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            current = parse_time(row["host_iso"])
            if previous is not None and current < previous:
                raise ValueError(f"Timestamps are not ordered: {path}")
            if first is None:
                first = current
            last = previous = current
    if first is None:
        raise ValueError(f"No data: {path}")
    return first, last


def filter_csv(source, destination, start, end, state):
    total = kept = 0
    first = last = previous = None
    with source.open(newline="", encoding="utf-8") as src, \
            destination.open("w", newline="", encoding="utf-8") as dst:
        reader = csv.reader(src)
        header = next(reader)
        time_index = header.index("host_iso")
        state_index = header.index("stage")
        writer = csv.writer(dst)
        writer.writerow(header)
        for row in reader:
            total += 1
            if len(row) != len(header):
                raise ValueError(f"Invalid row width: {source}, row {total + 1}")
            current = parse_time(row[time_index])
            if previous is not None and current < previous:
                raise ValueError(f"Timestamps are not ordered: {source}")
            previous = current
            if start <= current < end:
                if row[state_index] != state:
                    raise ValueError(f"Unexpected label: {source}, row {total + 1}")
                writer.writerow(row)
                kept += 1
                if first is None:
                    first = current
                last = current
    if not kept:
        raise ValueError(f"No rows selected: {source}")
    return {"source_rows": total, "selected_rows": kept,
            "first_host_iso": first.isoformat(), "last_host_iso": last.isoformat()}


def verify_csv(source, destination, start, end, expected_count):
    count = 0
    with source.open(newline="", encoding="utf-8") as src, \
            destination.open(newline="", encoding="utf-8") as dst:
        original = csv.reader(src)
        selected = csv.reader(dst)
        header = next(original)
        if next(selected) != header:
            raise ValueError(f"Header changed: {destination}")
        index = header.index("host_iso")
        for row in original:
            if start <= parse_time(row[index]) < end:
                if next(selected, None) != row:
                    raise ValueError(f"Selected row mismatch: {destination}")
                count += 1
        if next(selected, None) is not None or count != expected_count:
            raise ValueError(f"Selected row count mismatch: {destination}")


def preprocess(root, output):
    root = root.resolve()
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    if output == root or root in output.parents and output.name in SESSIONS.values():
        raise ValueError("Output must not replace a source session")
    plans = []
    for state, name in SESSIONS.items():
        source = root / name
        first, last = bounds(source / "all_packets.csv")
        if state == "EMPTY":
            start = parse_time("2026-12-03T00:00:00-08:00")
            end = parse_time("2026-12-03T07:00:00-08:00")
        else:
            start = first + timedelta(minutes=2)
            end = start + timedelta(minutes=45)
            if end > last - timedelta(minutes=2):
                raise ValueError(f"Less than 45 minutes remain after trimming: {name}")
        if first > start or last < end:
            raise ValueError(f"Source does not cover selected interval: {name}")
        plans.append((state, source, start, end))
    output.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".preprocess_", dir=output.parent))
    manifest = {"created_at": datetime.now().astimezone().isoformat(),
                "interval": "start inclusive, end exclusive",
                "selection": "EMPTY: fixed seven-hour interval; other states: first 45 minutes after trimming two minutes from each end",
                "transformations": "Time filtering only; original columns and values are preserved",
                "elapsed_s_reference": "Unchanged from source session; not rebased",
                "sessions": []}
    try:
        for state, source, start, end in plans:
            destination = staging / source.name
            destination.mkdir()
            source_files = [source / name for name in CSV_FILES] + [source / "session.json"]
            before = {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in source_files}
            summary = {"state": state, "source_directory": str(source),
                       "output_directory": source.name,
                       "selected_start": start.isoformat(), "selected_end": end.isoformat(),
                       "selected_duration_seconds": (end - start).total_seconds(), "files": {}}
            for name in CSV_FILES:
                stats = filter_csv(source / name, destination / name, start, end, state)
                verify_csv(source / name, destination / name, start, end, stats["selected_rows"])
                summary["files"][name] = stats
            if any((p.stat().st_size, p.stat().st_mtime_ns) != before[p] for p in source_files):
                raise RuntimeError(f"Source changed during preprocessing: {source}")
            summary["source_session"] = json.loads((source / "session.json").read_text())
            summary["verification"] = "Every output row matches a source row in the selected interval"
            (destination / "session.json").write_text(json.dumps(summary, indent=2) + "\n")
            manifest["sessions"].append(summary)
            print(f"{state}: {start.isoformat()} <= host_iso < {end.isoformat()}", flush=True)
            print({name: stats["selected_rows"] for name, stats in summary["files"].items()}, flush=True)
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        staging.rename(output)
    except BaseException:
        shutil.rmtree(staging)
        raise
    print(f"Saved and verified: {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Select the approved intervals from continuous posture recordings")
    parser.add_argument("--source-root", type=Path, default=Path("experiment_results"))
    parser.add_argument("--output", type=Path, default=Path("experiment_results/preprocessed"))
    args = parser.parse_args()
    preprocess(args.source_root, args.output)


if __name__ == "__main__":
    main()
