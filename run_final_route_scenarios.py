"""
run_final_route_scenarios.py

Что это:
    Запускает 80-90 итоговые route scenarios по final_route_pools.

Как запускать:
    python run_final_route_scenarios.py \
      --optimizer optimization_baseline_v4.py \
      --scenario-config data/scenario_config_v2.json \
      --route-pools-dir data/final_route_pools \
      --output-dir data/final_route_results
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def run(cmd):
    print("\n" + " ".join(cmd))
    subprocess.run(cmd, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--optimizer", default="optimization_baseline_v4.py")
    parser.add_argument("--scenario-config", default="data/scenario_config_v2.json")
    parser.add_argument("--route-pools-dir", default="data/final_route_pools")
    parser.add_argument("--output-dir", default="data/final_route_results")
    parser.add_argument("--xp-granularity", type=int, default=100)
    args = parser.parse_args()

    config = json.loads(Path(args.scenario_config).read_text(encoding="utf-8"))
    seg = [s for s in config["segments"] if s["name"] == "80-90"][0]

    jobs = [
        ("ez_route", "eversong_zulaman_route_items.csv"),
        ("ez_route_with_repeatables", "eversong_zulaman_route_items_with_repeatables.csv"),
        ("midnight_route", "midnight_route_items.csv"),
        ("midnight_route_with_repeatables", "midnight_route_items_with_repeatables.csv"),
    ]

    out_root = Path(args.output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    summaries = []

    for job_name, filename in jobs:
        dataset = Path(args.route_pools_dir) / filename
        if not dataset.exists():
            print(f"Skip missing {dataset}")
            continue
        out_dir = out_root / job_name
        cmd = [
            sys.executable, args.optimizer,
            "--input", str(dataset),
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
                s["dataset"] = str(dataset)
                s["target_time_min"] = seg["target_time_min"]
                s["within_time_threshold"] = bool(s["feasible"] and s["total_time_min"] <= seg["target_time_min"])
                s["time_gap_min"] = float(s["total_time_min"] - seg["target_time_min"]) if s["feasible"] else None
                summaries.append(s)

    out_summary = out_root / "final_route_summary.json"
    out_summary.write_text(json.dumps(summaries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved: {out_summary}")


if __name__ == "__main__":
    main()
