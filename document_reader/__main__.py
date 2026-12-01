"""Tek komutla çalıştırma: python -m document_reader [--spec ...] [--form ...] [--out ...]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .extract import build_expected

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="document_reader",
        description="PDF ve CSV belgelerinden alanları kaynağıyla birlikte çıkarır.",
    )
    p.add_argument("--spec", type=Path, default=ROOT / "data" / "spec.pdf")
    p.add_argument("--form", type=Path, default=ROOT / "data" / "control_form.csv")
    p.add_argument("--out", type=Path, default=ROOT / "output" / "expected.json")
    args = p.parse_args(argv)

    for path in (args.spec, args.form):
        if not path.exists():
            print(f"Hata: dosya bulunamadı: {path}", file=sys.stderr)
            return 1

    result = build_expected(args.spec, args.form)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    args.out.write_text(text + "\n", encoding="utf-8")

    print(text)
    missing = [k for k in ("product_code", "revision", "screw_count", "label", "form_decision")
               if result[k] is None]
    try:
        shown = args.out.resolve().relative_to(Path.cwd().resolve())
    except ValueError:
        shown = args.out
    print(f"\nYazıldı: {shown}", file=sys.stderr)
    if missing:
        print(f"Uyarı: okunamayan alanlar null bırakıldı: {', '.join(missing)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
