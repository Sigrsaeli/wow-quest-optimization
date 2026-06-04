"""
collect_wowhead_quests_by_urls.py

Что это:
    Расширенный парсер Wowhead quest list pages.
    Он читает страницы вида:
        https://www.wowhead.com/quests/dragonflight
        https://www.wowhead.com/quests/dragonflight/min-req-level:1/max-req-level:10
        https://www.wowhead.com/ru/quests/min-level:80/max-level:90/min-req-level:80/side:3

    Внутри Wowhead такие таблицы обычно лежат в JS-блоке:
        new Listview({ template: 'quest', data: [...] })

Зачем нужно:
    1) Добрать квесты Dragonflight / Dragon Isles для уровня 1-80.
    2) Полнее собрать квесты 80-90, включая несколько фильтрованных страниц.
    3) Избежать ограничения на первые 1000 строк за счёт дробления запросов по уровням.

Как лучше запускать:
    python collect_wowhead_quests_by_urls.py \
      --preset dragonflight_midnight \
      --output data/wowhead_quests_expanded.csv \
      --snapshots-dir data/wowhead_snapshots_expanded \
      --sleep-sec 1.0

Если хочешь подать свои ссылки:
    python collect_wowhead_quests_by_urls.py \
      --urls-file data/wowhead_urls.txt \
      --output data/wowhead_quests_custom.csv
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import quote, urlparse

import chompjs
import pandas as pd
import requests
from tqdm import tqdm


WOWHEAD_BASE = "https://www.wowhead.com"


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def request_text(url: str, sleep_sec: float = 1.0) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (compatible; OptimizationCourseProject/0.3; "
            "educational one-time data collection)"
        ),
        "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
    }
    response = requests.get(url, headers=headers, timeout=45)
    response.raise_for_status()
    if sleep_sec > 0:
        time.sleep(sleep_sec)
    return response.text


def safe_filename_from_url(url: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", url)
    return name[:220] + ".html"


def save_snapshot(url: str, html: str, snapshots_dir: Optional[str]) -> None:
    if not snapshots_dir:
        return
    Path(snapshots_dir).mkdir(parents=True, exist_ok=True)
    path = Path(snapshots_dir) / safe_filename_from_url(url)
    path.write_text(html, encoding="utf-8")


def extract_balanced_array(text: str, start_pos: int) -> str:
    array_start = text.find("[", start_pos)
    if array_start == -1:
        raise ValueError("No '[' found after data:")

    depth = 0
    in_string: Optional[str] = None
    escape = False

    for i in range(array_start, len(text)):
        ch = text[i]

        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == in_string:
                in_string = None
            continue

        if ch in ("'", '"'):
            in_string = ch
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return text[array_start : i + 1]

    raise ValueError("Could not find matching ']' for data array")


def iter_listview_blocks(html: str) -> Iterable[tuple[int, str]]:
    """
    Возвращает позиции всех new Listview(...) блоков.
    Дальше мы проверяем, содержит ли блок template:'quest'.
    """
    for match in re.finditer(r"new\s+Listview\s*\(", html):
        start = match.start()
        # Берём фрагмент с запасом. Данные могут быть большими.
        yield start, html[start : start + 3_000_000]


def extract_quest_rows_from_html(html: str) -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    warnings: list[str] = []

    for pos, block in iter_listview_blocks(html):
        # Проверяем, что это quest-listview.
        if not re.search(r"template\s*:\s*['\"]quest['\"]", block[:5000]):
            continue

        if "_truncated" in block[:5000]:
            warnings.append("Wowhead Listview seems truncated; use narrower filters.")

        data_pos = block.find("data:")
        if data_pos == -1:
            warnings.append(f"Quest Listview at pos {pos}: no data field found.")
            continue

        try:
            js_array = extract_balanced_array(block, data_pos)
            parsed = chompjs.parse_js_object(js_array)
            if isinstance(parsed, list):
                rows.extend([x for x in parsed if isinstance(x, dict)])
            else:
                warnings.append(f"Quest Listview at pos {pos}: parsed data is not a list.")
        except Exception as e:
            warnings.append(f"Quest Listview at pos {pos}: parse error: {e}")

    return rows, warnings


def try_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        if isinstance(value, str):
            value = value.replace(",", "").strip()
        return int(float(value))
    except Exception:
        return None


def safe_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def normalize_quest_row(row: Dict[str, Any], source_url: str, source_label: str) -> Optional[Dict[str, Any]]:
    qid = row.get("id") or row.get("quest_id") or row.get("questId") or row.get("questID")
    qid = try_int(qid)
    if qid is None:
        return None

    name = row.get("name") or row.get("title")

    level = (
        row.get("level")
        or row.get("lvl")
        or row.get("suggestedplayers_level")
    )
    req_level = (
        row.get("reqlevel")
        or row.get("req_level")
        or row.get("requiredlevel")
        or row.get("minlevel")
        or row.get("min_level")
    )

    xp = (
        row.get("xp")
        or row.get("experience")
        or row.get("rewardxp")
        or row.get("reward_xp")
    )

    category = row.get("category") or row.get("cat")
    quest_type = row.get("type")
    side = row.get("side")

    return {
        "quest_id": qid,
        "name": safe_str(name),
        "level": try_int(level),
        "req_level": try_int(req_level),
        "xp": try_int(xp),
        "category": safe_str(category),
        "quest_type": safe_str(quest_type),
        "side": safe_str(side),
        "source_label": source_label,
        "source_url": source_url,
        "raw_json": json.dumps(row, ensure_ascii=False),
        "fetched_at": now_utc(),
    }


def generate_preset_urls(preset: str) -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []

    if preset in {"dragonflight", "dragonflight_midnight"}:
        # Базовая страница всех Dragonflight quests.
        urls.append(("dragonflight_all", f"{WOWHEAD_BASE}/quests/dragonflight"))

        # Дробление по требуемому уровню, чтобы обходить ограничение 1000 строк.
        # В WoW Midnight старые кампании могут скейлиться, поэтому собираем широко.
        for a in range(1, 80, 10):
            b = min(a + 9, 79)
            urls.append((
                f"dragonflight_req_{a}_{b}",
                f"{WOWHEAD_BASE}/quests/dragonflight/min-req-level:{a}/max-req-level:{b}",
            ))

        # Отдельно уровни 1-79 без жёсткого expansion slug на случай, если Dragon Isles
        # квесты не все размечены как /dragonflight.
        for a in range(1, 80, 10):
            b = min(a + 9, 79)
            urls.append((
                f"all_quests_req_{a}_{b}",
                f"{WOWHEAD_BASE}/quests/min-req-level:{a}/max-req-level:{b}",
            ))

    if preset in {"midnight", "dragonflight_midnight"}:
        # URL пользователя: Both side, req 80, levels 80-90.
        urls.append((
            "midnight_80_90_both_user_filter",
            f"{WOWHEAD_BASE}/quests/min-level:80/max-level:90/min-req-level:80/side:3",
        ))
        urls.append(("midnight_all", f"{WOWHEAD_BASE}/quests/midnight"))

        for a in range(80, 91):
            urls.append((
                f"midnight_req_{a}",
                f"{WOWHEAD_BASE}/quests/min-level:80/max-level:90/min-req-level:{a}/max-req-level:{a}/side:3",
            ))

    return urls


def load_urls_from_file(path: str) -> list[tuple[str, str]]:
    result = []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        if "," in line:
            label, url = line.split(",", 1)
            result.append((label.strip(), url.strip()))
        else:
            result.append((f"url_{line_no}", line))

    return result


def collect(urls: list[tuple[str, str]], output: str, snapshots_dir: Optional[str], sleep_sec: float) -> pd.DataFrame:
    all_rows: list[dict] = []
    all_warnings: list[dict] = []

    for label, url in tqdm(urls, desc="Wowhead URLs"):
        try:
            html = request_text(url, sleep_sec=sleep_sec)
            save_snapshot(url, html, snapshots_dir)

            rows, warnings = extract_quest_rows_from_html(html)

            for w in warnings:
                all_warnings.append({"source_label": label, "source_url": url, "warning": w})

            for row in rows:
                norm = normalize_quest_row(row, source_url=url, source_label=label)
                if norm:
                    all_rows.append(norm)

            print(f"{label}: {len(rows)} raw rows")

        except Exception as e:
            all_warnings.append({"source_label": label, "source_url": url, "warning": f"REQUEST_OR_PARSE_FAILED: {e}"})
            print(f"FAILED {label}: {e}")

    df = pd.DataFrame(all_rows)

    if not df.empty:
        # Для дубликатов quest_id сохраняем самую информативную строку:
        # сначала с XP, потом с req_level, потом наиболее свежую.
        df["has_xp"] = df["xp"].notna()
        df["has_req_level"] = df["req_level"].notna()
        df = (
            df.sort_values(["quest_id", "has_xp", "has_req_level"], ascending=[True, False, False])
            .drop_duplicates("quest_id", keep="first")
            .drop(columns=["has_xp", "has_req_level"])
            .sort_values("quest_id")
        )

    Path(output).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output, index=False)

    warnings_path = str(Path(output).with_suffix(".warnings.csv"))
    pd.DataFrame(all_warnings).to_csv(warnings_path, index=False)

    print(f"Saved quests: {output} rows={len(df)}")
    print(f"Saved warnings: {warnings_path} rows={len(all_warnings)}")
    return df


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preset", choices=["dragonflight", "midnight", "dragonflight_midnight"], default=None)
    parser.add_argument("--urls-file", default=None)
    parser.add_argument("--output", default="data/wowhead_quests_expanded.csv")
    parser.add_argument("--snapshots-dir", default=None)
    parser.add_argument("--sleep-sec", type=float, default=1.0)
    args = parser.parse_args()

    urls: list[tuple[str, str]] = []
    if args.preset:
        urls.extend(generate_preset_urls(args.preset))
    if args.urls_file:
        urls.extend(load_urls_from_file(args.urls_file))

    if not urls:
        raise ValueError("Provide --preset and/or --urls-file")

    # Дедуп URLs, сохраняя порядок.
    seen = set()
    unique_urls = []
    for label, url in urls:
        if url not in seen:
            unique_urls.append((label, url))
            seen.add(url)

    collect(unique_urls, args.output, args.snapshots_dir, args.sleep_sec)


if __name__ == "__main__":
    main()
