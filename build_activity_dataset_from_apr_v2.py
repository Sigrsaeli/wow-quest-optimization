"""
build_activity_dataset_from_apr_v2.py

Что это:
    Перестраивает APR-активности из apr_route_steps.csv.

Зачем нужно:
    В прошлой версии параметр --route-total-time-min=480 применился к каждому route-файлу отдельно.
    В итоге 6 Midnight route-файлов дали 6 * 480 = 2880 минут.
    Здесь по умолчанию используется global calibration:
        все выбранные APR-шаги вместе суммарно дают 480 минут.

Как запускать:
    python build_activity_dataset_from_apr_v2.py \
      --route-steps data/apr_route_steps.csv \
      --quests data/quests_for_optimization.csv \
      --output data/activities_midnight_8h_v2.csv \
      --include-route-pattern Midnight \
      --exclude-route-pattern Prof-Treasures \
      --route-total-time-min 480 \
      --calibration-mode global
"""

import argparse
import hashlib
import os
from typing import Optional

import numpy as np
import pandas as pd


ACTION_WEIGHTS = {
    "TakePortal": 0.15,
    "UseSpell": 0.15,
    "UseItem": 0.20,
    "BuyMerchant": 0.25,
    "LootItems": 0.50,
    "EnterScenario": 0.25,
    "LeaveScenario": 0.25,
    "EnterInstance": 0.35,
    "LeaveInstance": 0.35,
    "DoScenario": 1.00,
    "Scenario": 1.25,
    "Group": 0.10,
    "Treasure": 0.40,
    "unknown": 0.50,
}


def stable_id(*parts) -> str:
    raw = "|".join(str(p) for p in parts)
    return "apr_" + hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]


def detect_action_from_raw_line(raw_line: str) -> str:
    if not isinstance(raw_line, str):
        return "unknown"
    left = raw_line.strip().split("=", 1)[0].strip()
    if left:
        return left
    return "unknown"


def filter_routes(df: pd.DataFrame, include_pattern: Optional[str], exclude_pattern: Optional[str]) -> pd.DataFrame:
    df = df.copy()

    if "route_file" not in df.columns:
        df["route_file"] = ""
    if "route_name" not in df.columns:
        df["route_name"] = ""

    if include_pattern:
        mask = (
            df["route_file"].fillna("").str.contains(include_pattern, case=False, regex=True)
            | df["route_name"].fillna("").str.contains(include_pattern, case=False, regex=True)
        )
        df = df[mask].copy()

    if exclude_pattern:
        mask = (
            df["route_file"].fillna("").str.contains(exclude_pattern, case=False, regex=True)
            | df["route_name"].fillna("").str.contains(exclude_pattern, case=False, regex=True)
        )
        df = df[~mask].copy()

    return df


def load_quest_lookup(path: str) -> pd.DataFrame:
    quests = pd.read_csv(path)
    quests["quest_id"] = pd.to_numeric(quests["quest_id"], errors="coerce")
    quests = quests.dropna(subset=["quest_id"])
    quests["quest_id"] = quests["quest_id"].astype(int)

    keep_cols = [c for c in ["quest_id", "name", "level", "req_level", "level_ref", "xp"] if c in quests.columns]
    quests = quests[keep_cols].copy()

    if "level_ref" not in quests.columns:
        if "req_level" in quests.columns:
            quests["level_ref"] = quests["req_level"]
        elif "level" in quests.columns:
            quests["level_ref"] = quests["level"]
        else:
            quests["level_ref"] = np.nan

    quests = quests.sort_values("xp", ascending=False).drop_duplicates("quest_id", keep="first")
    return quests


