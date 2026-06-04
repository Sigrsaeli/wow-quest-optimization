"""
run_scenarios_for_datasets_v2.py

Что это:
    Запускает optimization_baseline_v4.py для новых scenario datasets.

Как запускать:
    python run_scenarios_for_datasets_v2.py \
      --optimizer optimization_baseline_v4.py \
      --scenario-config data/scenario_config_v2.json \
      --datasets-dir data/scenario_datasets_v2 \
      --output-dir data/scenario_dataset_results_v2
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def run(cmd: list[str]) -> None:
    print("\n" + " ".join(cmd))
    subprocess.run(cmd, check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--optimizer", default="optimization_baseline_v4.py")
    parser.add_argument("--scenario-config", default="data/scenario_config_v2.json")
    parser.add_argument("--datasets-dir", default="data/scenario_datasets_v2")
    parser.add_argument("--output-dir", default="data/scenario_dataset_results_v2")
    parser.add_argument("--xp-granularity", type=int, default=100)
    args = parser.parse_args()

    config = json.loads(Path(args.scenario_config).read_text(encoding="utf-8"))
    segs = {s["name"]: s for s in config["segments"]}

    jobs = [
        ("1_80_all", "items_1_80_all.csv", "1-80"),
        ("1_80_dragonflight", "items_1_80_dragonflight.csv", "1-80"),
        ("80_90_all", "items_80_90_all.csv", "80-90"),
        ("80_90_midnight", "items_80_90_midnight.csv", "80-90"),
        ("80_90_eversong_zulaman", "items_80_90_eversong_zulaman.csv", "80-90"),
        ("80_90_all_with_repeatables", "items_80_90_all_with_repeatables.csv", "80-90"),
        ("80_90_midnight_with_repeatables", "items_80_90_midnight_with_repeatables.csv", "80-90"),
        ("80_90_eversong_zulaman_with_repeatables", "items_80_90_eversong_zulaman_with_repeatables.csv", "80-90"),
    ]

    out_root = Path(args.output_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    summaries = []

    for job_name, dataset_file, seg_name in jobs:
        dataset_path = Path(args.datasets_dir) / dataset_file
        if not dataset_path.exists():
            print(f"Skip missing {dataset_path}")
            continue

        seg = segs[seg_name]
        out_dir = out_root / job_name

        cmd = [
            sys.executable,
            args.optimizer,
            "--input", str(dataset_path),
            "--target-xp", str(seg["target_xp"]),
            "--min-level", str(seg["optimizer_min_level"]),
            "--max-level", str(seg["optimizer_max_level"]),
            "--method", "both",
            "--xp-granularity", str(args.xp_granularity),
            "--output-dir", str(out_dir),
            "--prefix", job_name,
        ]
        run(cmd)

        summary_path = out_dir / f"{job_name}_summary.json"
        if summary_path.exists():
            data = json.loads(summary_path.read_text(encoding="utf-8"))
            for s in data:
                s["job_name"] = job_name
                s["dataset"] = str(dataset_path)
                s["segment"] = seg_name
                s["target_time_min"] = seg["target_time_min"]
                s["within_time_threshold"] = bool(s["feasible"] and s["total_time_min"] <= seg["target_time_min"])
                s["time_gap_min"] = float(s["total_time_min"] - seg["target_time_min"]) if s["feasible"] else None
                summaries.append(s)

    combined = out_root / "scenario_dataset_summary_v2.json"
    combined.write_text(json.dumps(summaries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved: {combined}")


if __name__ == "__main__":
    main()
