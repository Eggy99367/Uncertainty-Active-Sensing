import argparse
import csv
import json
from pathlib import Path

import pandas as pd
import numpy as np

from sensing_features import FeatureBuilder, FEATURE_VERSION, FEATURES, LABELS
from sensing_config import ROI


def audit_device_windows(df, source):
    path = source / "device_features.csv"
    if not path.exists():
        return df, {"available": False}
    device = pd.read_csv(path)
    if device.empty:
        return df, {"available": False}
    if device["boot_id"].nunique() != 1:
        raise ValueError(f"Device reboot detected in feature telemetry: {source}")
    columns = ["window_start_ms", "csi_samples", "radar_frames"] + FEATURES
    device = device[columns].drop_duplicates("window_start_ms", keep="last")
    device = device.rename(columns={name: "device_" + name for name in columns if name != "window_start_ms"})
    joined = df.merge(device, on="window_start_ms", how="left")
    expected = joined[FEATURES].to_numpy(dtype=np.float32)
    observed = joined[["device_" + name for name in FEATURES]].to_numpy(dtype=float)
    matched = np.isclose(expected, observed, rtol=2e-5, atol=2e-4, equal_nan=True).all(axis=1)
    matched &= joined["csi_samples"].eq(joined["device_csi_samples"]).to_numpy()
    matched &= joined["radar_frames"].eq(joined["device_radar_frames"]).to_numpy()
    rejected = int((df["quality_ok"].to_numpy() & ~matched).sum())
    result = df.copy()
    result["device_features_match"] = matched
    result["quality_ok"] = result["quality_ok"] & matched
    return result, {"available": True, "stable_windows_rejected": rejected,
                    "method": "Raw reconstruction must match device counts and features; target detections do not determine labels"}


def prepare(sessions, output, layout_id=None):
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    tables, reports, seen = [], [], set()
    for split, paths in sessions.items():
        for path in paths:
            path = path.resolve()
            if path in seen:
                raise ValueError(f"A session cannot appear in multiple splits: {path}")
            seen.add(path)
            metadata_path = path / "session.json"
            metadata = json.loads(metadata_path.read_text()) if metadata_path.exists() else {}
            if layout_id and metadata.get("layout_id") != layout_id:
                raise ValueError(f"Layout ID mismatch: {path}")
            if metadata.get("mode", "COLLECT") != "COLLECT":
                raise ValueError(f"Training requires always-on collection: {path}")
            builder = FeatureBuilder()
            with (path / "all_packets.csv").open(newline="", encoding="utf-8") as handle:
                for row in csv.DictReader(handle):
                    builder.feed(row["raw_line"], row["stage"], row["round"], row["host_iso"])
            df = pd.DataFrame(builder.rows())
            if df.empty:
                raise ValueError(f"No sensor windows: {path}")
            df, device_audit = audit_device_windows(df, path)
            df["session"] = path.name
            df["split"] = split
            df["layout_id"] = metadata.get("layout_id", "unrecorded")
            if not df.loc[df["quality_ok"], "stage"].isin(LABELS).all():
                raise ValueError(f"Invalid labels: {path}")
            reports.append({"session": str(path), "split": split, "windows": len(df),
                            "usable_windows": int(df["quality_ok"].sum()),
                            "counts": dict(builder.counts), "pending_incomplete_frames": len(builder.pending),
                            "device_feature_audit": device_audit})
            tables.append(df)
            print(json.dumps(reports[-1]), flush=True)
    combined = pd.concat(tables, ignore_index=True)
    for split in ("train", "validation", "test"):
        found = set(combined.loc[combined["split"].eq(split) & combined["quality_ok"], "stage"])
        if found != set(LABELS):
            raise ValueError(f"Split {split} must contain all three states: {found}")
    if combined[FEATURES].isin([float("inf"), float("-inf")]).any().any():
        raise ValueError("Infinite features")
    output.mkdir(parents=True)
    combined.to_csv(output / "windows_2s.csv", index=False)
    configuration = {"feature_version": FEATURE_VERSION, "roi_mm": list(ROI), "window_seconds": 2,
                     "timestamp_reference": "Device milliseconds; separate epochs on reset or wrap",
                     "split_policy": "Separate capture sessions; no session is shared across splits",
                     "feature_names": FEATURES, "sessions": reports,
                     "csi_invalid_prefix_bytes": 4, "rolling_samples": 20,
                     "minimum_samples": {"csi": 10, "complete_radar_frames": 10}}
    (output / "dataset.json").write_text(json.dumps(configuration, indent=2) + "\n")
    print(f"Saved: {output.resolve()}", flush=True)


def prepare_rounds(source, output):
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    builder = FeatureBuilder()
    with (source / "all_packets.csv").open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            builder.feed(row["raw_line"], row["stage"], row["round"], row["host_iso"])
    df = pd.DataFrame(builder.rows())
    df, device_audit = audit_device_windows(df, source)
    rounds = sorted(df.loc[df["quality_ok"], "round"].unique())
    if len(rounds) < 5:
        raise ValueError("At least five complete rounds are required")
    train_end = max(1, int(len(rounds) * 0.6))
    validation_end = max(train_end + 1, int(len(rounds) * 0.8))
    assignment = {r: "train" if i < train_end else "validation" if i < validation_end else "test"
                  for i, r in enumerate(rounds)}
    df["split"] = df["round"].map(assignment).fillna("gap")
    df["session"] = [f"{source.name}_rounds_{split}" for split in df["split"]]
    df["layout_id"] = "legacy_unverified"
    for split in ("train", "validation", "test"):
        if set(df.loc[df["split"].eq(split) & df["quality_ok"], "stage"]) != set(LABELS):
            raise ValueError(f"Missing states in {split}")
    output.mkdir(parents=True)
    df.to_csv(output / "windows_2s.csv", index=False)
    (output / "dataset.json").write_text(json.dumps({"feature_version": FEATURE_VERSION, "roi_mm": list(ROI),
        "source": str(source.resolve()), "split_policy": "Whole chronological rounds within one legacy session",
        "purpose": "Engineering bootstrap; not independent-session validation", "counts": dict(builder.counts),
        "device_feature_audit": device_audit,
        "round_assignment": {str(k): v for k, v in assignment.items()}}, indent=2) + "\n")
    print(df[df["quality_ok"]].groupby(["split", "stage"]).size().to_string(), flush=True)


def main():
    parser = argparse.ArgumentParser(description="Recompute corrected CSI and radar features from raw recordings")
    for split in ("train", "validation", "test"):
        parser.add_argument(f"--{split}-session", type=Path, action="append", default=[])
    parser.add_argument("--round-session", type=Path, help="Bootstrap a legacy session by holding out entire rounds")
    parser.add_argument("--layout-id")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.round_session:
        if any(getattr(args, s + "_session") for s in ("train", "validation", "test")):
            parser.error("Do not combine --round-session with session splits")
        prepare_rounds(args.round_session, args.output)
    else:
        if not all(getattr(args, s + "_session") for s in ("train", "validation", "test")):
            parser.error("Provide train, validation, and test sessions")
        prepare({s: getattr(args, s + "_session") for s in ("train", "validation", "test")}, args.output, args.layout_id)


if __name__ == "__main__":
    main()
