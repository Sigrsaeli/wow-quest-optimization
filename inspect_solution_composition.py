"""
inspect_solution_composition.py

Что это:
    Делает короткую диагностику состава решения:
        - сколько обычных квестов;
        - сколько APR-time квестов;
        - сколько repeatable activities;
        - сколько XP/time даёт каждая группа;
        - какие повторяемые активности выбраны.

Зачем нужно:
    Чтобы быстро понять, за счёт чего модель набрала XP.

Как запускать:
    python inspect_solution_composition.py \
      --solution data/scenario_results_v2/80_90/scenario_80-90_dp.csv \
      --output data/scenario_results_v2/80_90/scenario_80-90_dp_composition.json
"""

import argparse
import json
import os
import pandas as pd


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--solution", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    df = pd.read_csv(args.solution)

    report = {
        "solution": args.solution,
        "row_count": int(len(df)),
        "total_xp": float(df["xp"].sum()) if "xp" in df.columns else None,
        "total_time_min": float(df["time_est_min"].sum()) if "time_est_min" in df.columns else None,
        "total_time_hours": float(df["time_est_min"].sum() / 60) if "time_est_min" in df.columns else None,
        "duplicate_item_count": int(len(df) - df["item_id"].nunique()) if "item_id" in df.columns else None,
    }

    if "source_type" in df.columns:
        grouped = (
            df.groupby("source_type")
            .agg(
                count=("item_id", "size"),
                total_xp=("xp", "sum"),
                total_time_min=("time_est_min", "sum"),
            )
            .reset_index()
        )
        grouped["total_time_hours"] = grouped["total_time_min"] / 60
        grouped["xp_per_min"] = grouped["total_xp"] / grouped["total_time_min"]
        report["by_source_type"] = grouped.to_dict(orient="records")

    if "category" in df.columns:
        grouped = (
            df.groupby("category", dropna=False)
            .agg(
                count=("item_id", "size"),
                total_xp=("xp", "sum"),
                total_time_min=("time_est_min", "sum"),
            )
            .reset_index()
            .sort_values("total_xp", ascending=False)
            .head(20)
        )
        report["top_categories"] = grouped.to_dict(orient="records")

    if "source_type" in df.columns:
        repeatables = df[df["source_type"] == "repeatable_activity"].copy()
        if not repeatables.empty:
            cols = [c for c in ["item_id", "name", "xp", "time_est_min", "repeat_index", "max_repeats", "category"] if c in repeatables.columns]
            report["repeatable_items"] = repeatables[cols].to_dict(orient="records")

    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)

    if args.output:
        os.makedirs(os.path.dirname(args.output), exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"Saved: {args.output}")


if __name__ == "__main__":
    main()
