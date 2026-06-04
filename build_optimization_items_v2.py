"""
build_optimization_items_v2.py

Что это:
    Собирает единый item-датасет для оптимизации из quests_for_optimization.csv
    и APR-активностей activities_midnight_8h_v2.csv.

Зачем нужно:
    В предыдущей версии APR-время могло заменять обычное время даже когда оно хуже.
    Здесь режим по умолчанию replace_if_better:
        если APR даёт меньшую оценку времени для quest_id, используем APR-время;
        иначе оставляем обычную эвристическую оценку квеста.

Как запускать:
    python build_optimization_items_v2.py \
      --quests data/quests_for_optimization.csv \
      --activities data/activities_midnight_8h_v2.csv \
      --output data/items_combined_for_optimization_v2.csv \
      --mode replace_if_better
"""

import argparse
import os
import numpy as np
import pandas as pd


def load_quests(path: str) -> pd.DataFrame:
    q = pd.read_csv(path)
    q["quest_id"] = pd.to_numeric(q["quest_id"], errors="coerce")
    q = q.dropna(subset=["quest_id"]).copy()
    q["quest_id"] = q["quest_id"].astype(int)

    if "item_id" not in q.columns:
        q["item_id"] = "quest_" + q["quest_id"].astype(str)

    if "source_type" not in q.columns:
        q["source_type"] = "quest"

    if "level_ref" not in q.columns:
        if "req_level" in q.columns:
            q["level_ref"] = q["req_level"]
        elif "level" in q.columns:
            q["level_ref"] = q["level"]
        else:
            q["level_ref"] = np.nan

    if "in_apr_activity" not in q.columns:
        q["in_apr_activity"] = False

    q["xp"] = pd.to_numeric(q["xp"], errors="coerce")
    q["time_est_min"] = pd.to_numeric(q["time_est_min"], errors="coerce")
    q = q.dropna(subset=["xp", "time_est_min"])
    q = q[(q["xp"] > 0) & (q["time_est_min"] > 0)].copy()

    q = q.sort_values("xp", ascending=False).drop_duplicates("quest_id", keep="first")
    return q


def aggregate_activities(path: str) -> pd.DataFrame:
    a = pd.read_csv(path)
    if a.empty:
        return pd.DataFrame()

    a["quest_id"] = pd.to_numeric(a["quest_id"], errors="coerce")
    a = a.dropna(subset=["quest_id"]).copy()
    a["quest_id"] = a["quest_id"].astype(int)

    # Время по quest_id: суммируем время всех APR-шагов, относящихся к quest_id.
    # XP берём один раз: max quest_xp или max xp_est.
    if "quest_xp" in a.columns:
        a["quest_xp"] = pd.to_numeric(a["quest_xp"], errors="coerce").fillna(0)
    else:
        a["quest_xp"] = 0.0

    if "xp_est" in a.columns:
        a["xp_est"] = pd.to_numeric(a["xp_est"], errors="coerce").fillna(0)
    else:
        a["xp_est"] = 0.0

    grouped = (
        a.groupby("quest_id")
        .agg(
            apr_time_est_min=("time_est_min", "sum"),
            apr_step_count=("quest_id", "size"),
            apr_quest_xp=("quest_xp", "max"),
            apr_counted_xp=("xp_est", "sum"),
            apr_route_file=("route_file", lambda x: " | ".join(sorted(set(map(str, x))))[:1000]),
            apr_route_name=("route_name", lambda x: " | ".join(sorted(set(map(str, x))))[:1000]),
            apr_activity_types=("activity_type", lambda x: " | ".join(sorted(set(map(str, x))))[:1000]),
        )
        .reset_index()
    )

    return grouped


def build_items(quests_path: str, activities_path: str, output_path: str, mode: str) -> pd.DataFrame:
    q = load_quests(quests_path)

    if not activities_path or not os.path.exists(activities_path):
        out = q.copy()
        out["in_apr_activity"] = False
        out["xp_per_min"] = out["xp"] / out["time_est_min"]
        out.to_csv(output_path, index=False)
        return out

    apr = aggregate_activities(activities_path)

    out = q.merge(apr, on="quest_id", how="left")
    out["has_apr_activity"] = out["apr_time_est_min"].notna()

    out["original_time_est_min"] = out["time_est_min"]
    out["original_time_source"] = out.get("time_source", "unknown")

    if mode == "replace_if_better":
        mask = out["has_apr_activity"] & (out["apr_time_est_min"] > 0) & (out["apr_time_est_min"] < out["time_est_min"])
        out.loc[mask, "time_est_min"] = out.loc[mask, "apr_time_est_min"]
        out.loc[mask, "time_source"] = "apr_replaced_if_better"
        out["in_apr_activity"] = out["has_apr_activity"]

    elif mode == "replace_all_apr":
        mask = out["has_apr_activity"] & (out["apr_time_est_min"] > 0)
        out.loc[mask, "time_est_min"] = out.loc[mask, "apr_time_est_min"]
        out.loc[mask, "time_source"] = "apr_replaced_all"
        out["in_apr_activity"] = out["has_apr_activity"]

    elif mode == "quests_only":
        out["in_apr_activity"] = False

    else:
        raise ValueError("mode must be replace_if_better, replace_all_apr, or quests_only.")

    out["source_type"] = "quest"
    out.loc[out["in_apr_activity"].fillna(False), "source_type"] = "quest_with_apr_time"

    out["xp_per_min"] = out["xp"] / out["time_est_min"]

    # Гарантия уникальности 0-1 item.
    out["item_id"] = "quest_" + out["quest_id"].astype(str)
    out = out.sort_values("xp_per_min", ascending=False).drop_duplicates("item_id", keep="first")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    out.to_csv(output_path, index=False)

    print(f"Saved: {output_path}")
    print(f"Rows: {len(out)}")
    print(f"APR-covered quests: {int(out['has_apr_activity'].sum())}")
    print(f"APR time actually used: {int((out['time_source'] == 'apr_replaced_if_better').sum() if mode == 'replace_if_better' else (out['time_source'] == 'apr_replaced_all').sum())}")

    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quests", required=True)
    parser.add_argument("--activities", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--mode", default="replace_if_better", choices=["replace_if_better", "replace_all_apr", "quests_only"])
    args = parser.parse_args()

    build_items(args.quests, args.activities, args.output, args.mode)


if __name__ == "__main__":
    main()
