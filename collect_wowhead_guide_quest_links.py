"""
collect_wowhead_guide_quest_links.py

Что это:
    Краулер Wowhead-страниц гайдов/поиска/сюжетных линий.
    Он не заменяет парсер таблиц quest list, а дополняет его.

Зачем нужно:
    На страницах глав кампании Dragon Isles часто есть ссылки на конкретные квесты.
    Этот скрипт вытаскивает quest_id из таких ссылок и помечает:
        quest_id -> найден в Dragon Isles campaign/search/guide page

Важно:
    Этот скрипт сам по себе обычно не даёт XP.
    XP потом подтягивается при merge из wowhead_quests_expanded.csv или quests_bulk_export.csv.

Как лучше запускать:
    1) Создай файл data/wowhead_guide_urls.txt и положи туда стартовые ссылки:
        https://www.wowhead.com/ru/search?q=Драконьи+острова

    2) Запусти:
        python collect_wowhead_guide_quest_links.py \
          --urls-file data/wowhead_guide_urls.txt \
          --output data/wowhead_campaign_quest_links.csv \
          --max-depth 2 \
          --sleep-sec 1.0

Можно передать ссылку напрямую:
        python collect_wowhead_guide_quest_links.py \
          --start-url "https://www.wowhead.com/ru/search?q=Драконьи+острова" \
          --output data/wowhead_campaign_quest_links.csv \
          --max-depth 2
"""

from __future__ import annotations

import argparse
import os
import re
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlparse

import pandas as pd
import requests
from tqdm import tqdm


WOWHEAD_BASE = "https://www.wowhead.com"


QUEST_LINK_RE = re.compile(
    r"""href=["'](?P<href>[^"']*(?:/quest=|/ru/quest=|/quest/|/ru/quest/)(?P<id>\d{3,8})[^"']*)["']""",
    re.IGNORECASE,
)

# Ссылки, по которым есть смысл углубляться.
FOLLOW_LINK_RE = re.compile(
    r"""href=["'](?P<href>/(?:ru/)?(?:guide|storyline|questline|search)[^"']*)["']""",
    re.IGNORECASE,
)


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def request_text(url: str, sleep_sec: float = 1.0) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; OptimizationCourseProject/0.3)",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    response = requests.get(url, headers=headers, timeout=45)
    response.raise_for_status()
    if sleep_sec > 0:
        time.sleep(sleep_sec)
    return response.text


def load_start_urls(urls_file: str | None, start_urls: list[str]) -> list[str]:
    urls = list(start_urls or [])
    if urls_file:
        for line in Path(urls_file).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                urls.append(line)
    return urls


def should_follow(url: str, allow_non_ru: bool = True) -> bool:
    parsed = urlparse(url)
    if parsed.netloc and "wowhead.com" not in parsed.netloc:
        return False

    path = parsed.path.lower()
    if any(part in path for part in ["/guide", "/ru/guide", "/storyline", "/ru/storyline", "/search", "/ru/search"]):
        return True

    return False


def extract_links(page_url: str, html: str) -> tuple[list[dict], list[str]]:
    quest_rows = []
    follow_urls = []

    for m in QUEST_LINK_RE.finditer(html):
        href = m.group("href")
        qid = int(m.group("id"))
        abs_url = urljoin(page_url, href)
        quest_rows.append(
            {
                "quest_id": qid,
                "quest_url": abs_url,
                "source_page": page_url,
                "found_at": now_utc(),
            }
        )

    for m in FOLLOW_LINK_RE.finditer(html):
        href = m.group("href")
        abs_url = urljoin(WOWHEAD_BASE, href)
        if should_follow(abs_url):
            follow_urls.append(abs_url)

    return quest_rows, follow_urls


def crawl(start_urls: list[str], output: str, max_depth: int, sleep_sec: float) -> pd.DataFrame:
    queue = deque([(url, 0) for url in start_urls])
    visited = set()
    rows = []
    errors = []

    while queue:
        url, depth = queue.popleft()
        if url in visited or depth > max_depth:
            continue
        visited.add(url)

        print(f"[depth={depth}] {url}")

        try:
            html = request_text(url, sleep_sec=sleep_sec)
            quest_rows, follow_urls = extract_links(url, html)
            rows.extend(quest_rows)

            if depth < max_depth:
                for next_url in follow_urls:
                    if next_url not in visited:
                        queue.append((next_url, depth + 1))

            print(f"  quest links: {len(quest_rows)} | follow links: {len(follow_urls)}")

        except Exception as e:
            errors.append({"url": url, "depth": depth, "error": str(e)})
            print(f"  FAILED: {e}")

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.drop_duplicates(["quest_id", "source_page"]).sort_values(["quest_id", "source_page"])

    Path(output).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output, index=False)

    errors_path = str(Path(output).with_suffix(".errors.csv"))
    pd.DataFrame(errors).to_csv(errors_path, index=False)

    print(f"Saved quest links: {output} rows={len(df)}")
    print(f"Saved errors: {errors_path} rows={len(errors)}")
    return df


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--urls-file", default=None)
    parser.add_argument("--start-url", action="append", default=[])
    parser.add_argument("--output", default="data/wowhead_campaign_quest_links.csv")
    parser.add_argument("--max-depth", type=int, default=2)
    parser.add_argument("--sleep-sec", type=float, default=1.0)
    args = parser.parse_args()

    start_urls = load_start_urls(args.urls_file, args.start_url)
    if not start_urls:
        raise ValueError("Provide --urls-file or --start-url")

    crawl(start_urls, args.output, args.max_depth, args.sleep_sec)


if __name__ == "__main__":
    main()
