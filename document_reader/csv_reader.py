"""Kontrol formundan (CSV) ürüne ait kararı çıkarır.

Satır numarası dosyadaki fiziksel satırdır: başlık 1. satır, ilk kayıt 2. satır.
Alıntı, o satırın dosyadaki ham metnidir.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

PRODUCT_COLUMNS = ("urun_kodu", "ürün_kodu", "product_code")
DECISION_COLUMNS = ("karar", "decision")


@dataclass
class FormRecord:
    product_code: str | None
    decision: str | None
    row: int
    quote: str


def _pick(header: list[str], candidates: tuple[str, ...]) -> int | None:
    lowered = [h.strip().lower() for h in header]
    for name in candidates:
        if name in lowered:
            return lowered.index(name)
    return None


def find_record(csv_path: Path, product_code: str | None) -> FormRecord | None:
    """Ürün koduna ait ilk kaydı döndürür.

    product_code None ise (PDF'ten okunamadıysa) formdaki tek kayıt kullanılır;
    birden fazla kayıt varsa hangisi olduğu bilinemeyeceği için None döner.
    """
    raw_lines = csv_path.read_text(encoding="utf-8-sig").splitlines()
    if not raw_lines:
        return None

    header = next(csv.reader([raw_lines[0]]))
    p_idx = _pick(header, PRODUCT_COLUMNS)
    d_idx = _pick(header, DECISION_COLUMNS)

    records: list[FormRecord] = []
    for row_no, line in enumerate(raw_lines[1:], start=2):
        if not line.strip():
            continue
        cells = next(csv.reader([line]))

        def cell(i: int | None) -> str | None:
            if i is None or i >= len(cells):
                return None
            v = cells[i].strip()
            return v or None

        records.append(FormRecord(cell(p_idx), cell(d_idx), row_no, line))

    if product_code is None:
        return records[0] if len(records) == 1 else None
    for rec in records:
        if rec.product_code and rec.product_code.upper() == product_code.upper():
            return rec
    return None
