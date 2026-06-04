"""
build_final_route_quest_pool_v2.py

Что это:
    Исправленная версия build_final_route_quest_pool.py.

Что исправлено:
    1) Не падает, если follow_the_arrow_route_steps.csv пустой.
    2) Умеет читать route_source CSV с колонками, но без строк.
    3) Сохраняет summary даже при пустом FTA.

Как запускать:
    python build_final_route_quest_pool_v2.py \
      --quests data/quests_for_optimization_expanded.csv \
      --items-with-repeatables data/items_with_repeatables.csv \
      --apr-steps data/apr_route_steps.csv \
      --fta-steps data/follow_the_arrow_route_steps.csv \
      --activity-links data/wowhead_midnight_activity_links.csv \
      --output-dir data/final_route_pools_v2
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd
from pandas.errors import EmptyDataError


def read_optional(path: str | None) -> pd.DataFrame:
    if not path or not os.path.exists(path):
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except EmptyDataError:
        return pd.DataFrame()


def normalize_items(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    if "item_id" not in df.columns:
        df["item_id"] = "quest_" + df["quest_id"].astype(str)
    if "level_ref" not in df.columns:
        df["level_ref"] = df["req_level"] if "req_level" in df.columns else df.get("level", np.nan)
    if "source_type" not in df.columns:
        df["source_type"] = "quest"

    df["level_ref"] = pd.to_numeric(df["level_ref"], errors="coerce")
    df["xp"] = pd.to_numeric(df["xp"], errors="coerce")
    df["time_est_min"] = pd.to_numeric(df["time_est_min"], errors="coerce")
    if "quest_id" in df.columns:
        df["quest_id"] = pd.to_numeric(df["quest_id"], errors="coerce")

    df = df.dropna(subset=["item_id", "xp", "time_est_min"])
    df = df[(df["xp"] > 0) & (df["time_est_min"] > 0)].copy()
    df["xp_per_min"] = df["xp"] / df["time_est_min"]
    return df


def text_blob(df: pd.DataFrame) -> pd.Series:
    cols = ["route_file", "route_name", "raw_line", "source_url", "entity_url", "name", "category", "quest_type"]
    existing = [c for c in cols if c in df.columns]
    if not existing:
        return pd.Series([""] * len(df), index=df.index)
    return df[existing].fillna("").astype(str).agg(" ".join, axis=1).str.lower()


def extract_route_qids(apr: pd.DataFrame, fta: pd.DataFrame, links: pd.DataFrame):
    frames = []
    if not apr.empty and "quest_id" in apr.columns:
        a = apr.copy()
        a["source_kind"] = "apr"
        frames.append(a)
    if not fta.empty and "quest_id" in fta.columns:
        f = fta.copy()
        f["source_kind"] = "follow_the_arrow"
        frames.append(f)
    if not links.empty and {"entity_type", "entity_id"}.issubset(links.columns):
        l = links[links["entity_type"].astype(str).str.lower() == "quest"].copy()
        l["quest_id"] = pd.to_numeric(l["entity_id"], errors="coerce")
        l["source_kind"] = "wowhead_activity_links"
        frames.append(l)

    if not frames:
        return set(), set(), pd.DataFrame(columns=["quest_id", "source_kind"])

    routes = pd.concat(frames, ignore_index=True, sort=False)
    routes["quest_id"] = pd.to_numeric(routes["quest_id"], errors="coerce")
    routes = routes.dropna(subset=["quest_id"]).copy()
    routes["quest_id"] = routes["quest_id"].astype(int)

    if routes.empty:
        return set(), set(), routes

    blob = text_blob(routes)
    ez_mask = blob.str.contains(r"eversong|леса\s*вечной\s*песни|zul.?aman|зул.?аман|silvermoon", regex=True, na=False)
    mid_mask = blob.str.contains(r"midnight|eversong|zul.?aman|harandar|voidstorm|arator|quel.?thalas|silvermoon", regex=True, na=False)

    routes["is_eversong_zulaman_route"] = ez_mask
    routes["is_midnight_route"] = mid_mask

    return set(routes.loc[ez_mask, "quest_id"]), set(routes.loc[mid_mask, "quest_id"]), routes


def save(df: pd.DataFrame, path: Path) -> None:
    df = df.copy()
    if not df.empty:
        df = df.sort_values(["level_ref", "xp_per_min"], ascending=[True, False])
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    print(f"Saved {path}: rows={len(df)} xp={df['xp'].sum() if not df.empty else 0:.0f} time_h={df['time_est_min'].sum()/60 if not df.empty else 0:.2f}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quests", required=True)
    parser.add_argument("--items-with-repeatables", required=True)
    parser.add_argument("--apr-steps", default=None)
    parser.add_argument("--fta-steps", default=None)
    parser.add_argument("--activity-links", default=None)
    parser.add_argument("--output-dir", default="data/final_route_pools_v2")
    args = parser.parse_args()

    quests = normalize_items(args.quests)
    full = normalize_items(args.items_with_repeatables)
    apr = read_optional(args.apr_steps)
    fta = read_optional(args.fta_steps)
    links = read_optional(args.activity_links)

    ez_qids, mid_qids, route_sources = extract_route_qids(apr, fta, links)

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    route_sources.to_csv(out / "route_source_quest_ids.csv", index=False)

    q80 = quests[(quests["level_ref"] >= 80) & (quests["level_ref"] <= 90)].copy()
    f80 = full[(full["level_ref"] >= 80) & (full["level_ref"] <= 90)].copy()
    repeat = f80["source_type"].astype(str).str.contains("repeatable", case=False, na=False)

    save(q80[q80["quest_id"].isin(ez_qids)].copy(), out / "eversong_zulaman_route_items.csv")
    save(f80[f80["quest_id"].isin(ez_qids) | repeat].copy(), out / "eversong_zulaman_route_items_with_repeatables.csv")
    save(q80[q80["quest_id"].isin(mid_qids)].copy(), out / "midnight_route_items.csv")
    save(f80[f80["quest_id"].isin(mid_qids) | repeat].copy(), out / "midnight_route_items_with_repeatables.csv")

    summary = pd.DataFrame(
        [
            {"pool": "eversong_zulaman_qids", "unique_quest_ids": len(ez_qids)},
            {"pool": "midnight_qids", "unique_quest_ids": len(mid_qids)},
            {"pool": "route_sources", "unique_quest_ids": route_sources["quest_id"].nunique() if not route_sources.empty and "quest_id" in route_sources.columns else 0},
            {"pool": "apr_rows", "unique_quest_ids": apr["quest_id"].nunique() if not apr.empty and "quest_id" in apr.columns else 0},
            {"pool": "fta_rows", "unique_quest_ids": fta["quest_id"].nunique() if not fta.empty and "quest_id" in fta.columns else 0},
            {"pool": "activity_link_quest_rows", "unique_quest_ids": links.loc[links["entity_type"].astype(str).str.lower() == "quest", "entity_id"].nunique() if not links.empty and {"entity_type", "entity_id"}.issubset(links.columns) else 0},
        ]
    )
    summary.to_csv(out / "route_pool_summary.csv", index=False)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
