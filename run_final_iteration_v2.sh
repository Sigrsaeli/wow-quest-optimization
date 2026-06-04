#!/usr/bin/env bash
set -e

# run_final_iteration_v2.sh
#
# Что это:
#   Исправленная версия финальной итерации.
#   Не падает на пустом Follow The Arrow CSV.
#
# Как запускать, если есть распакованная папка FollowTheArrow:
#   python collect_follow_the_arrow_routes_v2.py \
#     --addon-dir FollowTheArrow \
#     --output data/follow_the_arrow_route_steps.csv \
#     --diagnostics-output data/follow_the_arrow_parse_diagnostics.csv
#   bash run_final_iteration_v2.sh
#
# Если FTA не нужен или остался пустой, просто:
#   bash run_final_iteration_v2.sh

python build_final_route_quest_pool_v2.py \
  --quests data/quests_for_optimization_expanded.csv \
  --items-with-repeatables data/items_with_repeatables.csv \
  --apr-steps data/apr_route_steps.csv \
  --fta-steps data/follow_the_arrow_route_steps.csv \
  --activity-links data/wowhead_midnight_activity_links.csv \
  --output-dir data/final_route_pools_v2

python run_final_route_scenarios.py \
  --optimizer optimization_baseline_v4.py \
  --scenario-config data/scenario_config_v2.json \
  --route-pools-dir data/final_route_pools_v2 \
  --output-dir data/final_route_results_v2
