"""
validate_solution_files.py

Что это:
    Быстрый валидатор результатов оптимизации.

Зачем нужно:
    Он ловит ошибку, которая появилась в DP v2:
    один и тот же item_id повторился много раз, хотя в 0-1 задаче так быть не должно.

Как запускать:
    python validate_solution_files.py \
      --solution data/optimization_results_80_90_v3/baseline_80_90_v3_dp.csv \
      --target-xp 4963065
"""

import argparse
import json
import pandas as pd


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--solution", required=True)
    parser.add_argument("--target-xp", type=float, default=None)
    args = parser.parse_args()

    df = pd.read_csv(args.solution)

    report = {
        "solution": args.solution,
        "row_count": int(len(df)),
        "unique_item_count": int(df["item_id"].nunique()) if "item_id" in df.columns else None,
        "duplicate_item_count": int(len(df) - df["item_id"].nunique()) if "item_id" in df.columns else None,
        "unique_quest_count": int(df["quest_id"].nunique()) if "quest_id" in df.columns else None,
        "total_xp": float(df["xp"].sum()) if "xp" in df.columns else None,
        "total_time_min": float(df["time_est_min"].sum()) if "time_est_min" in df.columns else None,
    }

    if args.target_xp is not None and report["total_xp"] is not None:
        report["target_xp"] = float(args.target_xp)
        report["feasible"] = bool(report["total_xp"] >= args.target_xp)
        report["xp_gap"] = float(args.target_xp - report["total_xp"])

    if "item_id" in df.columns:
        duplicates = df["item_id"].value_counts()
        duplicates = duplicates[duplicates > 1]
        report["top_duplicate_items"] = duplicates.head(20).to_dict()

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
