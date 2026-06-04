#!/usr/bin/env bash
set -e

# run_model_fixes_v4.sh
#
# Что это:
#   1) Пересобирает scenario datasets корректнее.
#   2) Запускает оптимизацию через исправленный optimization_baseline_v4.py.
#
# Как запускать:
#   bash run_model_fixes_v4.sh

python build_scenario_datasets_v2.py \
  --expanded-quests data/quests_for_optimization_expanded.csv \
  --items-with-repeatables data/items_with_repeatables.csv \
  --output-dir data/scenario_datasets_v2

python run_scenarios_for_datasets_v2.py \
  --optimizer optimization_baseline_v4.py \
  --scenario-config data/scenario_config_v2.json \
  --datasets-dir data/scenario_datasets_v2 \
  --output-dir data/scenario_dataset_results_v2
