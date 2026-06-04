"""
append_repeatable_activities.py

Что это:
    Добавляет повторяемые активности к item-датасету.

Зачем нужно:
    Обычные квесты остаются 0-1, а repeatable activities разворачиваются
    в несколько 0-1 копий:
        dungeon_A_rep_1
        dungeon_A_rep_2
        dungeon_A_rep_3

    Так обычный optimization_baseline_v3.py сможет учитывать повторы,
    но не сможет повторить активность больше max_repeats.

Как запускать:
    1) Создать шаблон:
        python create_repeatable_activity_template.py

    2) Заполнить data/repeatable_activities_template.csv

    3) Добавить активности к датасету:
        python append_repeatable_activities.py \
          --items data/items_combined_for_optimization_v2.csv \
          --repeatables data/repeatable_activities_template.csv \
          --output data/items_with_repeatables.csv
"""

import argparse
import os
import numpy as np
import pandas as pd


def load_items(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    if "item_id" not in df.columns:
        df["item_id"] = "quest_" + df["quest_id"].astype(str)
    return df


def expand_repeatables(path: str) -> pd.DataFrame:
    rep = pd.read_csv(path)

    required = {"activity_id", "name", "activity_type", "min_level", "max_level", "xp", "time_est_min", "max_repeats"}
    missing = required - set(rep.columns)
    if missing:
        raise ValueError(f"Repeatables file missing columns: {missing}")

    rep["xp"] = pd.to_numeric(rep["xp"], errors="coerce")
    rep["time_est_min"] = pd.to_numeric(rep["time_est_min"], errors="coerce")
    rep["max_repeats"] = pd.to_numeric(rep["max_repeats"], errors="coerce")
    rep["min_level"] = pd.to_numeric(rep["min_level"], errors="coerce")
    rep["max_level"] = pd.to_numeric(rep["max_level"], errors="coerce")

    rep = rep.dropna(subset=["xp", "time_est_min", "max_repeats"])
    rep = rep[(rep["xp"] > 0) & (rep["time_est_min"] > 0) & (rep["max_repeats"] > 0)].copy()

    rows = []
    for _, row in rep.iterrows():
        max_repeats = int(row["max_repeats"])
        for k in range(1, max_repeats + 1):
            rows.append(
                {
                    "item_id": f"{row['activity_id']}_rep_{k}",
                    "quest_id": np.nan,
                    "name": row["name"],
                    "level": row["min_level"],
                    "req_level": row["min_level"],
                    "level_ref": row["min_level"],
                    "xp": float(row["xp"]),
                    "time_est_min": float(row["time_est_min"]),
                    "time_source": "manual_repeatable",
                    "xp_per_min": float(row["xp"]) / float(row["time_est_min"]),
                    "side": np.nan,
                    "side_name": "Both",
                    "category": row["activity_type"],
                    "quest_type": row["activity_type"],
                    "source_type": "repeatable_activity",
                    "repeatable_activity_id": row["activity_id"],
                    "repeat_index": k,
                    "max_repeats": max_repeats,
                    "source_note": row.get("source_note", ""),
                }
            )

    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--items", required=True)
    parser.add_argument("--repeatables", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    items = load_items(args.items)
    repeatable_items = expand_repeatables(args.repeatables)

    out = pd.concat([items, repeatable_items], ignore_index=True, sort=False)

    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    out.to_csv(args.output, index=False)

    print(f"Saved: {args.output}")
    print(f"Base items: {len(items)}")
    print(f"Repeatable expanded items: {len(repeatable_items)}")
    print(f"Total items: {len(out)}")


if __name__ == "__main__":
    main()
