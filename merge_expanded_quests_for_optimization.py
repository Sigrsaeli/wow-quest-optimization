"""
merge_expanded_quests_for_optimization.py

Что это:
    Объединяет несколько источников квестов:
        - старый quests_bulk_export.csv
        - новый wowhead_quests_expanded.csv
        - campaign quest links из гайдов Wowhead

    Затем готовит обновлённый файл для оптимизации:
        data/quests_for_optimization_expanded.csv

Зачем нужно:
    Для 1-80 нам не хватало данных. Этот merge должен добавить Dragonflight/Dragon Isles квесты
    и пометить те quest_id, которые встречаются на страницах кампании.

Как запускать:
    python merge_expanded_quests_for_optimization.py \
      --quest-files data/quests_bulk_export.csv data/wowhead_quests_expanded.csv \
      --campaign-links data/wowhead_campaign_quest_links.csv \
      --output data/quests_for_optimization_expanded.csv
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd


SIDE_MAP = {
    1: "Alliance",
    2: "Horde",
    3: "Both",
    "1": "Alliance",
    "2": "Horde",
    "3": "Both",
}


def try_numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def estimate_time_min(row: pd.Series) -> float:
    """
    Эвристика времени. Это всё ещё оценка, но лучше, чем пустое время.
    Для campaign-quest даём немного меньшую оценку: они обычно идут плотной цепочкой.
    """
    xp = row.get("xp", np.nan)
    level_ref = row.get("level_ref", np.nan)
    is_campaign = bool(row.get("in_campaign_links", False))

    if pd.isna(xp) or xp <= 0:
        return np.nan

    if xp <= 1_000:
        t = 1.0
    elif xp <= 5_000:
        t = 2.5
    elif xp <= 10_000:
        t = 4.0
    elif xp <= 25_000:
        t = 6.0
    elif xp <= 60_000:
        t = 8.0
    else:
        t = 10.0

    if not pd.isna(level_ref) and level_ref >= 80:
        t *= 1.15

    if is_campaign:
        t *= 0.85

    return round(float(t), 3)


def normalize_input_df(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)

    rename_map = {}
    for c in df.columns:
        lc = c.lower()
        if lc in {"id", "questid", "quest_id"} and c != "quest_id":
            rename_map[c] = "quest_id"
        elif lc in {"title"} and "name" not in df.columns:
            rename_map[c] = "name"
    df = df.rename(columns=rename_map)

    if "quest_id" not in df.columns:
        raise ValueError(f"{path} has no quest_id column")

    df["quest_id"] = try_numeric(df["quest_id"])
    df = df.dropna(subset=["quest_id"]).copy()
    df["quest_id"] = df["quest_id"].astype(int)

    for col in ["level", "req_level", "xp", "side", "category", "quest_type"]:
        if col not in df.columns:
            df[col] = np.nan

    if "name" not in df.columns:
        df["name"] = None

    df["level"] = try_numeric(df["level"])
    df["req_level"] = try_numeric(df["req_level"])
    df["xp"] = try_numeric(df["xp"])

    df["source_file"] = path

    return df


def merge_sources(paths: list[str]) -> pd.DataFrame:
    frames = [normalize_input_df(path) for path in paths]
    all_df = pd.concat(frames, ignore_index=True, sort=False)

    all_df["has_xp"] = all_df["xp"].notna()
    all_df["has_req_level"] = all_df["req_level"].notna()
    all_df["has_name"] = all_df["name"].notna()

    all_df = (
        all_df.sort_values(
            ["quest_id", "has_xp", "has_req_level", "has_name"],
            ascending=[True, False, False, False],
        )
        .drop_duplicates("quest_id", keep="first")
        .drop(columns=["has_xp", "has_req_level", "has_name"])
    )

    return all_df


def add_campaign_links(df: pd.DataFrame, campaign_links_path: Optional[str]) -> pd.DataFrame:
    df = df.copy()
    df["in_campaign_links"] = False
    df["campaign_source_pages"] = ""

    if not campaign_links_path or not os.path.exists(campaign_links_path):
        return df

    links = pd.read_csv(campaign_links_path)
    if links.empty or "quest_id" not in links.columns:
        return df

    links["quest_id"] = pd.to_numeric(links["quest_id"], errors="coerce")
    links = links.dropna(subset=["quest_id"])
    links["quest_id"] = links["quest_id"].astype(int)

    grouped = (
        links.groupby("quest_id")
        .agg(campaign_source_pages=("source_page", lambda x: " | ".join(sorted(set(map(str, x))))[:2000]))
        .reset_index()
    )
    grouped["in_campaign_links"] = True

    df = df.merge(grouped, on="quest_id", how="left", suffixes=("", "_new"))
    df["in_campaign_links"] = df["in_campaign_links_new"].fillna(False)
    df["campaign_source_pages"] = df["campaign_source_pages_new"].fillna("")
    df = df.drop(columns=[c for c in ["in_campaign_links_new", "campaign_source_pages_new"] if c in df.columns])

    return df


def prepare_for_optimization(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    df["level_ref"] = df["req_level"].fillna(df["level"])
    df["side_name"] = df["side"].map(SIDE_MAP).fillna("Unknown")

    df = df[df["xp"].notna() & (df["xp"] > 0)].copy()

    if "time_est_min" not in df.columns:
        df["time_est_min"] = np.nan
    else:
        df["time_est_min"] = pd.to_numeric(df["time_est_min"], errors="coerce")

    mask = df["time_est_min"].isna() | (df["time_est_min"] <= 0)
    df.loc[mask, "time_est_min"] = df.loc[mask].apply(estimate_time_min, axis=1)

    df["time_source"] = np.where(df["in_campaign_links"], "heuristic_campaign_links_v1", "heuristic_v1")
    df["xp_per_min"] = df["xp"] / df["time_est_min"]
    df["item_id"] = "quest_" + df["quest_id"].astype(str)
    df["source_type"] = "quest"

    # Сортировка для удобства просмотра.
    df = df.sort_values(["level_ref", "xp_per_min"], ascending=[True, False])

    preferred_cols = [
        "item_id",
        "quest_id",
        "name",
        "level",
        "req_level",
        "level_ref",
        "xp",
        "time_est_min",
        "time_source",
        "xp_per_min",
        "side",
        "side_name",
        "category",
        "quest_type",
        "source_type",
        "in_campaign_links",
        "campaign_source_pages",
        "source_file",
        "source_label",
        "source_url",
        "fetched_at",
    ]

    cols = [c for c in preferred_cols if c in df.columns] + [c for c in df.columns if c not in preferred_cols]
    return df[cols]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quest-files", nargs="+", required=True)
    parser.add_argument("--campaign-links", default=None)
    parser.add_argument("--output", default="data/quests_for_optimization_expanded.csv")
    args = parser.parse_args()

    df = merge_sources(args.quest_files)
    df = add_campaign_links(df, args.campaign_links)
    out = prepare_for_optimization(df)

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.output, index=False)

    print(f"Saved: {args.output}")
    print(f"Rows: {len(out)}")
    print(f"Campaign-linked quests: {int(out['in_campaign_links'].sum())}")
    print("Level_ref counts:")
    print(out["level_ref"].value_counts(dropna=False).sort_index().tail(30).to_string())


if __name__ == "__main__":
    main()
