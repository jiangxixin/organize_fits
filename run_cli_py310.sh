#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
exec /opt/anaconda3/envs/py310/bin/python organize_fits_by_target.py "$@"
