import argparse
import io
import os
import re
import zipfile
from pathlib import Path
from typing import Iterable

import pandas as pd
import requests


APR_ZIP_URL = "https://github.com/Azeroth-Pilot-Reloaded/azeroth-pilot-reloaded/archive/refs/heads/main.zip"


QUEST_ID_PATTERNS = [
    # questId = 12345, questID = 12345, QID = 12345
    re.compile(r"\b(?:questId|questID|QuestID|QID|qid)\b\s*=\s*(\d{3,7})"),

    # ["questId"] = 12345
    re.compile(r"\[\s*['\"](?:questId|questID|QuestID|QID|qid)['\"]\s*\]\s*=\s*(\d{3,7})"),

    # WoW-Pro style: |QID|12345|
    re.compile(r"\|QID\|(\d{3,7})\|"),

    # possible APR style: { 12345, ... } or Quest = 12345
    re.compile(r"\bQuest\b\s*=\s*(\d{3,7})"),

    # fallback: quest=12345
    re.compile(r"\bquest\s*=\s*(\d{3,7})"),
]


ACTION_PATTERNS = {
    "accept": re.compile(r"\b(?:Accept|PickUp|QuestAccept|^A\b| A )", re.IGNORECASE),
    "complete": re.compile(r"\b(?:Complete|DoQuest|Objective|^C\b| C )", re.IGNORECASE),
    "turnin": re.compile(r"\b(?:TurnIn|Turn-in|HandIn|^T\b| T )", re.IGNORECASE),
    "travel": re.compile(r"\b(?:Waypoint|Travel|MoveTo|UseFlightPath|FlyTo|GoTo)", re.IGNORECASE),
}


def download_repo_zip(url: str) -> bytes:
    headers = {
        "User-Agent": "OptimizationCourseProject/0.1 educational data collection"
    }
    response = requests.get(url, headers=headers, timeout=60)
    response.raise_for_status()
    return response.content


def iter_lua_files_from_zip(zip_bytes: bytes) -> Iterable[tuple[str, str]]:
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for name in zf.namelist():
            if not name.endswith(".lua"):
                continue

            # Нас в первую очередь интересует папка Routes
            if "/Routes/" not in name:
                continue

            raw = zf.read(name)
            text = raw.decode("utf-8", errors="ignore")
            yield name, text


def detect_action(line: str) -> str:
    import re

    match = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
    if match:
        return match.group(1)

    return "unknown"


def extract_quest_ids_from_line(line: str) -> list[int]:
    ids = []
    for pattern in QUEST_ID_PATTERNS:
        ids.extend(int(x) for x in pattern.findall(line))
    return sorted(set(ids))


def parse_lua_route_file(path: str, text: str) -> list[dict]:
    rows = []
    step_idx = 0

    route_name = Path(path).stem

    for line_no, line in enumerate(text.splitlines(), start=1):
        quest_ids = extract_quest_ids_from_line(line)
        if not quest_ids:
            continue

        action = detect_action(line)

        for quest_id in quest_ids:
            rows.append(
                {
                    "route_file": path,
                    "route_name": route_name,
                    "step_idx": step_idx,
                    "line_no": line_no,
                    "quest_id": quest_id,
                    "action": action,
                    "raw_line": line.strip()[:500],
                }
            )
            step_idx += 1

    return rows


def build_precedence_edges(route_steps: pd.DataFrame) -> pd.DataFrame:
    """
    Строим observed route precedence:
    если в одном маршруте квесты идут как q_i, q_j, то добавляем ребро q_i -> q_j.

    Это НЕ обязательно hard prerequisite.
    Это порядок, наблюдаемый в маршруте аддона.
    """
    edges = []

    for route_file, group in route_steps.groupby("route_file"):
        group = group.sort_values("step_idx")

        # Убираем подряд повторяющиеся quest_id.
        quest_sequence = []
        for quest_id in group["quest_id"].tolist():
            if not quest_sequence or quest_sequence[-1] != quest_id:
                quest_sequence.append(quest_id)

        for prev_q, next_q in zip(quest_sequence, quest_sequence[1:]):
            if prev_q == next_q:
                continue

            edges.append(
                {
                    "route_file": route_file,
                    "prev_quest_id": prev_q,
                    "next_quest_id": next_q,
                    "edge_type": "route_precedence",
                }
            )

    return pd.DataFrame(edges).drop_duplicates()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-steps", default="data/apr_route_steps.csv")
    parser.add_argument("--output-edges", default="data/apr_route_edges.csv")
    parser.add_argument("--url", default=APR_ZIP_URL)
    args = parser.parse_args()

    os.makedirs("data", exist_ok=True)

    print("Downloading APR repository...")
    zip_bytes = download_repo_zip(args.url)

    all_rows = []

    for path, text in iter_lua_files_from_zip(zip_bytes):
        rows = parse_lua_route_file(path, text)
        all_rows.extend(rows)

    route_steps = pd.DataFrame(all_rows)

    if route_steps.empty:
        print("No route steps found. Нужно расширить regex под формат Lua-файлов.")
        return

    route_steps.to_csv(args.output_steps, index=False)

    edges = build_precedence_edges(route_steps)
    edges.to_csv(args.output_edges, index=False)

    print(f"Route steps saved to: {args.output_steps}")
    print(f"Route edges saved to: {args.output_edges}")
    print(f"Route steps: {len(route_steps)}")
    print(f"Route edges: {len(edges)}")

    print("\nTop route files:")
    print(route_steps["route_file"].value_counts().head(20).to_string())

    print("\nSample:")
    print(route_steps.head(20).to_string(index=False))


if __name__ == "__main__":
    main()