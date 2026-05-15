#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

export PYINSTALLER_CONFIG_DIR="$PWD/.pyinstaller-cache"

/opt/anaconda3/envs/py310/bin/python -m PyInstaller \
  --noconfirm \
  --clean \
  --windowed \
  --name FITSHeaderOrganizer \
  organize_fits_gui.py
