"""
optimization_baseline_v4.py

Что это:
    Исправленная версия optimization_baseline.
    Главная правка: DP больше не теряет выбранные элементы при восстановлении решения.
    В v3 были случаи, когда scaled_feasible=True, но восстановленное решение содержало 0-1 item.
    Здесь используется классическое 0-1 DP с parent pointers.

Зачем нужно:
    В последнем прогоне для Dragonflight-only и Midnight-only DP дал некорректные результаты:
        scaled_feasible=True, но feasible=False и выбран 1 item.
    Этот скрипт чинит именно это.

Как запускать:
    python optimization_baseline_v4.py \
      --input data/scenario_datasets_v2/items_1_80_dragonflight.csv \
      --target-xp 2906430 \
      --min-level 1 \
      --max-level 79 \
      --method both \
      --xp-granularity 100 \
      --output-dir data/test_v4_1_80_dragonflight \
      --prefix test_1_80_dragonflight
"""

from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

import numpy as np
import pandas as pd


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    if "item_id" not in df.columns:
        if "quest_id" in df.columns:
            df["item_id"] = "quest_" + df["quest_id"].astype(str)
        else:
            df["item_id"] = [f"item_{i}" for i in range(len(df))]

    if "level_ref" not in df.columns:
        if "req_level" in df.columns:
            df["level_ref"] = pd.to_numeric(df["req_level"], errors="coerce")
        elif "level" in df.columns:
            df["level_ref"] = pd.to_numeric(df["level"], errors="coerce")
        else:
            df["level_ref"] = np.nan

    if "xp" not in df.columns:
        raise ValueError("Input must contain xp column.")
    if "time_est_min" not in df.columns:
        raise ValueError("Input must contain time_est_min column.")

    if "side_name" not in df.columns:
        df["side_name"] = "Unknown"

    return df


