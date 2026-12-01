"""Ölçüm için sentetik test setleri üretir: testset/dev ve testset/holdout.

dev:     araç geliştirilirken hatalarına bakılan set
holdout: araç bu belgelere hiç bakılmadan geliştirildi; tarafsız ölçüm için

Bütün belgeler uydurmadır; kurum, kişi ve firma adları hayalidir ve her belgede
"ÖRNEK" ibaresi bulunur. Amaç aracı farklı düzen ve kalitelerde denemektir:

  01_fatura_tablolu.pdf     metinli PDF, kalem tablosu + toplamlar
  02_fis_fotograf.png       dar market fişi, telefonla çekilmiş gibi (eğik, perspektif, gölge)
  03_sertifika_taranmis.pdf taranmış katılım belgesi, filigranlı
  04_sinav_sonucu.pdf       metinli PDF, iki sütunlu düzen (aynı satırda birden çok çift)
  05_statement_en.pdf       İngilizce, en-US sayı biçimi (--locale en ile taranır)
  06_dusuk_kalite.png       düşük çözünürlüklü, gürültülü tarama

Her klasördeki truth.json her belge için beklenen değişkenleri (ad -> değer) ve tarama
seçeneklerini içerir. scripts/evaluate.py bu dosyaya göre ölçüm yapar.

Kullanım: python scripts/make_testset.py
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_samples import FONTS, register_fonts  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "testset" / "dev"
OUT_HOLD = ROOT / "testset" / "holdout"
REG = str(FONTS / "DejaVuSans.ttf")
BOLD = str(FONTS / "DejaVuSans-Bold.ttf")


# --- yardımcılar -------------------------------------------------------------

def text_pdf(path: Path, title: str, rows: list, size: int = 11) -> None:
    """rows: str (tek sütun) | (sol, sağ) iki sütun | ("TABLE", başlık, satırlar)"""
    register_fonts()
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setAuthor("documentReader test seti (örnek)")
    _, h = A4
    y = h - 25 * mm
    c.setFont("DejaVuSans-Bold", 15)
    c.drawString(20 * mm, y, title)
    y -= 12 * mm
    for row in rows:
        if isinstance(row, tuple) and row and row[0] == "TABLE":
            _, header, items = row
            xs = [20, 85, 115, 150]
            c.setFont("DejaVuSans-Bold", size)
            for x, cell in zip(xs, header):
                c.drawString(x * mm, y, cell)
            y -= 2 * mm
            c.line(20 * mm, y, 190 * mm, y)
            y -= 6 * mm
            c.setFont("DejaVuSans", size)
            for item in items:
                for x, cell in zip(xs, item):
                    c.drawString(x * mm, y, cell)
                y -= 7 * mm
            y -= 3 * mm
            continue
        c.setFont("DejaVuSans", size)
        if isinstance(row, tuple):
            c.drawString(20 * mm, y, row[0])
            c.drawString(110 * mm, y, row[1])
        elif row:
            c.drawString(20 * mm, y, row)
        y -= 8 * mm
    c.setFont("DejaVuSans", 7)
    c.drawString(20 * mm, 12 * mm, "ÖRNEK BELGE — documentReader test seti için üretilmiştir, geçerliliği yoktur.")
    c.showPage()
    c.save()


def render_lines(lines: list[str], width: int, font_size: int, margin: int = 60,
                 line_gap: float = 1.6, bold_first: bool = True, bg: int = 248,
                 mono: bool = False) -> Image.Image:
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf" if mono and Path(
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf").exists() else REG
    reg = ImageFont.truetype(font_path, font_size)
    bold = ImageFont.truetype(BOLD, int(font_size * 1.2))
    height = int(margin * 2 + len(lines) * font_size * line_gap + font_size)
    img = Image.new("L", (width, height), bg)
    d = ImageDraw.Draw(img)
    y = margin
    for i, line in enumerate(lines):
        f = bold if (i == 0 and bold_first) else reg
        d.text((margin, y), line, font=f, fill=25)
        y += int(font_size * line_gap)
    return img


def add_noise(img: Image.Image, amount: int, strength: int, rnd: random.Random) -> Image.Image:
    px = img.load()
    w, h = img.size
    for _ in range(amount):
        x, y = rnd.randrange(w), rnd.randrange(h)
        px[x, y] = max(0, min(255, px[x, y] + rnd.randint(-strength, strength)))
    return img


def to_image_pdf(img: Image.Image, path: Path, dpi: float) -> None:
    img.convert("RGB").save(str(path), "PDF", resolution=dpi)


# --- belgeler ----------------------------------------------------------------

def doc_invoice() -> dict:
    path = OUT / "01_fatura_tablolu.pdf"
    text_pdf(path, "SATIŞ FATURASI (ÖRNEK)", [
        "Satıcı: Kuzey Bilişim Ticaret A.Ş.",
        "Alıcı: Mavi Deniz Lojistik Ltd.",
        ("Fatura No: KB-2026-00981", "Fatura Tarihi: 28.11.2026"),
        ("Vade Tarihi: 28.12.2026", "Para Birimi: TRY"),
        "",
        ("TABLE", ["Ürün", "Miktar", "Birim Fiyat", "Tutar"], [
            ["Kablosuz Klavye", "4", "450,00 TL", "1.800,00 TL"],
            ["27 inç Monitör", "2", "6.250,00 TL", "12.500,00 TL"],
            ["USB-C Dönüştürücü", "6", "175,50 TL", "1.053,00 TL"],
        ]),
        "Ara Toplam ............ 15.353,00 TL",
        "İskonto Oranı: %5",
        "İskonto Tutarı: 767,65 TL",
        "KDV Oranı: %20",
        "KDV Tutarı: 2.917,07 TL",
        "Genel Toplam 17.502,42 TL",
        "",
        "Ödeme Şekli: Havale",
    ])
    return {"file": path.name, "options": {}, "expected": {
        "satici": "Kuzey Bilişim Ticaret A.Ş.",
        "alici": "Mavi Deniz Lojistik Ltd.",
        "fatura_no": "KB-2026-00981",
        "fatura_tarihi": "2026-11-28",
        "vade_tarihi": "2026-12-28",
        "para_birimi": "TRY",
        "ara_toplam": 15353.0,
        "iskonto_orani": 0.05,
        "iskonto_tutari": 767.65,
        "kdv_orani": 0.2,
        "kdv_tutari": 2917.07,
        "genel_toplam": 17502.42,
        "odeme_sekli": "Havale",
    }}


def doc_receipt_photo(rnd: random.Random) -> dict:
    lines = [
        "ÖRNEK MARKET A.Ş.",
        "Şube: Nilüfer",
        "Tarih: 30.11.2026",
        "Saat: 18:42",
        "Fiş No: 004127",
        "--------------------------",
        "Ekmek x2         20,00",
        "Süt 1L           38,50",
        "Peynir          145,90",
        "--------------------------",
        "Toplam KDV        16,32",
        "Toplam: 204,40 TL",
        "Nakit: 250,00 TL",
        "Para Üstü: 45,60 TL",
    ]
    img = render_lines(lines, 900, 40, margin=70, mono=True, bg=240)
    # telefon fotoğrafı etkisi: arka plana koy, perspektif, döndür, gölge
    canvas_img = Image.new("L", (img.width + 400, img.height + 400), 120)
    canvas_img.paste(img, (200, 200))
    w, h = canvas_img.size
    # hafif perspektif (üst kenar biraz daralıyor)
    coeffs = _perspective_coeffs(
        [(30, 0), (w - 30, 10), (w, h), (0, h - 5)],
        [(0, 0), (w, 0), (w, h), (0, h)],
    )
    canvas_img = canvas_img.transform((w, h), Image.PERSPECTIVE, coeffs, Image.BICUBIC, fillcolor=120)
    canvas_img = canvas_img.rotate(-2.2, resample=Image.BICUBIC, fillcolor=120, expand=False)
    # yandan gelen ışık: soldan sağa kararan gölge
    shade = Image.linear_gradient("L").rotate(90).resize(canvas_img.size)
    canvas_img = Image.blend(canvas_img, Image.eval(shade, lambda v: 255 - v // 4), 0.18)
    canvas_img = canvas_img.filter(ImageFilter.GaussianBlur(1.0))
    canvas_img = add_noise(canvas_img, 40000, 35, rnd)
    path = OUT / "02_fis_fotograf.png"
    canvas_img.convert("RGB").save(path)
    return {"file": path.name, "options": {}, "expected": {
        "sube": "Nilüfer",
        "tarih": "2026-11-30",
        "saat": "18:42:00",
        "fis_no": 4127,
        "toplam_kdv": 16.32,
        "toplam": 204.4,
        "nakit": 250.0,
        "para_ustu": 45.6,
    }}


def doc_certificate(rnd: random.Random) -> dict:
    lines = [
        "KATILIM BELGESİ (ÖRNEK)",
        "",
        "Kurum: Hayali Teknoloji Akademisi",
        "Ad Soyad: Deniz Yılmaz",
        "Program: Temel Veri Analizi",
        "Eğitim Süresi: 40 saat",
        "Başlangıç Tarihi: 06.10.2026",
        "Bitiş Tarihi: 14.11.2026",
        "Başarı Notu: 87/100",
        "Belge No: HTA-2026-3371",
    ]
    img = render_lines(lines, 2480, 52, margin=260, line_gap=2.0)
    d = ImageDraw.Draw(img)
    wm = ImageFont.truetype(BOLD, 150)
    layer = Image.new("L", img.size, 0)
    ImageDraw.Draw(layer).text((420, img.height // 2 - 120), "ÖRNEK — GEÇERSİZ", font=wm, fill=255)
    layer = layer.rotate(18, fillcolor=0)
    img.paste(225, mask=layer.point(lambda v: 90 if v > 0 else 0))
    d.rectangle([120, 120, img.width - 120, img.height - 120], outline=60, width=6)
    img = img.rotate(-0.8, resample=Image.BICUBIC, fillcolor=248)
    img = img.filter(ImageFilter.GaussianBlur(0.7))
    img = add_noise(img, 70000, 50, rnd)
    path = OUT / "03_sertifika_taranmis.pdf"
    to_image_pdf(img, path, 300.0)
    return {"file": path.name, "options": {}, "expected": {
        "kurum": "Hayali Teknoloji Akademisi",
        "ad_soyad": "Deniz Yılmaz",
        "program": "Temel Veri Analizi",
        "egitim_suresi": 40,
        "baslangic_tarihi": "2026-10-06",
        "bitis_tarihi": "2026-11-14",
        "basari_notu": "87/100",
        "belge_no": "HTA-2026-3371",
    }}


def doc_exam() -> dict:
    path = OUT / "04_sinav_sonucu.pdf"
    text_pdf(path, "SINAV SONUÇ BELGESİ (ÖRNEK)", [
        ("Öğrenci No: 2026101045", "Dönem: Güz"),
        ("Ders: Programlamaya Giriş", "Kredi: 4"),
        ("Vize: 72", "Final: 85"),
        ("Ödev: 90", "Devam: %80"),
        "",
        "Ağırlıklı Ortalama ........ 79,8",
        ("Harf Notu: CB", "Durum: Geçti"),
        "Sınav Tarihi: 12.01.2027",
    ])
    return {"file": path.name, "options": {}, "expected": {
        "ogrenci_no": 2026101045,
        "donem": "Güz",
        "ders": "Programlamaya Giriş",
        "kredi": 4,
        "vize": 72,
        "final": 85,
        "odev": 90,
        "devam": 0.8,
        "agirlikli_ortalama": 79.8,
        "harf_notu": "CB",
        "durum": "Geçti",
        "sinav_tarihi": "2027-01-12",
    }}


def doc_statement_en() -> dict:
    path = OUT / "05_statement_en.pdf"
    text_pdf(path, "ACCOUNT STATEMENT (SAMPLE)", [
        "Bank: Imaginary Savings Co.",
        "Statement Date: 11/30/2026",
        "Opening Balance: $2,480.00",
        "Total Deposits: $3,150.25",
        "Total Withdrawals: $1,879.50",
        "Closing Balance: $3,750.75",
        "Interest Rate: 1.5%",
        "Overdraft: No",
    ])
    return {"file": path.name, "options": {"locale": "en"}, "expected": {
        "bank": "Imaginary Savings Co.",
        "statement_date": "2026-11-30",
        "opening_balance": 2480.0,
        "total_deposits": 3150.25,
        "total_withdrawals": 1879.5,
        "closing_balance": 3750.75,
        "interest_rate": 0.015,
        "overdraft": False,
    }}


def doc_low_quality(rnd: random.Random) -> dict:
    lines = [
        "TESLİM TUTANAĞI (ÖRNEK)",
        "Teslim Eden: Ahmet Kaya",
        "Teslim Alan: Selin Demir",
        "Tarih: 02.12.2026",
        "Koli Sayısı: 12",
        "Toplam Ağırlık: 86,5 kg",
        "Hasar: Yok",
    ]
    img = render_lines(lines, 1240, 26, margin=120, line_gap=1.9)   # ~150 dpi
    img = img.rotate(1.4, resample=Image.BICUBIC, fillcolor=248)
    img = img.filter(ImageFilter.GaussianBlur(1.1))
    img = add_noise(img, 90000, 70, rnd)
    path = OUT / "06_dusuk_kalite.png"
    img.convert("RGB").save(path)
    return {"file": path.name, "options": {}, "expected": {
        "teslim_eden": "Ahmet Kaya",
        "teslim_alan": "Selin Demir",
        "tarih": "2026-12-02",
        "koli_sayisi": 12,
        "toplam_agirlik": 86.5,
        "hasar": False,
    }}


def doc_names_photo(rnd: random.Random) -> dict:
    """Türkçe harfli adlar; telefonla çekilmiş, sıkıştırılmış JPEG. (ı/i, ş/s, ğ/g karışması)"""
    lines = [
        "ZİYARETÇİ KAYDI (ÖRNEK)",
        "Ziyaretçi: Işıl Doğanay",
        "Karşılayan: Çağrı Yıldırım",
        "Firma: Güneşli Yapı Şirketi",
        "Kat: 3",
        "Giriş Saati: 09:40",
        "Çıkış Saati: 12:15",
        "Kart No: ZK-208",
        "Eşlik Eden: Gülşah Sarıkaya",
    ]
    img = render_lines(lines, 1100, 40, margin=60, mono=True, bg=232)
    bg = Image.new("L", (img.width + 260, img.height + 260), 105)
    bg.paste(img, (120, 140))
    bg = bg.rotate(-2.7, resample=Image.BICUBIC, fillcolor=105)
    bg = bg.filter(ImageFilter.GaussianBlur(1.25))
    bg = add_noise(bg, 45000, 40, rnd)
    path = OUT / "07_ziyaretci_fotograf.jpg"
    bg.convert("RGB").save(path, quality=68)
    return {"file": path.name, "options": {}, "expected": {
        "ziyaretci": "Işıl Doğanay", "karsilayan": "Çağrı Yıldırım",
        "firma": "Güneşli Yapı Şirketi", "kat": 3,
        "giris_saati": "09:40:00", "cikis_saati": "12:15:00",
        "kart_no": "ZK-208", "eslik_eden": "Gülşah Sarıkaya",
    }}


def doc_short_keys(rnd: random.Random) -> dict:
    """Kısa anahtarlar (tek kelime, 2-4 harf) ve ondalıklı değerler; küçük punto, düşük çözünürlük."""
    lines = [
        "PAKET ÖLÇÜ KARTI (ÖRNEK)",
        "Kod: PK-5520",
        "En: 42,5",
        "Boy: 31",
        "Yük: 7,25",
        "Adet: 18",
        "Raf: B4",
        "Sıra: 11",
        "Not: Kırılır",
    ]
    img = render_lines(lines, 900, 30, margin=70, mono=True, bg=240, line_gap=1.7)
    img = img.rotate(2.0, resample=Image.BICUBIC, fillcolor=240)
    img = img.filter(ImageFilter.GaussianBlur(1.1))
    img = add_noise(img, 30000, 45, rnd)
    path = OUT / "08_paket_karti.jpg"
    img.convert("RGB").save(path, quality=65)
    return {"file": path.name, "options": {}, "expected": {
        "kod": "PK-5520", "en": 42.5, "boy": 31, "yuk": 7.25,
        "adet": 18, "raf": "B4", "sira": 11, "not": "Kırılır",
    }}


# --- ayrı tutulan (holdout) set ---------------------------------------------
# Bu belgeler araç geliştirilirken bakılmadan, yalnızca ölçüm için üretildi.
# Bunlara göre araçta ayar yapılırsa ölçüm anlamını yitirir.

def hold_rent() -> dict:
    path = OUT_HOLD / "h1_kira_ozeti.pdf"
    text_pdf(path, "KİRA SÖZLEŞMESİ ÖZETİ (ÖRNEK)", [
        ("Kiraya Veren: Lale Arslan", "Kiracı: Okan Çelik"),
        "Taşınmaz Adresi: Hayal Sokak No 7 Daire 3",
        ("Başlangıç: 01.01.2027", "Süre: 12 ay"),
        ("Aylık Kira: 18.750,00 TL", "Depozito: 37.500,00 TL"),
        "Yıllık Artış Oranı ......... %25",
        ("Aidat Dahil: Hayır", "Ödeme Günü: 5"),
    ], size=10)
    return {"file": path.name, "options": {}, "expected": {
        "kiraya_veren": "Lale Arslan", "kiraci": "Okan Çelik",
        "tasinmaz_adresi": "Hayal Sokak No 7 Daire 3",
        "baslangic": "2027-01-01", "sure": 12,
        "aylik_kira": 18750.0, "depozito": 37500.0,
        "yillik_artis_orani": 0.25, "aidat_dahil": False, "odeme_gunu": 5,
    }}


def hold_utility(rnd: random.Random) -> dict:
    lines = [
        "ELEKTRİK FATURASI (ÖRNEK)",
        "Abone No: 55012873",
        "Dönem: Kasım 2026",
        "İlk Endeks: 18452",
        "Son Endeks: 18731",
        "Tüketim: 279 kWh",
        "Birim Fiyat: 2,85 TL",
        "Enerji Bedeli: 795,15 TL",
        "Vergiler Toplamı: 159,03 TL",
        "Ödenecek Tutar: 954,18 TL",
        "Son Ödeme Tarihi: 20.12.2026",
    ]
    img = render_lines(lines, 2000, 44, margin=200, line_gap=1.8)
    img = img.rotate(1.1, resample=Image.BICUBIC, fillcolor=248)
    img = img.filter(ImageFilter.GaussianBlur(0.9))
    img = add_noise(img, 60000, 55, rnd)
    path = OUT_HOLD / "h2_elektrik_taranmis.pdf"
    to_image_pdf(img, path, 250.0)
    return {"file": path.name, "options": {}, "expected": {
        "abone_no": 55012873, "donem": "Kasım 2026",
        "ilk_endeks": 18452, "son_endeks": 18731,
        "tuketim": 279, "birim_fiyat": 2.85,
        "enerji_bedeli": 795.15, "vergiler_toplami": 159.03,
        "odenecek_tutar": 954.18, "son_odeme_tarihi": "2026-12-20",
    }}


def hold_cargo(rnd: random.Random) -> dict:
    lines = [
        "KARGO TESLİM FİŞİ (ÖRNEK)",
        "Takip No: KX4471902",
        "Gönderici: Mert Aydın",
        "Alıcı: Ece Kılıç",
        "Desi: 3,5",
        "Parça Sayısı: 2",
        "Ücret: 142,90 TL",
        "Teslim Tarihi: 03.12.2026",
        "Teslim Saati: 11:05",
    ]
    img = render_lines(lines, 1000, 38, margin=60, mono=True, bg=236)
    bg = Image.new("L", (img.width + 300, img.height + 300), 95)
    bg.paste(img, (150, 130))
    bg = bg.rotate(3.0, resample=Image.BICUBIC, fillcolor=95)
    bg = bg.filter(ImageFilter.GaussianBlur(1.2))
    bg = add_noise(bg, 50000, 40, rnd)
    path = OUT_HOLD / "h3_kargo_fotograf.jpg"
    bg.convert("RGB").save(path, quality=70)
    return {"file": path.name, "options": {}, "expected": {
        "takip_no": "KX4471902", "gonderici": "Mert Aydın", "alici": "Ece Kılıç",
        "desi": 3.5, "parca_sayisi": 2, "ucret": 142.9,
        "teslim_tarihi": "2026-12-03", "teslim_saati": "11:05:00",
    }}


def hold_invoice_en(rnd: random.Random) -> dict:
    lines = [
        "INVOICE (SAMPLE)",
        "Invoice Number: INV-77310",
        "Invoice Date: 12/01/2026",
        "Due Date: 12/31/2026",
        "Subtotal: $4,200.00",
        "Tax Rate: 8.25%",
        "Tax: $346.50",
        "Total Due: $4,546.50",
        "Paid: No",
    ]
    img = render_lines(lines, 1300, 28, margin=110, line_gap=1.9)
    img = img.rotate(-1.6, resample=Image.BICUBIC, fillcolor=248)
    img = img.filter(ImageFilter.GaussianBlur(1.0))
    img = add_noise(img, 80000, 65, rnd)
    path = OUT_HOLD / "h4_invoice_en_dusuk.png"
    img.convert("RGB").save(path)
    return {"file": path.name, "options": {"locale": "en"}, "expected": {
        "invoice_number": "INV-77310", "invoice_date": "2026-12-01",
        "due_date": "2026-12-31", "subtotal": 4200.0, "tax_rate": 0.0825,
        "tax": 346.5, "total_due": 4546.5, "paid": False,
    }}


def _perspective_coeffs(src, dst):
    import numpy as np

    matrix = []
    for (x, y), (u, v) in zip(dst, src):
        matrix.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        matrix.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    a = np.array(matrix, dtype=float)
    b = np.array(src, dtype=float).reshape(8)
    return np.linalg.solve(a, b).tolist()


def _write(folder: Path, docs: list[dict], note: str) -> None:
    (folder / "truth.json").write_text(
        json.dumps({"note": note, "documents": docs}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    for d in docs:
        print(f"Yazıldı: {folder.relative_to(ROOT)}/{d['file']}  ({len(d['expected'])} beklenen)")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    OUT_HOLD.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(2026)
    dev = [doc_invoice(), doc_receipt_photo(rnd), doc_certificate(rnd),
           doc_exam(), doc_statement_en(), doc_low_quality(rnd)]
    # 2. tur: holdout'ta görülen hata türlerine (Türkçe harf, kısa anahtar) benzer,
    # içeriği farklı belgeler. İyileştirmeler bunlar üzerinde denendi.
    dev += [doc_names_photo(random.Random(7001)), doc_short_keys(random.Random(7002))]
    _write(OUT, dev, "Geliştirme seti: hatalara bakılarak araç iyileştirildi. Sentetik, uydurma belgeler.")
    rnd_h = random.Random(4242)
    hold = [hold_rent(), hold_utility(rnd_h), hold_cargo(rnd_h), hold_invoice_en(rnd_h)]
    _write(OUT_HOLD, hold, "Ayrı tutulan set: araç bu belgelere bakılmadan geliştirildi. Sentetik, uydurma belgeler.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
