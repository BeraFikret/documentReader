"""Demo için örnek belgeleri üretir: data/spec.pdf ve data/control_form.csv.

Bu belgeler tamamen uydurmadır; gerçek şirket verisi içermez.
PDF, metni seçilebilir olacak şekilde (gömülü TrueType font ile) üretilir.

Kullanım:
    python scripts/make_samples.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FONTS = ROOT / "assets" / "fonts"

# Şartnamede yer alan satırlar. Çıkarım kodu bu metni bilmez; PDF'ten okur.
SPEC_TITLE = "ÜRÜN ŞARTNAMESİ (DEMO)"
SPEC_LINES = [
    "Ürün adı: Montaj plakası",
    "Ürün kodu: DEMO-01",
    "Revizyon: B",
    "Yürürlük tarihi: 2026-11-01",
    "",
    "Montaj gereksinimleri",
    "Montajda 4 vida ve B etiketi bulunur.",
    "Vidalar plakanın dört köşesine simetrik yerleştirilir.",
    "Etiket, plakanın ön yüzünde sağ alt köşede okunur durumda olmalıdır.",
]
SPEC_FOOTER = (
    "Bu belge documentReader için hazırlanmış örnek bir belgedir; "
    "gerçek şirket verisi içermez."
)

FORM_HEADER = ["urun_kodu", "karar"]
FORM_ROWS = [["DEMO-01", "uygun"]]


def register_fonts() -> None:
    pdfmetrics.registerFont(TTFont("DejaVuSans", str(FONTS / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", str(FONTS / "DejaVuSans-Bold.ttf")))


def make_spec_pdf(path: Path, lines: list[str] = SPEC_LINES) -> Path:
    """Tek sayfalık, metni seçilebilir şartname PDF'i yazar."""
    register_fonts()
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle("DEMO-01 Ürün Şartnamesi (örnek)")
    c.setAuthor("documentReader (örnek belge)")
    width, height = A4

    y = height - 30 * mm
    c.setFont("DejaVuSans-Bold", 16)
    c.drawString(25 * mm, y, SPEC_TITLE)
    y -= 14 * mm

    for line in lines:
        if line == "Montaj gereksinimleri":
            c.setFont("DejaVuSans-Bold", 12)
            y -= 3 * mm
        else:
            c.setFont("DejaVuSans", 11)
        if line:
            c.drawString(25 * mm, y, line)
        y -= 8 * mm

    c.setFont("DejaVuSans", 8)
    c.drawString(25 * mm, 15 * mm, SPEC_FOOTER)
    c.showPage()
    c.save()
    return path


def make_control_form(path: Path, rows: list[list[str]] = FORM_ROWS) -> Path:
    """Kontrol formunu CSV olarak yazar (UTF-8, başlık satırı 1. satır)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(FORM_HEADER)
        writer.writerows(rows)
    return path


def main() -> int:
    pdf = make_spec_pdf(DATA / "spec.pdf")
    form = make_control_form(DATA / "control_form.csv")
    print(f"Yazıldı: {pdf.relative_to(ROOT)}")
    print(f"Yazıldı: {form.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
