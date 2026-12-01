"""Örnek belgeleri üretir (hepsi uydurmadır, gerçek şirket verisi içermez):

- data/spec.pdf               metni seçilebilir şartname (hedefli mod örneği)
- data/control_form.csv       kontrol formu (hedefli mod örneği)
- data/muhasebe.pdf           metni seçilebilir muhasebe belgesi (tarama modu)
- data/muhasebe_taranmis.pdf  aynı belgenin taranmış hali: metin katmanı yok,
                              yalnızca görüntü; okumak için OCR gerekir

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


LEDGER_TITLE = "ÖRNEK MUHASEBE BELGESİ"
LEDGER_LINES = [
    "Firma: Örnek Yazılım Ltd. Şti.",
    "Belge No: MB-2026-0117",
    "Tarih: 15.11.2026",
    "",
    "Malzeme Maliyeti ........ 7.250,00 TL",
    "İşçilik Maliyeti ........ 5.250,00 TL",
    "Maliyet: 12.500,00 TL",
    "KDV Oranı: %20",
    "KDV Tutarı: 2.500,00 TL",
    "Genel Toplam 15.000,00 TL",
    "",
    "Ödeme Vadesi: 30 gün",
    "Onaylandı: Evet",
    "",
    "Bu belge documentReader için hazırlanmış örnek bir belgedir.",
]


def make_ledger_pdf(path: Path, lines: list[str] = LEDGER_LINES) -> Path:
    """Metni seçilebilir muhasebe belgesi."""
    register_fonts()
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle("Örnek muhasebe belgesi")
    c.setAuthor("documentReader (örnek belge)")
    _, height = A4
    y = height - 30 * mm
    c.setFont("DejaVuSans-Bold", 16)
    c.drawString(25 * mm, y, LEDGER_TITLE)
    y -= 14 * mm
    c.setFont("DejaVuSans", 12)
    for line in lines:
        if line:
            c.drawString(25 * mm, y, line)
        y -= 9 * mm
    c.showPage()
    c.save()
    return path


def make_scanned_pdf(path: Path, lines: list[str] = LEDGER_LINES, seed: int = 7) -> Path:
    """Aynı belgenin 'taranmış' hali: yazı resme çizilir, hafif eğim ve gren eklenir,
    PDF'e yalnızca görüntü olarak konur. Seçilebilir metin içermez."""
    import random

    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    rnd = random.Random(seed)
    w, h = 2480, 3508                       # A4, 300 dpi
    img = Image.new("L", (w, h), 245)
    draw = ImageDraw.Draw(img)
    bold = ImageFont.truetype(str(FONTS / "DejaVuSans-Bold.ttf"), 64)
    regular = ImageFont.truetype(str(FONTS / "DejaVuSans.ttf"), 50)
    y = 300
    draw.text((290, y), LEDGER_TITLE, font=bold, fill=20)
    y += 170
    for line in lines:
        if line:
            draw.text((290, y), line, font=regular, fill=rnd.randint(15, 45))
        y += 105
    # tarayıcı izi: hafif eğim, bulanıklık ve gren
    img = img.rotate(0.6, resample=Image.BICUBIC, fillcolor=245)
    img = img.filter(ImageFilter.GaussianBlur(0.8))
    px = img.load()
    for _ in range(60000):
        x, yy = rnd.randrange(w), rnd.randrange(h)
        px[x, yy] = max(0, min(255, px[x, yy] + rnd.randint(-60, 60)))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(str(path), "PDF", resolution=300.0)
    return path


def main() -> int:
    for p in (
        make_spec_pdf(DATA / "spec.pdf"),
        make_control_form(DATA / "control_form.csv"),
        make_ledger_pdf(DATA / "muhasebe.pdf"),
        make_scanned_pdf(DATA / "muhasebe_taranmis.pdf"),
    ):
        print(f"Yazıldı: {p.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
