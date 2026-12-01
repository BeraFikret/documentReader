"""Belge türlerine göre ham içerik okuyucular.

Her okuyucu, içeriği kaynak göstermeye uygun biçimde döndürür:
- PDF / TXT: (sayfa numarası, satır) listesi
- CSV:       başlık + (fiziksel satır numarası, hücreler, ham satır) listesi
"""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


def normalize(text: str) -> str:
    # PDF metin katmanında ayrışık saklanan Türkçe karakterleri (ör. "U" + birleşik
    # iki nokta) tek karaktere indirger, satır içi fazla boşlukları sadeleştirir.
    text = unicodedata.normalize("NFC", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def read_pdf_lines(path: Path) -> list[tuple[int, str]]:
    import pdfplumber

    out: list[tuple[int, str]] = []
    with pdfplumber.open(str(path)) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            for line in (page.extract_text() or "").splitlines():
                line = normalize(line)
                if line:
                    out.append((page_no, line))
    return out


def read_txt_lines(path: Path, encoding: str = "utf-8-sig") -> list[tuple[int, str]]:
    # Düz metinde sayfa kavramı yok; form feed (\f) karakteri varsa sayfa ayracı sayılır.
    out: list[tuple[int, str]] = []
    for page_no, page in enumerate(path.read_text(encoding=encoding).split("\f"), start=1):
        for line in page.splitlines():
            line = normalize(line)
            if line:
                out.append((page_no, line))
    return out


@dataclass
class CsvRow:
    row: int          # dosyadaki fiziksel satır (başlık = 1)
    cells: dict[str, str]
    raw: str


@dataclass
class CsvTable:
    header: list[str]
    rows: list[CsvRow]


def read_csv(path: Path, delimiter: str = ",", encoding: str = "utf-8-sig") -> CsvTable:
    raw_lines = path.read_text(encoding=encoding).splitlines()
    if not raw_lines:
        return CsvTable([], [])
    header = [h.strip() for h in next(csv.reader([raw_lines[0]], delimiter=delimiter))]
    rows: list[CsvRow] = []
    for row_no, line in enumerate(raw_lines[1:], start=2):
        if not line.strip():
            continue
        values = next(csv.reader([line], delimiter=delimiter))
        cells = {h: (values[i].strip() if i < len(values) else "") for i, h in enumerate(header)}
        rows.append(CsvRow(row_no, cells, line))
    return CsvTable(header, rows)
