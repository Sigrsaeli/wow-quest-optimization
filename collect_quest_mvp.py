import argparse
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import chompjs
import pandas as pd
import requests
from dotenv import load_dotenv
from tqdm import tqdm


DEFAULT_WOWHEAD_URL = "https://www.wowhead.com/quests/midnight"


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db(db_path: str) -> None:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)

    with sqlite3.connect(db_path) as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS quests (
                quest_id INTEGER PRIMARY KEY,
                name TEXT,
                expansion TEXT,
                source TEXT,
                level INTEGER,
                req_level INTEGER,
                xp INTEGER,
                category TEXT,
                area TEXT,
                quest_type TEXT,
                side TEXT,
                time_est_min REAL,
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
                url TEXT,
                fetched_at TEXT,
                raw_text TEXT
            )
            """
        )


def save_snapshot(db_path: str, source: str, url: str, raw_text: str) -> None:
    with sqlite3.connect(db_path) as con:
        con.execute(
            """
            INSERT INTO source_snapshots(source, url, fetched_at, raw_text)
            VALUES (?, ?, ?, ?)
            """,
            (source, url, now_utc(), raw_text),
        )


def upsert_quest(db_path: str, quest: Dict[str, Any]) -> None:
    with sqlite3.connect(db_path) as con:
        con.execute(
            """
            INSERT INTO quests (
                quest_id, name, expansion, source, level, req_level, xp,
                category, area, quest_type, side, time_est_min, raw_json, fetched_at
            )
            VALUES (
                :quest_id, :name, :expansion, :source, :level, :req_level, :xp,
                :category, :area, :quest_type, :side, :time_est_min, :raw_json, :fetched_at
            )
            ON CONFLICT(quest_id) DO UPDATE SET
                name = COALESCE(excluded.name, quests.name),
                expansion = COALESCE(excluded.expansion, quests.expansion),
                source = excluded.source,
                level = COALESCE(excluded.level, quests.level),
                req_level = COALESCE(excluded.req_level, quests.req_level),
                xp = COALESCE(excluded.xp, quests.xp),
                category = COALESCE(excluded.category, quests.category),
                area = COALESCE(excluded.area, quests.area),
                quest_type = COALESCE(excluded.quest_type, quests.quest_type),
                side = COALESCE(excluded.side, quests.side),
                raw_json = excluded.raw_json,
                fetched_at = excluded.fetched_at
            """,
            quest,
        )


def request_text(url: str, sleep_sec: float = 1.0) -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 compatible; OptimizationCourseProject/0.1; "
            "educational one-time data collection"
        )
    }
    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()

    if sleep_sec > 0:
        time.sleep(sleep_sec)

    return response.text


def extract_balanced_js_array(text: str, start_pos: int) -> str:
    """
    Находит JS-массив, начиная с позиции около 'data:'.
    Возвращает строку вида [{...}, {...}].
    """
    array_start = text.find("[", start_pos)
    if array_start == -1:
        raise ValueError("Не найдено начало массива '[' после data:")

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

    raise ValueError("Не удалось найти конец JS-массива")


def extract_wowhead_listview_rows(html: str) -> List[Dict[str, Any]]:
    """
    Ищем в HTML блок new Listview({template: 'quest', ..., data: [...]})
    и парсим JS-массив через chompjs.
    """
    match = re.search(r"new\s+Listview\s*\(\s*\{[^}]*template\s*:\s*['\"]quest['\"]", html)
    if not match:
        # Более мягкий поиск, если объект большой и regex выше не сработал
        pos = html.find("template: 'quest'")
        if pos == -1:
            pos = html.find('template: "quest"')
        if pos == -1:
            raise ValueError("Не найден Wowhead Listview с template: 'quest'")
    else:
        pos = match.start()

    data_pos = html.find("data:", pos)
    if data_pos == -1:
        raise ValueError("Не найдено поле data: внутри Wowhead Listview")

    js_array = extract_balanced_js_array(html, data_pos)

    rows = chompjs.parse_js_object(js_array)
    if not isinstance(rows, list):
        raise ValueError("Wowhead data не распарсился как список")

    return rows


def normalize_wowhead_row(row: Dict[str, Any], expansion: str) -> Optional[Dict[str, Any]]:
    quest_id = row.get("id")
    if quest_id is None:
        return None

    # В Wowhead названия полей могут меняться, поэтому берём несколько вариантов.
    name = row.get("name") or row.get("title")
    level = row.get("level")
    req_level = row.get("reqlevel") or row.get("req_level") or row.get("requiredlevel")
    xp = row.get("xp") or row.get("experience") or row.get("rewardxp")

    category = row.get("category") or row.get("cat")
    area = row.get("zone") or row.get("area")
    quest_type = row.get("type")
    side = row.get("side")

    return {
        "quest_id": int(quest_id),
        "name": name,
        "expansion": expansion,
        "source": "wowhead",
        "level": try_int(level),
        "req_level": try_int(req_level),
        "xp": try_int(xp),
        "category": safe_str(category),
        "area": safe_str(area),
        "quest_type": safe_str(quest_type),
        "side": safe_str(side),
        "time_est_min": None,
        "raw_json": json.dumps(row, ensure_ascii=False),
        "fetched_at": now_utc(),
    }


def try_int(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def safe_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


class BlizzardAPI:
    def __init__(self, client_id: str, client_secret: str, region: str = "us", locale: str = "en_US"):
        self.client_id = client_id
        self.client_secret = client_secret
        self.region = region
        self.locale = locale
        self.access_token: Optional[str] = None

        # Для US обычно работает oauth.battle.net.
        # Для EU/KR/TW при необходимости можно переопределить через переменную BLIZZARD_OAUTH_URL.
        self.oauth_url = os.getenv("BLIZZARD_OAUTH_URL", "https://oauth.battle.net/token")
        self.api_base = f"https://{region}.api.blizzard.com"
        self.namespace = f"static-{region}"

    def get_token(self) -> str:
        if self.access_token:
            return self.access_token

        response = requests.post(
            self.oauth_url,
            data={"grant_type": "client_credentials"},
            auth=(self.client_id, self.client_secret),
            timeout=30,
        )
        response.raise_for_status()

        data = response.json()
        self.access_token = data["access_token"]
        return self.access_token

    def get(self, path: str) -> Dict[str, Any]:
        token = self.get_token()

        response = requests.get(
            f"{self.api_base}{path}",
            params={
                "namespace": self.namespace,
                "locale": self.locale,
                "access_token": token,
            },
            timeout=30,
        )
        response.raise_for_status()
        time.sleep(0.2)
        return response.json()

    def get_quest(self, quest_id: int) -> Dict[str, Any]:
        return self.get(f"/data/wow/quest/{quest_id}")


def normalize_blizzard_quest(data: Dict[str, Any], expansion: str) -> Dict[str, Any]:
    requirements = data.get("requirements") or {}
    rewards = data.get("rewards") or {}

    category = data.get("category") or {}
    area = data.get("area") or {}
    qtype = data.get("type") or {}

    faction = requirements.get("faction") or {}

    return {
        "quest_id": int(data["id"]),
        "name": data.get("title") or data.get("name"),
        "expansion": expansion,
        "source": "blizzard_api",
        "level": try_int(data.get("level")),
        "req_level": (
            try_int(requirements.get("min_character_level"))
            or try_int(requirements.get("minimum_character_level"))
        ),
        "xp": try_int(rewards.get("experience") or rewards.get("xp")),
        "category": category.get("name") if isinstance(category, dict) else safe_str(category),
        "area": area.get("name") if isinstance(area, dict) else safe_str(area),
        "quest_type": qtype.get("name") if isinstance(qtype, dict) else safe_str(qtype),
        "side": faction.get("name") if isinstance(faction, dict) else safe_str(faction),
        "time_est_min": None,
        "raw_json": json.dumps(data, ensure_ascii=False),
        "fetched_at": now_utc(),
    }


def load_quest_ids_from_db(db_path: str) -> List[int]:
    with sqlite3.connect(db_path) as con:
        df = pd.read_sql_query("SELECT quest_id FROM quests ORDER BY quest_id", con)
    return df["quest_id"].astype(int).tolist()


def export_csv(db_path: str, csv_path: str) -> None:
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)

    with sqlite3.connect(db_path) as con:
        df = pd.read_sql_query(
            """
            SELECT
                quest_id, name, expansion, source, level, req_level, xp,
                category, area, quest_type, side, time_est_min, fetched_at
            FROM quests
            ORDER BY quest_id
            """,
            con,
        )

    df.to_csv(csv_path, index=False)
    print(f"CSV saved to: {csv_path}")
    print(df.head(10))


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="data/wow_quests.sqlite")
    parser.add_argument("--csv", default="data/quests_export.csv")
    parser.add_argument("--wowhead-url", default=DEFAULT_WOWHEAD_URL)
    parser.add_argument("--expansion", default="Midnight")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--skip-wowhead", action="store_true")
    parser.add_argument("--enrich-blizzard", action="store_true")
    args = parser.parse_args()

    init_db(args.db)

    if not args.skip_wowhead:
        print(f"Fetching Wowhead page: {args.wowhead_url}")
        html = request_text(args.wowhead_url)
        save_snapshot(args.db, "wowhead", args.wowhead_url, html)

        rows = extract_wowhead_listview_rows(html)

        if args.limit:
            rows = rows[: args.limit]

        print(f"Wowhead rows found: {len(rows)}")

        saved = 0
        for row in rows:
            quest = normalize_wowhead_row(row, expansion=args.expansion)
            if quest:
                upsert_quest(args.db, quest)
                saved += 1

        print(f"Wowhead quests saved: {saved}")

    if args.enrich_blizzard:
        client_id = os.getenv("BLIZZARD_CLIENT_ID")
        client_secret = os.getenv("BLIZZARD_CLIENT_SECRET")
        region = os.getenv("BLIZZARD_REGION", "us")
        locale = os.getenv("BLIZZARD_LOCALE", "en_US")

        if not client_id or not client_secret:
            raise RuntimeError(
                "Для Blizzard API нужны BLIZZARD_CLIENT_ID и BLIZZARD_CLIENT_SECRET в .env"
            )

        api = BlizzardAPI(
            client_id=client_id,
            client_secret=client_secret,
            region=region,
            locale=locale,
        )

        quest_ids = load_quest_ids_from_db(args.db)
        if args.limit:
            quest_ids = quest_ids[: args.limit]

        print(f"Enriching via Blizzard API: {len(quest_ids)} quests")

        for quest_id in tqdm(quest_ids):
            try:
                data = api.get_quest(quest_id)
                quest = normalize_blizzard_quest(data, expansion=args.expansion)
                upsert_quest(args.db, quest)
            except requests.HTTPError as e:
                print(f"Blizzard API error for quest_id={quest_id}: {e}")
            except Exception as e:
                print(f"Unexpected error for quest_id={quest_id}: {e}")

    export_csv(args.db, args.csv)


if __name__ == "__main__":
    main()