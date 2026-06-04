#!/usr/bin/env bash
set -e

# run_wowhead_expansion_collection.sh
#
# Что это:
#   Запускает расширенный сбор данных Wowhead:
#     1) quest-list pages для Dragonflight и Midnight;
#     2) quest_id из guide/search pages;
#     3) merge в quests_for_optimization_expanded.csv.
#
# Перед запуском:
#   Убедись, что есть файл data/wowhead_guide_urls.txt.
#   Минимально туда можно положить:
#     https://www.wowhead.com/ru/search?q=Драконьи+острова
#
# Как запускать:
#   bash run_wowhead_expansion_collection.sh

python collect_wowhead_quests_by_urls.py \
  --preset dragonflight_midnight \
  --output data/wowhead_quests_expanded.csv \
  --snapshots-dir data/wowhead_snapshots_expanded \
  --sleep-sec 1.0

python collect_wowhead_guide_quest_links.py \
  --urls-file data/wowhead_guide_urls.txt \
  --output data/wowhead_campaign_quest_links.csv \
  --max-depth 2 \
  --sleep-sec 1.0

python merge_expanded_quests_for_optimization.py \
  --quest-files data/quests_bulk_export.csv data/wowhead_quests_expanded.csv \
  --campaign-links data/wowhead_campaign_quest_links.csv \
  --output data/quests_for_optimization_expanded.csv
