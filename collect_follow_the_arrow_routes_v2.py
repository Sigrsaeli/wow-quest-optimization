"""
collect_follow_the_arrow_routes_v2.py

Что это:
    Более устойчивый парсер Follow The Arrow.
    Умеет читать:
      1) ZIP-архив addon;
      2) уже распакованную папку FollowTheArrow;
      3) конкретную папку Data/Modules.

Почему нужен:
    Первая версия искала только явные шаблоны questID=..., но в addon данные могут лежать
    в другом Lua-формате. Эта версия:
      - сканирует все .lua/.toc/.json/.txt файлы;
      - сначала ищет строки с quest/qid;
      - если в файле есть route/zone hints, извлекает 5-6 значные ID из строк с маркерами;
      - сохраняет diagnostics по файлам.

Как запускать с распакованной папкой:
    python collect_follow_the_arrow_routes_v2.py \
      --addon-dir FollowTheArrow \
      --output data/follow_the_arrow_route_steps.csv \
      --diagnostics-output data/follow_the_arrow_parse_diagnostics.csv

Можно указать сразу Data/Modules:
    python collect_follow_the_arrow_routes_v2.py \
      --addon-dir FollowTheArrow/Data/Modules \
      --output data/follow_the_arrow_route_steps.csv

Если хочешь читать ZIP:
    python collect_follow_the_arrow_routes_v2.py \
      --addon-zip FollowTheArrow.zip \
      --output data/follow_the_arrow_route_steps.csv
"""

from __future__ import annotations

import argparse
import os
import re
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests


DEFAULT_FILE_PAGES = [
    "https://www.curseforge.com/wow/addons/follow-the-arrow/files/7766329",
    "https://www.curseforge.com/wow/addons/follow-the-arrow/files/7765583",
    "https://www.curseforge.com/wow/addons/follow-the-arrow/files",
]

EXPLICIT_QUEST_PATTERNS = [
    re.compile(r"\bquestID\b\s*[:=]\s*(\d{3,8})", re.I),
    re.compile(r"\bquestId\b\s*[:=]\s*(\d{3,8})", re.I),
    re.compile(r"\bQuestID\b\s*[:=]\s*(\d{3,8})", re.I),
    re.compile(r"\bquest_id\b\s*[:=]\s*(\d{3,8})", re.I),
    re.compile(r"\bqid\b\s*[:=]\s*(\d{3,8})", re.I),
    re.compile(r"\bQID\b\s*[:=]\s*(\d{3,8})", re.I),
    re.compile(r"\|QID\|(\d{3,8})\|", re.I),
    re.compile(r"\bquest\s*[:=]\s*(\d{3,8})", re.I),
    re.compile(r"\bQuest\s*[:=]\s*(\d{3,8})", re.I),
    re.compile(r"""["']quest["']\s*\]?\s*=\s*(\d{3,8})""", re.I),
    re.compile(r"""["']qid["']\s*\]?\s*=\s*(\d{3,8})""", re.I),
]

# Более мягкий fallback: ищем числа в строках, где явно говорится о quest/qid/objective.
ANY_ID_RE = re.compile(r"\b(\d{5,8})\b")

QUEST_CONTEXT_RE = re.compile(
    r"quest|qid|objective|accept|turnin|turn.?in|complete|campaign|chapter",
    re.I,
)

ZONE_HINT_RE = re.compile(
    r"eversong|zul.?aman|zulaman|silvermoon|voidstorm|harandar|midnight|quel.?thalas|sunstrider|blood.?elf",
    re.I,
)


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def headers() -> dict:
    return {
        "User-Agent": "Mozilla/5.0 (compatible; OptimizationCourseProject/0.5)",
        "Accept-Language": "en-US,en;q=0.9",
    }


def request_bytes(url: str, sleep_sec: float = 1.0) -> bytes:
    r = requests.get(url, headers=headers(), timeout=60, allow_redirects=True)
    r.raise_for_status()
    if sleep_sec > 0:
        time.sleep(sleep_sec)
    return r.content


def find_download_links(page_url: str, html: str) -> list[str]:
    links = []
    for m in re.finditer(r'href=["\']([^"\']*(?:/download|download-client)[^"\']*)["\']', html, flags=re.I):
        links.append(urljoin(page_url, m.group(1)))
    for m in re.finditer(r'https?://[^"\']*\.zip[^"\']*', html, flags=re.I):
        links.append(m.group(0))
    return list(dict.fromkeys(links))


def download_curseforge_zip(file_page_url: str, workdir: str) -> Path | None:
    Path(workdir).mkdir(parents=True, exist_ok=True)
    try:
        html = request_bytes(file_page_url).decode("utf-8", errors="ignore")
    except Exception as e:
        print(f"Failed page {file_page_url}: {e}")
        return None

    candidates = find_download_links(file_page_url, html)
    print(f"{file_page_url}: download candidates={len(candidates)}")

    for i, url in enumerate(candidates):
        try:
            content = request_bytes(url)
            if content[:2] == b"PK":
                path = Path(workdir) / f"follow_the_arrow_{i}.zip"
                path.write_bytes(content)
                print(f"Downloaded ZIP: {path}")
                return path
        except Exception as e:
            print(f"Failed candidate {url}: {e}")
    return None