def build_activities(
    route_steps_path: str,
    quests_path: str,
    output_path: str,
    include_pattern: Optional[str],
    exclude_pattern: Optional[str],
    route_total_time_min: float,
    calibration_mode: str,
) -> pd.DataFrame:
    steps = pd.read_csv(route_steps_path)
    steps = filter_routes(steps, include_pattern, exclude_pattern)

    if steps.empty:
        raise ValueError("No APR route steps after filtering.")

    if "quest_id" not in steps.columns:
        raise ValueError("route_steps must contain quest_id.")

    steps["quest_id"] = pd.to_numeric(steps["quest_id"], errors="coerce")
    steps = steps.dropna(subset=["quest_id"]).copy()
    steps["quest_id"] = steps["quest_id"].astype(int)

    if "action" not in steps.columns:
        if "raw_line" in steps.columns:
            steps["action"] = steps["raw_line"].apply(detect_action_from_raw_line)
        else:
            steps["action"] = "unknown"

    if "step_idx" not in steps.columns:
        steps["step_idx"] = np.arange(len(steps))

    if "raw_line" not in steps.columns:
        steps["raw_line"] = ""

    quests = load_quest_lookup(quests_path)

    df = steps.merge(quests, on="quest_id", how="left", suffixes=("", "_quest"))
    df["activity_type"] = df["action"].fillna("unknown")
    df["action_weight"] = df["activity_type"].map(ACTION_WEIGHTS).fillna(ACTION_WEIGHTS["unknown"])

    if "name" not in df.columns:
        df["name"] = None
    df["activity_name"] = df["name"].fillna("unknown_quest_" + df["quest_id"].astype(str))

    if "xp" in df.columns:
        df["quest_xp"] = pd.to_numeric(df["xp"], errors="coerce").fillna(0)
    else:
        df["quest_xp"] = 0.0

    # Важно: XP считается один раз на quest_id, а не на каждый шаг маршрута.
    first_global = df.sort_values(["step_idx"]).drop_duplicates("quest_id", keep="first").index
    df["quest_xp_counted"] = False
    df.loc[first_global, "quest_xp_counted"] = True
    df["xp_est"] = np.where(df["quest_xp_counted"], df["quest_xp"], 0.0)

    if calibration_mode == "global":
        total_weight = df["action_weight"].sum()
        df["time_est_min"] = route_total_time_min * df["action_weight"] / total_weight
    elif calibration_mode == "per_route":
        df["time_est_min"] = 0.0
        for route_file, idx in df.groupby("route_file").groups.items():
            total_weight = df.loc[idx, "action_weight"].sum()
            df.loc[idx, "time_est_min"] = route_total_time_min * df.loc[idx, "action_weight"] / total_weight
    else:
        raise ValueError("calibration_mode must be either global or per_route.")

    df["time_source"] = f"apr_route_calibrated_{calibration_mode}"
    df["xp_source"] = np.where(df["quest_xp_counted"], "quest_xp_once", "duplicate_step_zero_xp")

    df["activity_id"] = [
        stable_id(route_file, step_idx, quest_id, action)
        for route_file, step_idx, quest_id, action in zip(
            df["route_file"], df["step_idx"], df["quest_id"], df["activity_type"]
        )
    ]

    output_cols = [
        "activity_id",
        "activity_type",
        "activity_name",
        "quest_id",
        "route_file",
        "route_name",
        "step_idx",
        "level",
        "req_level",
        "level_ref",
        "quest_xp",
        "quest_xp_counted",
        "xp_est",
        "xp_source",
        "time_est_min",
        "time_source",
        "action_weight",
        "raw_line",
    ]
    output_cols = [c for c in output_cols if c in df.columns]

    out = df[output_cols].copy()
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    out.to_csv(output_path, index=False)

    print(f"Saved: {output_path}")
    print(f"Rows: {len(out)}")
    print(f"Unique quests: {out['quest_id'].nunique()}")
    print(f"Total time: {out['time_est_min'].sum():.2f} min")
    print(f"Total counted XP: {out['xp_est'].sum():.0f}")

    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--route-steps", required=True)
    parser.add_argument("--quests", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--include-route-pattern", default=None)
    parser.add_argument("--exclude-route-pattern", default=None)
    parser.add_argument("--route-total-time-min", type=float, default=480.0)
    parser.add_argument("--calibration-mode", choices=["global", "per_route"], default="global")
    args = parser.parse_args()

    build_activities(
        route_steps_path=args.route_steps,
        quests_path=args.quests,
        output_path=args.output,
        include_pattern=args.include_route_pattern,
        exclude_pattern=args.exclude_route_pattern,
        route_total_time_min=args.route_total_time_min,
        calibration_mode=args.calibration_mode,
    )


if __name__ == "__main__":
    main()
