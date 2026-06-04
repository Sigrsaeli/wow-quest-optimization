from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import chompjs
import pandas as pd
import requests
from tqdm import tqdm


DEFAULT_URLS = [
    "https://www.wowhead.com/quests",
    "https://www.wowhead.com/quests/midnight",
    "https://www.wowhead.com/quests/the-war-within",
    "https://www.wowhead.com/quests/dragonflight",
    "https://www.wowhead.com/quests/shadowlands",
    "https://www.wowhead.com/quests/battle-for-azeroth",
    "https://www.wowhead.com/quests/legion",
    "https://www.wowhead.com/quests/warlords-of-draenor",
    "https://www.wowhead.com/quests/mists-of-pandaria",
    "https://www.wowhead.com/quests/cataclysm",
    "https://www.wowhead.com/quests/wrath-of-the-lich-king",
    "https://www.wowhead.com/quests/the-burning-crusade",
    "https://www.wowhead.com/quests/classic",
]


SIDE_MAP = {
    1: "Alliance",
    2: "Horde",
    3: "Both",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db(db_path: str) -> None:
    parent = os.path.dirname(db_path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    with sqlite3.connect(db_path) as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS quests (
                quest_id INTEGER PRIMARY KEY,
                name TEXT,
                source TEXT,
                source_url TEXT,
                source_slug TEXT,
                level INTEGER,
                req_level INTEGER,
                xp INTEGER,
                category TEXT,
                area TEXT,
                quest_type TEXT,
                side TEXT,
                side_name TEXT,
                raw_json TEXT,
                fetched_at TEXT
            )
            """
        )
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS source_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT,
                source_url TEXT,
                fetched_at TEXT,
                raw_text TEXT
            )
            """
        )


def save_snapshot(db_path: str, source_url: str, raw_text: str) -> None:
    with sqlite3.connect(db_path) as con:
        con.execute(
            """
            INSERT INTO source_snapshots(source, source_url, fetched_at, raw_text)
            VALUES (?, ?, ?, ?)
            """,
            ("wowhead", source_url, now_utc(), raw_text),
        )


def upsert_quest(db_path: str, quest: dict[str, Any]) -> None:
    with sqlite3.connect(db_path) as con:
        con.execute(
            """
            INSERT INTO quests (
                quest_id, name, source, source_url, source_slug, level, req_level, xp,
                category, area, quest_type, side, side_name, raw_json, fetched_at
            )
            VALUES (
                :quest_id, :name, :source, :source_url, :source_slug, :level, :req_level, :xp,
                :category, :area, :quest_type, :side, :side_name, :raw_json, :fetched_at
            )
            ON CONFLICT(quest_id) DO UPDATE SET
                name = COALESCE(excluded.name, quests.name),
                source = excluded.source,
                source_url = excluded.source_url,
                source_slug = excluded.source_slug,
                level = COALESCE(excluded.level, quests.level),
                req_level = COALESCE(excluded.req_level, quests.req_level),
                xp = COALESCE(excluded.xp, quests.xp),
                category = COALESCE(excluded.category, quests.category),
                area = COALESCE(excluded.area, quests.area),
                quest_type = COALESCE(excluded.quest_type, quests.quest_type),
                side = COALESCE(excluded.side, quests.side),
                side_name = COALESCE(excluded.side_name, quests.side_name),
                raw_json = excluded.raw_json,
                fetched_at = excluded.fetched_at
            """,
            quest,
        )


def request_text(url: str, sleep_sec: float = 1.0) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 compatible; OptimizationCourseProject/0.2; "
            "educational one-time data collection"
        )
    }
    response = requests.get(url, headers=headers, timeout=45)
    response.raise_for_status()
    if sleep_sec > 0:
        time.sleep(sleep_sec)
    return response.text


def extract_balanced_js_array(text: str, start_pos: int) -> str:
    array_start = text.find("[", start_pos)
    if array_start == -1:
        raise ValueError("No '[' after data:")

    depth = 0
    in_string: Optional[str] = None
    escape = False

    for i in range(array_start, len(text)):
        char = text[i]

        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == in_string:
                in_string = None
            continue

        if char in ("'", '"'):
            in_string = char
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return text[array_start : i + 1]

    raise ValueError("No end of JS array")


