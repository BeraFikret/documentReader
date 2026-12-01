#!/usr/bin/env bash
# Tek komutla: sanal ortam kur, bağımlılıkları yükle, çıkarımı çalıştır.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
. .venv/bin/activate
pip install -q -r requirements.txt
python -m document_reader "$@"
