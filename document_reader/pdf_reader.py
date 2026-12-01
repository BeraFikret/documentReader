"""Metni seçilebilir PDF şartnameden beklenen değerleri çıkarır.

Her alan için değerle birlikte kanıt (sayfa numarası + PDF'te geçen gerçek satır)
döndürülür. Bulunamayan alan için değer de kanıt da None olur; tahmin yapılmaz.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import pdfplumber


@dataclass
class Found:
    value: object
    page: int
    quote: str


# Alanlar bağlama bağlı desenlerle aranır. Revizyon da etiket de "B" olabildiği
# için "B" harfini tek başına aramıyoruz; çevresindeki kelimeye bakıyoruz.
PRODUCT_RE = re.compile(r"Ürün\s+kodu\s*:\s*([A-Z0-9][A-Z0-9\-]*)", re.IGNORECASE)
REVISION_RE = re.compile(r"Revizyon\s*:\s*([A-Z0-9]+)\b", re.IGNORECASE)
SCREW_RE = re.compile(r"\b(\d+)\s+vida\b", re.IGNORECASE)
LABEL_RE = re.compile(r"\b([A-Z0-9]+)\s+etiketi\b")


def _normalize(text: str) -> str:
    # PDF metin katmanındaki ayrışık Türkçe karakterleri (ör. "U" + birleşik iki nokta)
    # tek karaktere indirger; satır içi fazla boşlukları sadeleştirir.
    text = unicodedata.normalize("NFC", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def read_pages(pdf_path: Path) -> list[list[str]]:
    """PDF'in her sayfasını satır listesi olarak döndürür (1. sayfa = index 0)."""
    pages: list[list[str]] = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page in pdf.pages:
            raw = page.extract_text() or ""
            lines = [_normalize(l) for l in raw.splitlines()]
            pages.append([l for l in lines if l])
    return pages


def _search(pages: list[list[str]], pattern: re.Pattern, cast=str) -> Found | None:
    for page_no, lines in enumerate(pages, start=1):
        for line in lines:
            m = pattern.search(line)
            if m:
                try:
                    value = cast(m.group(1))
                except ValueError:
                    continue
                return Found(value=value, page=page_no, quote=line)
    return None


def extract_spec(pdf_path: Path) -> dict[str, Found | None]:
    pages = read_pages(pdf_path)
    return {
        "product_code": _search(pages, PRODUCT_RE, lambda s: s.upper()),
        "revision": _search(pages, REVISION_RE, lambda s: s.upper()),
        "screw_count": _search(pages, SCREW_RE, int),
        "label": _search(pages, LABEL_RE),
    }
