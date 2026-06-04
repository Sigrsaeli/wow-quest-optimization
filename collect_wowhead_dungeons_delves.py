"""
collect_wowhead_dungeons_delves.py

Что это:
    Собирает quest_id и ссылки из Wowhead-гайдов по подземельям/делвам/рейдам Midnight.

Зачем нужно:
    У Wowhead guide-страницы часто содержат ссылки на:
        - quests
        - zones
        - achievements
        - NPCs
    Для оптимизации нам в первую очередь нужны quest_id и источники,
    чтобы затем связать их с quests_for_optimization_expanded.csv.

Важно:
    Рейды обычно не являются нормальным способом прокачки 80-90,
    поэтому этот скрипт собирает их как source links, но в модель лучше добавлять осторожно.

Как запускать:
    python collect_wowhead_dungeons_delves.py \
      --output data/wowhead_midnight_activity_links.csv \
      --sleep-sec 1.0

Можно добавить свои URL:
    python collect_wowhead_dungeons_delves.py \
      --extra-url "https://www.wowhead.com/ru/guide/midnight/dungeons-overview-locations-details" \
      --output data/wowhead_midnight_activity_links.csv
"""

from __future__ import annotations

import argparse
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests


DEFAULT_URLS = [
    "https://www.wowhead.com/guide/midnight/dungeons-overview-locations-details",
    "https://www.wowhead.com/ru/guide/midnight/dungeons-overview-locations-details",
    "https://www.wowhead.com/guide/midnight/delves-season-companion-nemesis-rewards-locations",
    "https://www.wowhead.com/guide/midnight/delves-season-journey-best-builds-nemesis-rewards",
    "https://www.wowhead.com/news/best-way-to-level-alts-fast-in-midnight-380598",
    "https://www.wowhead.com/news/the-fastest-ways-to-reach-level-90-in-midnight-381556",
]

LINK_RE = re.compile(
    r"""href=["'](?P<href>[^"']*(?P<kind>/quest=|/quest/|/zone=|/zone/|/achievement=|/achievement/|/npc=|/npc/|/object=|/object/)(?P<id>\d{3,8})[^"']*)["']""",
    re.IGNORECASE,
)


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def request_text(url: str, sleep_sec: float) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; OptimizationCourseProject/0.3)",
        "Accept-Language": "en-US,en;q=0.9,ru;q=0.8",
    }
    r = requests.get(url, headers=headers, timeout=45)
    r.raise_for_status()
    if sleep_sec > 0:
        time.sleep(sleep_sec)
    return r.text


def classify_href(href: str) -> str:
    href_l = href.lower()
    if "/quest" in href_l:
        return "quest"
    if "/zone" in href_l:
        return "zone"
    if "/achievement" in href_l:
        return "achievement"
    if "/npc" in href_l:
        return "npc"
    if "/object" in href_l:
        return "object"
    return "unknown"


def extract_links(url: str, html: str) -> list[dict]:
    rows = []
    for m in LINK_RE.finditer(html):
        href = m.group("href")
        entity_id = int(m.group("id"))
        entity_type = classify_href(href)
        rows.append(
            {
                "entity_type": entity_type,
                "entity_id": entity_id,
                "entity_url": urljoin(url, href),
                "source_url": url,
                "found_at": now_utc(),
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--extra-url", action="append", default=[])
    parser.add_argument("--output", default="data/wowhead_midnight_activity_links.csv")
    parser.add_argument("--sleep-sec", type=float, default=1.0)
    args = parser.parse_args()

    urls = list(dict.fromkeys(DEFAULT_URLS + args.extra_url))

    rows = []
    errors = []
    for url in urls:
        print(f"Fetching {url}")
        try:
            html = request_text(url, args.sleep_sec)
            found = extract_links(url, html)
            rows.extend(found)
            print(f"  found links: {len(found)}")
        except Exception as e:
            errors.append({"source_url": url, "error": str(e)})
            print(f"  FAILED: {e}")

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.drop_duplicates(["entity_type", "entity_id", "source_url"]).sort_values(["entity_type", "entity_id"])

    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.output, index=False)

    errors_path = str(Path(args.output).with_suffix(".errors.csv"))
    pd.DataFrame(errors).to_csv(errors_path, index=False)

    print(f"Saved: {args.output} rows={len(df)}")
    print(f"Saved: {errors_path} rows={len(errors)}")


if __name__ == "__main__":
    main()