def load_items(path: str, min_level: Optional[int], max_level: Optional[int], side: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df = ensure_columns(df)

    df["xp"] = pd.to_numeric(df["xp"], errors="coerce")
    df["time_est_min"] = pd.to_numeric(df["time_est_min"], errors="coerce")
    df["level_ref"] = pd.to_numeric(df["level_ref"], errors="coerce")

    df = df.dropna(subset=["item_id", "xp", "time_est_min"])
    df = df[(df["xp"] > 0) & (df["time_est_min"] > 0)].copy()

    df["xp_per_min"] = df["xp"] / df["time_est_min"]

    # 0-1 постановка: каждый item_id максимум один раз.
    df = df.sort_values(["xp_per_min", "xp"], ascending=[False, False]).drop_duplicates("item_id", keep="first")

    if min_level is not None:
        df = df[df["level_ref"] >= min_level].copy()
    if max_level is not None:
        df = df[df["level_ref"] <= max_level].copy()

    side = side.lower()
    if side in {"alliance", "horde"}:
        allowed = {"both", side}
        df = df[df["side_name"].fillna("Unknown").str.lower().isin(allowed)].copy()

    return df.reset_index(drop=True)


def build_summary(method: str, sol: pd.DataFrame, target_xp: float, extra: Optional[dict] = None) -> Dict:
    total_xp = float(sol["xp"].sum()) if not sol.empty else 0.0
    total_time = float(sol["time_est_min"].sum()) if not sol.empty else 0.0

    summary = {
        "method": method,
        "feasible": bool(total_xp >= target_xp),
        "selected_count": int(len(sol)),
        "selected_unique_item_count": int(sol["item_id"].nunique()) if "item_id" in sol.columns else int(len(sol)),
        "duplicate_item_count": int(len(sol) - sol["item_id"].nunique()) if "item_id" in sol.columns else 0,
        "total_xp": total_xp,
        "total_time_min": total_time,
        "total_time_hours": total_time / 60 if total_time > 0 else 0.0,
        "xp_per_min": total_xp / total_time if total_time > 0 else 0.0,
        "target_xp": float(target_xp),
        "xp_gap": float(target_xp - total_xp),
    }
    if extra:
        summary.update(extra)
    return summary


def greedy_solution(df: pd.DataFrame, target_xp: float) -> Tuple[pd.DataFrame, Dict]:
    ordered = df.sort_values(["xp_per_min", "xp"], ascending=[False, False]).copy()

    selected = []
    total_xp = 0.0

    for _, row in ordered.iterrows():
        selected.append(row)
        total_xp += float(row["xp"])
        if total_xp >= target_xp:
            break

    sol = pd.DataFrame(selected) if selected else df.iloc[0:0].copy()
    return sol, build_summary("greedy", sol, target_xp)


def dp_01_solution(df: pd.DataFrame, target_xp: float, granularity: int) -> Tuple[pd.DataFrame, Dict]:
    """
    0-1 DP:
        minimize time
        subject to XP >= target_xp

    Используем насыщенное состояние target_units:
        new_state = min(target_units, old_state + xp_units[i])

    parent_state и parent_item позволяют корректно восстановить выбранные item.
    """
    if df.empty:
        return df.copy(), build_summary(
            "dp",
            df.copy(),
            target_xp,
            {"xp_granularity": granularity, "scaled_feasible": False},
        )

    xp = df["xp"].to_numpy(dtype=float)
    time_cost = df["time_est_min"].to_numpy(dtype=float)

    xp_units = np.floor(xp / granularity).astype(int)
    xp_units = np.maximum(xp_units, 1)

    target_units = int(math.ceil(target_xp / granularity))
    target_units = max(target_units, 1)

    inf = 1e100
    dp = np.full(target_units + 1, inf, dtype=float)
    dp[0] = 0.0

    parent_state = np.full(target_units + 1, -1, dtype=int)
    parent_item = np.full(target_units + 1, -1, dtype=int)

    # Чтобы item нельзя было выбрать больше одного раза, для каждого item читаем старую dp.
    for i, (w, c) in enumerate(zip(xp_units, time_cost)):
        old_dp = dp.copy()

        for s in np.where(old_dp < inf)[0]:
            ns = min(target_units, int(s + w))
            cand = old_dp[s] + float(c)

            if cand < dp[ns]:
                dp[ns] = cand
                parent_state[ns] = int(s)
                parent_item[ns] = int(i)

    scaled_feasible = bool(dp[target_units] < inf)

    selected_idx = []
    if scaled_feasible:
        s = target_units
        used_items = set()

        while s > 0 and parent_item[s] != -1:
            i = int(parent_item[s])
            if i in used_items:
                # Защита от случайного цикла parent pointers.
                break
            used_items.add(i)
            selected_idx.append(i)
            s = int(parent_state[s])

    selected_idx = sorted(selected_idx)
    sol = df.iloc[selected_idx].copy() if selected_idx else df.iloc[0:0].copy()

    extra = {
        "xp_granularity": granularity,
        "scaled_feasible": scaled_feasible,
        "scaled_target_units": target_units,
        "selected_scaled_xp": int(xp_units[selected_idx].sum()) if selected_idx else 0,
    }

    summary = build_summary("dp", sol, target_xp, extra)
    return sol, summary


def save_solution(sol: pd.DataFrame, summary: Dict, method: str, output_dir: str, prefix: str) -> None:
    os.makedirs(output_dir, exist_ok=True)

    sol = sol.copy()
    if not sol.empty:
        sol.insert(0, "solution_method", method)
        sol = sol.sort_values(["xp_per_min", "xp"], ascending=[False, False])

    csv_path = os.path.join(output_dir, f"{prefix}_{method}.csv")
    json_path = os.path.join(output_dir, f"{prefix}_{method}_summary.json")

    sol.to_csv(csv_path, index=False)

    summary = dict(summary)
    summary["created_at"] = now_utc()
    summary["output_csv"] = csv_path

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"{method}: saved {csv_path}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--target-xp", type=float, required=True)
    parser.add_argument("--min-level", type=int, default=None)
    parser.add_argument("--max-level", type=int, default=None)
    parser.add_argument("--side", default="all", choices=["all", "alliance", "horde"])
    parser.add_argument("--method", default="both", choices=["greedy", "dp", "both"])
    parser.add_argument("--xp-granularity", type=int, default=100)
    parser.add_argument("--output-dir", default="data/optimization_results_v4")
    parser.add_argument("--prefix", default="baseline_v4")
    # Совместимость со старыми командами.
    parser.add_argument("--dp-rounding", default="conservative")
    parser.add_argument("--route-steps", default=None)
    parser.add_argument("--include-route-pattern", default=None)
    parser.add_argument("--exclude-route-pattern", default=None)
    args = parser.parse_args()

    df = load_items(args.input, args.min_level, args.max_level, args.side)

    summaries = []

    if args.method in {"greedy", "both"}:
        sol, summary = greedy_solution(df, args.target_xp)
        summary.update({
            "min_level": args.min_level,
            "max_level": args.max_level,
            "side": args.side,
            "input_path": args.input,
        })
        save_solution(sol, summary, "greedy", args.output_dir, args.prefix)
        summaries.append(summary)

    if args.method in {"dp", "both"}:
        sol, summary = dp_01_solution(df, args.target_xp, args.xp_granularity)
        summary.update({
            "min_level": args.min_level,
            "max_level": args.max_level,
            "side": args.side,
            "input_path": args.input,
        })
        save_solution(sol, summary, "dp", args.output_dir, args.prefix)
        summaries.append(summary)

    combined_path = os.path.join(args.output_dir, f"{args.prefix}_summary.json")
    with open(combined_path, "w", encoding="utf-8") as f:
        json.dump(summaries, f, ensure_ascii=False, indent=2)

    print(f"Combined summary saved to: {combined_path}")


if __name__ == "__main__":
    main()
