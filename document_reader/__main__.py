"""Komut satırı: python -m document_reader [--config ...] [--source ad=yol ...] [--out ...]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import ConfigError
from .engine import read_documents

ROOT = Path(__file__).resolve().parent.parent


def _parse_override(text: str) -> tuple[str, str]:
    if "=" not in text:
        raise argparse.ArgumentTypeError("--source biçimi: ad=dosya/yolu")
    name, path = text.split("=", 1)
    return name.strip(), path.strip()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="document_reader",
        description="Ayar dosyasında tanımlanan alanları PDF/TXT/CSV belgelerinden "
                    "kaynağıyla birlikte çıkarır.",
    )
    p.add_argument("--config", type=Path, default=ROOT / "config.yaml",
                   help="Ayar dosyası (YAML ya da JSON). Varsayılan: config.yaml")
    p.add_argument("--source", type=_parse_override, action="append", default=[],
                   metavar="AD=YOL", help="Bir kaynağın dosyasını değiştir (tekrarlanabilir)")
    p.add_argument("--out", type=Path, default=ROOT / "output" / "result.json")
    args = p.parse_args(argv)

    try:
        result = read_documents(args.config, overrides=dict(args.source))
    except (ConfigError, KeyError) as e:
        print(f"Ayar hatası: {e}", file=sys.stderr)
        return 2

    args.out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    args.out.write_text(text + "\n", encoding="utf-8")
    print(text)

    try:
        shown = args.out.resolve().relative_to(Path.cwd().resolve())
    except ValueError:
        shown = args.out
    print(f"\nYazıldı: {shown}", file=sys.stderr)
    for w in result["warnings"]:
        print(f"Uyarı: {w}", file=sys.stderr)
    if result["missing"]:
        print(f"Uyarı: bulunamayan alanlar null bırakıldı: {', '.join(result['missing'])}",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