def iter_text_files_from_zip(zip_path: str):
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            if not name.lower().endswith((".lua", ".toc", ".txt", ".json")):
                continue
            try:
                text = zf.read(name).decode("utf-8", errors="ignore")
            except Exception:
                continue
            yield name, text


def iter_text_files_from_dir(addon_dir: str):
    root = Path(addon_dir)
    if not root.exists():
        raise FileNotFoundError(f"Directory not found: {addon_dir}")

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in {".lua", ".toc", ".txt", ".json"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        yield str(path), text


def extract_ids_from_line(line: str, allow_fallback: bool) -> tuple[list[int], str]:
    ids = []
    for p in EXPLICIT_QUEST_PATTERNS:
        ids.extend(int(x) for x in p.findall(line))

    if ids:
        return sorted(set(ids)), "explicit"

    if allow_fallback and QUEST_CONTEXT_RE.search(line):
        # Ограничиваем fallback: quest IDs WoW сейчас часто 5-6 знаков.
        # Не берём слишком маленькие числа, координаты и проценты.
        nums = [int(x) for x in ANY_ID_RE.findall(line)]
        nums = [x for x in nums if 10000 <= x <= 999999]
        if nums:
            return sorted(set(nums)), "context_fallback"

    return [], ""


def detect_action(line: str) -> str:
    m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*[=:]", line)
    if m:
        return m.group(1)
    if "|QID|" in line:
        return "WoWProStep"
    if QUEST_CONTEXT_RE.search(line):
        return "quest_context"
    return "unknown"


def parse_files(file_iter, output: str, diagnostics_output: str | None) -> pd.DataFrame:
    rows = []
    diagnostics = []

    for file_path, text in file_iter:
        route_name = Path(file_path).stem.replace("_", " ").replace("-", " ")
        file_has_zone_hint = bool(ZONE_HINT_RE.search(file_path) or ZONE_HINT_RE.search(text[:8000]))
        file_rows = 0
        explicit_count = 0
        fallback_count = 0

        step_idx = 0
        for line_no, line in enumerate(text.splitlines(), start=1):
            ids, match_type = extract_ids_from_line(line, allow_fallback=file_has_zone_hint)
            if not ids:
                continue

            if match_type == "explicit":
                explicit_count += len(ids)
            elif match_type == "context_fallback":
                fallback_count += len(ids)

            for qid in ids:
                rows.append(
                    {
                        "source": "follow_the_arrow",
                        "route_file": file_path,
                        "route_name": route_name,
                        "step_idx": step_idx,
                        "line_no": line_no,
                        "quest_id": qid,
                        "action": detect_action(line),
                        "match_type": match_type,
                        "zone_hint_match": bool(file_has_zone_hint or ZONE_HINT_RE.search(line)),
                        "raw_line": line.strip()[:700],
                        "fetched_at": now_utc(),
                    }
                )
                step_idx += 1
                file_rows += 1

        diagnostics.append(
            {
                "route_file": file_path,
                "file_has_zone_hint": file_has_zone_hint,
                "rows_extracted": file_rows,
                "explicit_ids": explicit_count,
                "fallback_ids": fallback_count,
                "file_size_chars": len(text),
            }
        )

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.drop_duplicates(["route_file", "step_idx", "quest_id", "raw_line"])

    Path(output).parent.mkdir(parents=True, exist_ok=True)
    # Даже если пусто, сохраняем CSV с колонками, чтобы следующий скрипт не падал.
    columns = [
        "source", "route_file", "route_name", "step_idx", "line_no", "quest_id",
        "action", "match_type", "zone_hint_match", "raw_line", "fetched_at"
    ]
    if df.empty:
        df = pd.DataFrame(columns=columns)
    df.to_csv(output, index=False)

    if diagnostics_output:
        diag = pd.DataFrame(diagnostics)
        Path(diagnostics_output).parent.mkdir(parents=True, exist_ok=True)
        diag.to_csv(diagnostics_output, index=False)
        print(f"Saved diagnostics: {diagnostics_output} rows={len(diag)}")

    print(f"Saved: {output} rows={len(df)} unique_quests={df['quest_id'].nunique() if not df.empty else 0}")
    if not df.empty:
        print(df["route_file"].value_counts().head(30).to_string())
        print("\nMatch types:")
        print(df["match_type"].value_counts().to_string())

    return df


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--addon-zip", default=None)
    parser.add_argument("--addon-dir", default=None)
    parser.add_argument("--curseforge-file-url", action="append", default=[])
    parser.add_argument("--output", default="data/follow_the_arrow_route_steps.csv")
    parser.add_argument("--diagnostics-output", default="data/follow_the_arrow_parse_diagnostics.csv")
    parser.add_argument("--workdir", default="data/follow_the_arrow_downloads")
    args = parser.parse_args()

    if args.addon_dir:
        parse_files(iter_text_files_from_dir(args.addon_dir), args.output, args.diagnostics_output)
        return

    zip_path = args.addon_zip
    if zip_path is None:
        for page in (args.curseforge_file_url or DEFAULT_FILE_PAGES):
            z = download_curseforge_zip(page, args.workdir)
            if z is not None:
                zip_path = str(z)
                break

    if zip_path is None:
        raise RuntimeError(
            "Could not download ZIP automatically. Use --addon-dir with unpacked folder "
            "or --addon-zip with manually downloaded ZIP."
        )

    parse_files(iter_text_files_from_zip(zip_path), args.output, args.diagnostics_output)


if __name__ == "__main__":
    main()
