"""
create_scenario_config_v2.py

Что это:
    Исправленная версия scenario_config.

Зачем нужно:
    В предыдущем config сегмент 1-80 фильтровался как min_level=1, max_level=80.
    Из-за этого в решение 1-80 попадали активности с level_ref=80:
    Midnight delves/dungeons и квесты 80 уровня.
    Для задачи "достичь 80 уровня" это некорректно.

Что меняется:
    target XP для 1-80 остаётся суммой 1-2 ... 79-80.
    Но фильтр оптимизации для 1-80 становится:
        optimizer_min_level = 1
        optimizer_max_level = 79

    Для 80-90:
        optimizer_min_level = 80
        optimizer_max_level = 90

Как запускать:
    python create_scenario_config_v2.py \
      --xp-summary data/xp_targets_midnight_summary.json \
      --output data/scenario_config_v2.json

Если хочешь использовать target XP 80-90 = 4,963,065:
    python create_scenario_config_v2.py \
      --xp-summary data/xp_targets_midnight_summary.json \
      --output data/scenario_config_v2.json \
      --override-80-90-xp 4963065
"""

import argparse
import json
import os
from datetime import datetime, timezone


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--xp-summary", default="data/xp_targets_midnight_summary.json")
    parser.add_argument("--output", default="data/scenario_config_v2.json")
    parser.add_argument("--override-1-80-xp", type=float, default=None)
    parser.add_argument("--override-80-90-xp", type=float, default=None)
    parser.add_argument("--target-hours-1-80", type=float, default=20.0)
    parser.add_argument("--target-hours-80-90", type=float, default=8.0)
    args = parser.parse_args()

    with open(args.xp_summary, "r", encoding="utf-8") as f:
        xp_summary = json.load(f)

    xp_1_80 = args.override_1_80_xp if args.override_1_80_xp is not None else xp_summary["xp_1_80"]
    xp_80_90 = args.override_80_90_xp if args.override_80_90_xp is not None else xp_summary["xp_80_90"]

    config = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_xp_summary": args.xp_summary,
        "segments": [
            {
                "name": "1-80",
                "description": "Reach level 80. Items with level_ref=80 are excluded.",
                "target_xp": float(xp_1_80),
                "target_time_hours": float(args.target_hours_1_80),
                "target_time_min": float(args.target_hours_1_80 * 60),
                "optimizer_min_level": 1,
                "optimizer_max_level": 79,
                "reported_level_range": "1-80",
            },
            {
                "name": "80-90",
                "description": "Reach level 90 starting from level 80.",
                "target_xp": float(xp_80_90),
                "target_time_hours": float(args.target_hours_80_90),
                "target_time_min": float(args.target_hours_80_90 * 60),
                "optimizer_min_level": 80,
                "optimizer_max_level": 90,
                "reported_level_range": "80-90",
            },
        ],
        "notes": [
            "optimizer_min_level/optimizer_max_level are filtering bounds for available items.",
            "For reaching level 80, level_ref=80 items are excluded because they should not be used before reaching 80.",
            "Time thresholds are scenario assumptions.",
        ],
    }

    os.makedirs(os.path.dirname(args.output), exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

    print(f"Saved: {args.output}")
    print(json.dumps(config, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