def find_listview_positions(html: str) -> list[int]:
    positions = []
    for pattern in ["template: 'quest'", 'template: "quest"']:
        start = 0
        while True:
            pos = html.find(pattern, start)
            if pos == -1:
                break
            positions.append(pos)
            start = pos + len(pattern)
    return sorted(set(positions))


def extract_wowhead_quest_rows(html: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    positions = find_listview_positions(html)

    for pos in positions:
        data_pos = html.find("data:", pos)
        if data_pos == -1:
            continue
        try:
            js_array = extract_balanced_js_array(html, data_pos)
            parsed = chompjs.parse_js_object(js_array)
            if isinstance(parsed, list):
                rows.extend([x for x in parsed if isinstance(x, dict)])
        except Exception:
            continue

    dedup = {}
    for row in rows:
        qid = row.get("id")
        if qid is not None:
            dedup[int(qid)] = row
    return list(dedup.values())


def try_int(value: Any) -> Optional[int]:
    if value is None or pd.isna(value):
        return None
    try:
        return int(value)
    except Exception:
        return None


def safe_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def slug_from_url(url: str) -> str:
    tail = url.rstrip("/").split("/")[-1]
    return tail or "quests"


def normalize_row(row: dict[str, Any], source_url: str) -> Optional[dict[str, Any]]:
    quest_id = row.get("id")
    if quest_id is None:
        return None

    side = row.get("side")
    side_int = try_int(side)
    side_name = SIDE_MAP.get(side_int, None)

    return {
        "quest_id": int(quest_id),
        "name": row.get("name") or row.get("title"),
        "source": "wowhead",
        "source_url": source_url,
        "source_slug": slug_from_url(source_url),
        "level": try_int(row.get("level")),
        "req_level": try_int(row.get("reqlevel") or row.get("req_level") or row.get("requiredlevel")),
        "xp": try_int(row.get("xp") or row.get("experience") or row.get("rewardxp")),
        "category": safe_str(row.get("category") or row.get("cat")),
        "area": safe_str(row.get("zone") or row.get("area")),
        "quest_type": safe_str(row.get("type")),
        "side": safe_str(side),
        "side_name": side_name,
        "raw_json": json.dumps(row, ensure_ascii=False),
        "fetched_at": now_utc(),
    }


def read_urls(args: argparse.Namespace) -> list[str]:
    urls: list[str] = []

    if args.urls_file:
        with open(args.urls_file, "r", encoding="utf-8") as f:
            urls.extend([line.strip() for line in f if line.strip() and not line.strip().startswith("#")])

    if args.url:
        urls.extend(args.url)

    if args.use_default_urls:
        urls.extend(DEFAULT_URLS)

    urls = list(dict.fromkeys(urls))
    if not urls:
        urls = DEFAULT_URLS
    return urls


def export_csv(db_path: str, csv_path: str) -> None:
    parent = os.path.dirname(csv_path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    with sqlite3.connect(db_path) as con:
        df = pd.read_sql_query(
            """
            SELECT
                quest_id, name, source, source_url, source_slug, level, req_level, xp,
                category, area, quest_type, side, side_name, fetched_at
            FROM quests
            ORDER BY COALESCE(req_level, level, 0), quest_id
            """,
            con,
        )
    df.to_csv(csv_path, index=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/wow_quests_bulk.sqlite")
    parser.add_argument("--csv", default="data/quests_bulk_export.csv")
    parser.add_argument("--url", action="append", default=[])
    parser.add_argument("--urls-file", default=None)
    parser.add_argument("--use-default-urls", action="store_true")
    parser.add_argument("--limit-per-url", type=int, default=None)
    parser.add_argument("--sleep-sec", type=float, default=1.0)
    parser.add_argument("--save-snapshots", action="store_true")
    args = parser.parse_args()

    urls = read_urls(args)
    init_db(args.db)

    for url in tqdm(urls, desc="Wowhead URLs"):
        try:
            html = request_text(url, sleep_sec=args.sleep_sec)
            if args.save_snapshots:
                save_snapshot(args.db, url, html)

            rows = extract_wowhead_quest_rows(html)
            if args.limit_per_url:
                rows = rows[: args.limit_per_url]

            for row in rows:
                normalized = normalize_row(row, url)
                if normalized:
                    upsert_quest(args.db, normalized)

            print(f"{url}: {len(rows)} rows")
        except Exception as e:
            print(f"ERROR {url}: {e}")

    export_csv(args.db, args.csv)
    print(f"saved: {args.csv}")


if __name__ == "__main__":
    main()
