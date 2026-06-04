"""
create_midnight_xp_targets.py

Что это:
    Создаёт таблицу XP-требований по уровням Midnight на основе найденной тобой таблицы.
    На выходе будут:
        data/xp_targets_midnight.csv
        data/xp_targets_midnight_summary.json

Зачем нужно:
    Чтобы не задавать target XP руками в командах.
    Для сегмента 1-80 target XP берём как сумму уровней 1-2 ... 79-80.
    Для сегмента 80-90 target XP берём как сумму уровней 80-81 ... 89-90.

Важно:
    В открытых источниках встречаются разные версии XP для 80-90.
    Поэтому скрипт сохраняет именно numbers_from_user_table.
    Если решим использовать другой target XP, его можно задать в scenario_config.json.

Как запускать:
    python create_midnight_xp_targets.py
"""

import json
import os
from datetime import datetime, timezone

import pandas as pd


MIDNIGHT_XP_ROWS = [
    ("1-2", 250),
    ("2-3", 655),
    ("3-4", 1245),
    ("4-5", 2025),
    ("5-6", 2995),
    ("6-7", 4155),
    ("7-8", 5505),
    ("8-9", 7040),
    ("9-10", 8770),
    ("10-11", 10590),
    ("11-12", 11685),
    ("12-13", 12795),
    ("13-14", 13920),
    ("14-15", 15055),
    ("15-16", 16210),
    ("16-17", 17380),
    ("17-18", 18560),
    ("18-19", 19755),
    ("19-20", 20970),
    ("20-21", 22195),
    ("21-22", 23435),
    ("22-23", 24690),
    ("23-24", 25960),
    ("24-25", 27245),
    ("25-26", 28545),
    ("26-27", 29860),
    ("27-28", 31190),
    ("28-29", 32535),
    ("29-30", 33890),
    ("30-31", 32075),
    ("31-32", 32700),
    ("32-33", 33295),
    ("33-34", 33865),
    ("34-35", 34410),
    ("35-36", 34925),
    ("36-37", 35415),
    ("37-38", 35875),
    ("38-39", 36310),
    ("39-40", 36720),
    ("40-41", 37100),
    ("41-42", 37450),
    ("42-43", 37780),
    ("43-44", 38075),
    ("44-45", 38350),
    ("45-46", 38595),
    ("46-47", 38810),
    ("47-48", 39000),
    ("48-49", 39165),
    ("49-50", 39300),
    ("50-51", 40435),
    ("51-52", 41590),
    ("52-53", 42750),
    ("53-54", 43930),
    ("54-55", 45120),
    ("55-56", 46325),
    ("56-57", 47545),
    ("57-58", 48775),
    ("58-59", 50020),
    ("59-60", 51280),
    ("60-61", 52555),
    ("61-62", 53840),
    ("62-63", 55140),
    ("63-64", 56455),
    ("64-65", 57780),
    ("65-66", 59120),
    ("66-67", 60475),
    ("67-68", 61845),
    ("68-69", 63225),
    ("69-70", 64620),
    ("70-71", 58645),
    ("71-72", 60335),
    ("72-73", 62045),
    ("73-74", 63780),
    ("74-75", 65540),
    ("75-76", 67325),
    ("76-77", 69130),
    ("77-78", 70965),
    ("78-79", 72820),
    ("79-80", 74700),
    ("80-81", 302795),
    ("81-82", 317540),
    ("82-83", 332545),
    ("83-84", 347805),
    ("84-85", 363320),
    ("85-86", 379095),
    ("86-87", 395120),
    ("87-88", 411405),
    ("88-89", 427940),
    ("89-90", 444735),
]


def parse_level_range(level_range: str) -> tuple[int, int]:
    left, right = level_range.split("-")
    return int(left), int(right)


def main() -> None:
    rows = []
    for level_range, xp in MIDNIGHT_XP_ROWS:
        start, end = parse_level_range(level_range)
        rows.append(
            {
                "level_range": level_range,
                "start_level": start,
                "end_level": end,
                "xp_required": xp,
                "source_note": "numbers_from_user_table",
            }
        )

    df = pd.DataFrame(rows)

    os.makedirs("data", exist_ok=True)
    csv_path = "data/xp_targets_midnight.csv"
    json_path = "data/xp_targets_midnight_summary.json"

    df.to_csv(csv_path, index=False)

    xp_1_80 = float(df[(df["start_level"] >= 1) & (df["end_level"] <= 80)]["xp_required"].sum())
    xp_80_90 = float(df[(df["start_level"] >= 80) & (df["end_level"] <= 90)]["xp_required"].sum())
    xp_1_90 = xp_1_80 + xp_80_90

    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "csv_path": csv_path,
        "xp_1_80": xp_1_80,
        "xp_80_90": xp_80_90,
        "xp_1_90": xp_1_90,
        "note": "80-90 values may differ from other public sources; this file follows the user-provided table.",
    }

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"Saved: {csv_path}")
    print(f"Saved: {json_path}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
