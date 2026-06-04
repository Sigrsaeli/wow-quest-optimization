from __future__ import annotations

import argparse
import os
from typing import Optional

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


def normalize_side(value) -> str:
    if pd.isna(value):
        return "Unknown"
    return SIDE_MAP.get(value, SIDE_MAP.get(str(value), str(value)))


def estimate_time_min(row: pd.Series, mode: str = "heuristic_v0") -> float:
    xp = row.get("xp", np.nan)
    level = row.get("level", np.nan)
    quest_type = str(row.get("quest_type", "")).lower()
    category = str(row.get("category", "")).lower()

    if pd.isna(xp) or xp <= 0:
        return np.nan

    if xp <= 1_000:
        time_min = 1.0
    elif xp <= 5_000:
        time_min = 2.5
    elif xp <= 10_000:
        time_min = 4.0
    elif xp <= 25_000:
        time_min = 6.0
    elif xp <= 60_000:
        time_min = 8.0
    else:
        time_min = 10.0

    if pd.notna(level) and level >= 80:
        time_min *= 1.15

    if "campaign" in quest_type or "campaign" in category:
        time_min *= 1.10

    if mode == "speedrun_v0":
        time_min *= 0.30
    elif mode == "optimized_v0":
        time_min *= 0.50
    elif mode != "heuristic_v0":
        raise ValueError(f"Unknown time mode: {mode}")

    return round(float(time_min), 3)


def apply_manual_time(df: pd.DataFrame, manual_path: Optional[str]) -> pd.DataFrame:
    if not manual_path or not os.path.exists(manual_path):
        return df

    manual = pd.read_csv(manual_path)
    if "quest_id" not in manual.columns or "time_est_min" not in manual.columns:
        raise ValueError("manual time file must contain quest_id,time_est_min")

    manual = manual[["quest_id", "time_est_min"]].copy()
    manual["quest_id"] = pd.to_numeric(manual["quest_id"], errors="coerce")
    manual["time_est_min"] = pd.to_numeric(manual["time_est_min"], errors="coerce")
    manual = manual.dropna(subset=["quest_id", "time_est_min"])
    manual["quest_id"] = manual["quest_id"].astype(int)
    manual = manual.drop_duplicates("quest_id", keep="last")

    out = df.merge(manual, on="quest_id", how="left", suffixes=("", "_manual"))
    mask = out["time_est_min_manual"].notna()
    out.loc[mask, "time_est_min"] = out.loc[mask, "time_est_min_manual"]
    out.loc[mask, "time_source"] = "manual"
    out = out.drop(columns=["time_est_min_manual"])
    return out


def prepare(input_path: str, output_path: str, manual_time_path: Optional[str], time_mode: str) -> pd.DataFrame:
    df = pd.read_csv(input_path)
    df = df.copy()

    if "quest_id" not in df.columns:
        raise ValueError("input must contain quest_id")
    if "xp" not in df.columns:
        raise ValueError("input must contain xp")

    df["quest_id"] = try_numeric(df["quest_id"]).astype("Int64")
    df["xp"] = try_numeric(df["xp"])

    if "level" not in df.columns:
        df["level"] = np.nan
    if "req_level" not in df.columns:
        df["req_level"] = np.nan
    if "side" not in df.columns:
        df["side"] = np.nan
    if "name" not in df.columns:
        df["name"] = df["quest_id"].astype(str)
    if "category" not in df.columns:
        df["category"] = ""
    if "quest_type" not in df.columns:
        df["quest_type"] = ""
    if "source" not in df.columns:
        df["source"] = "unknown"
    if "source_slug" not in df.columns:
        df["source_slug"] = ""

    df["level"] = try_numeric(df["level"])
    df["req_level"] = try_numeric(df["req_level"])
    df["side_name"] = df["side"].apply(normalize_side)

    df = df.dropna(subset=["quest_id", "xp"])
    df = df[(df["xp"] > 0)].copy()
    df["quest_id"] = df["quest_id"].astype(int)

    df["time_est_min"] = df.apply(lambda row: estimate_time_min(row, mode=time_mode), axis=1)
    df["time_source"] = time_mode
    df = apply_manual_time(df, manual_time_path)

    df = df.dropna(subset=["time_est_min"])
    df = df[df["time_est_min"] > 0].copy()
    df["xp_per_min"] = df["xp"] / df["time_est_min"]

    level_ref = df["req_level"].where(df["req_level"].notna(), df["level"])
    df["level_ref"] = level_ref

    columns = [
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
        "source",
        "source_slug",
        "source_url",
        "fetched_at",
    ]
    columns = [c for c in columns if c in df.columns]
    df = df[columns].sort_values(["level_ref", "xp_per_min"], ascending=[True, False])

    parent = os.path.dirname(output_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    df.to_csv(output_path, index=False)
    return df


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="data/quests_bulk_export.csv")
    parser.add_argument("--output", default="data/quests_for_optimization.csv")
    parser.add_argument("--manual-time", default="data/manual_time_estimates.csv")
    parser.add_argument("--time-mode", default="heuristic_v0", choices=["heuristic_v0", "optimized_v0", "speedrun_v0"])
    args = parser.parse_args()

    manual = args.manual_time if args.manual_time and os.path.exists(args.manual_time) else None
    df = prepare(args.input, args.output, manual, args.time_mode)
    print(f"saved: {args.output}")
    print(f"rows: {len(df)}")


if __name__ == "__main__":
    main()
