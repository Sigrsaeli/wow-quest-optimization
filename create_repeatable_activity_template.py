"""
create_repeatable_activity_template.py

Что это:
    Создаёт шаблон data/repeatable_activities_template.csv.

Зачем нужно:
    Обычные квесты моделируются как 0-1:
        x_i ∈ {0, 1}

    Но делвы, инстансы, фарм спотов и похожие активности могут повторяться.
    Для них вводим:
        z_i ∈ {0, 1, ..., max_repeats_i}

    Чтобы использовать обычный 0-1 DP, мы разворачиваем повторяемую активность
    в max_repeats отдельных копий.

Как запускать:
    python create_repeatable_activity_template.py

После запуска:
    Заполни/поправь CSV вручную:
        data/repeatable_activities_template.csv

Поля:
    activity_id            уникальный ID активности
    name                   название
    activity_type          delve / dungeon / grind / scenario / other
    min_level              минимальный уровень
    max_level              максимальный уровень
    xp                     опыт за одно прохождение
    time_est_min           время одного прохождения
    max_repeats            сколько раз максимум можно учитывать
    source_note            комментарий/источник
"""

import os
import pandas as pd


def main() -> None:
    os.makedirs("data", exist_ok=True)
    output = "data/repeatable_activities_template.csv"

    rows = [
        {
            "activity_id": "repeatable_delve_example",
            "name": "Delve run example",
            "activity_type": "delve",
            "min_level": 80,
            "max_level": 90,
            "xp": "",
            "time_est_min": "",
            "max_repeats": 3,
            "source_note": "Заполнить вручную: пример делва, который игрок проходил несколько раз.",
        },
        {
            "activity_id": "repeatable_dungeon_example",
            "name": "Dungeon run example",
            "activity_type": "dungeon",
            "min_level": 80,
            "max_level": 90,
            "xp": "",
            "time_est_min": "",
            "max_repeats": 3,
            "source_note": "Заполнить вручную: пример инстанса/подземелья.",
        },
        {
            "activity_id": "repeatable_grind_example",
            "name": "Grinding spot example",
            "activity_type": "grind",
            "min_level": 1,
            "max_level": 80,
            "xp": "",
            "time_est_min": "",
            "max_repeats": 10,
            "source_note": "Опционально: фарм мобов/спотов, если будем добавлять.",
        },
    ]

    pd.DataFrame(rows).to_csv(output, index=False)
    print(f"Saved: {output}")


if __name__ == "__main__":
    main()
