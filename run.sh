#!/usr/bin/env bash
# Tek komut: sanal ortamı kur, bağımlılıkları yükle, aracı çalıştır.
#   ./run.sh                         -> örnek taranmış belgeyi tara
#   ./run.sh scan belge.pdf          -> kendi belgeni tara
#   ./run.sh extract --config x.yaml -> ayar dosyalı mod
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
. .venv/bin/activate
pip install -q -r requirements.txt
if [ $# -eq 0 ]; then
  set -- scan data/muhasebe_taranmis.pdf --out output/scan.json
fi
python -m document_reader "$@"
