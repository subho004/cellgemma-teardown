#!/bin/zsh
# Waits for the drug generation to finish, then runs the extra generations (one model at a time).
cd "$(dirname "$0")/.."
while pgrep -f generate_cellgemma_drugs.py >/dev/null; do sleep 60; done
data/envs/mlx/bin/python scripts/generate_cellgemma_drugs.py >> data/logs/drugs.log 2>&1   # no-op if finished
data/envs/mlx/bin/python scripts/generate_cellgemma_extra.py > data/logs/extra.log 2>&1
