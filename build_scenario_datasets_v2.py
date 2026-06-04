"""
build_scenario_datasets_v2.py

Что это:
    Исправленная версия build_scenario_datasets.py.

Что исправлено:
    1) items_80_90_midnight_with_repeatables больше не теряет почти все обычные 80-90 квесты.
       Теперь этот датасет = все items 80-90 из items_with_repeatables.csv.
    2) Дополнительно создаются:
       - items_80_90_all.csv
       - items_80_90_eversong_zulaman.csv
       - items_80_90_eversong_zulaman_with_repeatables.csv

Зачем нужно:
    Проверить несколько вариантов:
        1-80 all
        1-80 Dragonflight
        80-90 all
        80-90 Midnight/Eversong/Zul'Aman
        80-90 with repeatables

Как запускать:
    python build_scenario_datasets_v2.py \
      --expanded-quests data/quests_for_optimization_expanded.csv \
      --items-with-repeatables data/items_with_repeatables.csv \
      --output-dir data/scenario_datasets_v2
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd


def read_items(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)

    if "item_id" not in df.columns:
        df["item_id"] = "quest_" + df["quest_id"].astype(str)

    if "source_type" not in df.columns:
        df["source_type"] = "quest"

    if "level_ref" not in df.columns:
        if "req_level" in df.columns:
            df["level_ref"] = df["req_level"]
        elif "level" in df.columns:
            df["level_ref"] = df["level"]
        else:
            df["level_ref"] = np.nan

    df["level_ref"] = pd.to_numeric(df["level_ref"], errors="coerce")
    df["xp"] = pd.to_numeric(df["xp"], errors="coerce")
    df["time_est_min"] = pd.to_numeric(df["time_est_min"], errors="coerce")

    df = df.dropna(subset=["item_id", "xp", "time_est_min"])
    df = df[(df["xp"] > 0) & (df["time_est_min"] > 0)].copy()

    df["xp_per_min"] = df["xp"] / df["time_est_min"]
    return df


def concat_text(df: pd.DataFrame) -> pd.Series:
    cols = [
        "source_label", "source_url", "source_file", "name", "campaign_source_pages",
        "category", "quest_type", "apr_route_file", "apr_route_name", "apr_activity_types",
    ]
    existing = [c for c in cols if c in df.columns]
    if not existing:
        return pd.Series([""] * len(df), index=df.index)
    return df[existing].fillna("").astype(str).agg(" ".join, axis=1).str.lower()


def masks(df: pd.DataFrame) -> dict[str, pd.Series]:
    text = concat_text(df)

    dragonflight = text.str.contains(
        r"dragonflight|dragon\s*isles|дракон|waking\s*shores|ohn.?ahran|azure\s*span|thaldraszus|valdrakken|ruby\s*life\s*pools",
        regex=True,
        na=False,
    )

    midnight = text.str.contains(
        r"midnight|eversong|zul.?aman|harandar|voidstorm|arator|quel.?thalas|silvermoon",
        regex=True,
        na=False,
    )

    eversong_zulaman = text.str.contains(
        r"eversong|леса\s*вечной\s*песни|zul.?aman|зул.?аман|silvermoon",
        regex=True,
        na=False,
    )

    repeatable = df.get("source_type", pd.Series([""] * len(df), index=df.index)).astype(str).str.contains(
        r"repeatable",
        case=False,
        na=False,
    )

    return {
        "dragonflight": dragonflight,
        "midnight": midnight,
        "eversong_zulaman": eversong_zulaman,
        "repeatable": repeatable,
    }


def save(df: pd.DataFrame, path: Path) -> None:
    df = df.copy().sort_values(["level_ref", "xp_per_min"], ascending=[True, False])
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    print(f"Saved {path}: rows={len(df)} xp={df['xp'].sum():.0f} time_h={df['time_est_min'].sum()/60:.2f}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expanded-quests", required=True)
    parser.add_argument("--items-with-repeatables", required=True)
    parser.add_argument("--output-dir", default="data/scenario_datasets_v2")
    args = parser.parse_args()

    q = read_items(args.expanded_quests)
    full = read_items(args.items_with_repeatables)

    qm = masks(q)
    fm = masks(full)

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)

    q_1_80_all = q[(q["level_ref"] >= 1) & (q["level_ref"] <= 79)].copy()
    q_1_80_dragonflight = q_1_80_all[qm["dragonflight"].loc[q_1_80_all.index]].copy()

    q_80_90_all = q[(q["level_ref"] >= 80) & (q["level_ref"] <= 90)].copy()
    q_80_90_midnight = q_80_90_all[qm["midnight"].loc[q_80_90_all.index]].copy()
    q_80_90_ez = q_80_90_all[qm["eversong_zulaman"].loc[q_80_90_all.index]].copy()

    full_80_90 = full[(full["level_ref"] >= 80) & (full["level_ref"] <= 90)].copy()
    full_80_90_midnight_or_rep = full_80_90[fm["midnight"].loc[full_80_90.index] | fm["repeatable"].loc[full_80_90.index]].copy()
    full_80_90_ez_or_rep = full_80_90[fm["eversong_zulaman"].loc[full_80_90.index] | fm["repeatable"].loc[full_80_90.index]].copy()

    save(q_1_80_all, out / "items_1_80_all.csv")
    save(q_1_80_dragonflight, out / "items_1_80_dragonflight.csv")
    save(q_80_90_all, out / "items_80_90_all.csv")
    save(q_80_90_midnight, out / "items_80_90_midnight.csv")
    save(q_80_90_ez, out / "items_80_90_eversong_zulaman.csv")
    save(full_80_90, out / "items_80_90_all_with_repeatables.csv")
    save(full_80_90_midnight_or_rep, out / "items_80_90_midnight_with_repeatables.csv")
    save(full_80_90_ez_or_rep, out / "items_80_90_eversong_zulaman_with_repeatables.csv")


if __name__ == "__main__":
    main()
