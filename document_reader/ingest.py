"""Her belge türünü ortak bir yapıya çevirir: sayfa + satır + (varsa) OCR güveni.

- Metin katmanı olan PDF: doğrudan okunur (method = "text").
- Metin katmanı olmayan (taranmış) PDF sayfası: görüntüye çevrilip OCR yapılır
  (method = "ocr"). Bir PDF'te iki tür sayfa karışık olabilir; karar sayfa başınadır.
- Resim (png, jpg, tif...): OCR.
- TXT: satırlar; form feed (\\f) sayfa ayracı sayılır.
- CSV: tablo olarak okunur (ayrıca satırları da metin olarak tutulur).
"""

from __future__ import annotations

import csv
import shutil
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .readers import normalize

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
# Bir PDF sayfasında bundan az seçilebilir karakter varsa taranmış kabul edilir.
MIN_TEXT_CHARS = 20
# Satır içinde kelimeler arası boşluk, ortalama karakter genişliğinin bu katından
# büyükse sütun aralığı sayılır.
COLUMN_GAP_CHARS = 3.0
# Tesseract sayfa düzeni kipi (psm). 3 = otomatik, 4 = tek sütun, 6 = tek blok.
DEFAULT_PSM = 3
# İlk OCR'da kelime yüksekliklerinin ortancası bu kadar pikselden küçükse görüntü
# 2 kat büyütülüp yeniden okunur. Küçük/bulanık yazıda Türkçe harf hatalarını
# azalttığı deneyle görüldü: scripts/experiments/ocr_upscale.py
SMALL_TEXT_PX = 32
UPSCALE = 1.5


class OcrUnavailable(RuntimeError):
    pass


@dataclass
class Line:
    page: int
    text: str
    confidence: float | None = None   # OCR ise satır ortalaması (0-1), metin katmanıysa None
    words: list[tuple[str, float]] = field(default_factory=list)   # OCR: (kelime, güven)
    segments: list[str] = field(default_factory=list)   # büyük yatay boşluklarla ayrılmış parçalar

    def confidence_of(self, fragment: str) -> float | None:
        """Satırın bir parçasını (ör. değer) oluşturan kelimelerin en düşük OCR güveni."""
        if not self.words:
            return self.confidence
        pool = list(self.words)
        confs = []
        for token in fragment.split():
            for i, (word, conf) in enumerate(pool):
                if token in word or word in token:
                    confs.append(conf)
                    pool.pop(i)
                    break
        return min(confs) if confs else self.confidence


@dataclass
class Table:
    columns: list[str]
    rows: list[dict[str, str]]
    row_numbers: list[int]            # dosyadaki fiziksel satır (başlık = 1)
    page: int = 1


@dataclass
class Document:
    file: str
    pages: int
    methods: dict[int, str] = field(default_factory=dict)   # sayfa -> "text" | "ocr"
    lines: list[Line] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)


def ocr_available(lang: str = "tur") -> bool:
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract

        return lang.split("+")[0] in pytesseract.get_languages(config="")
    except Exception:
        return False


def load(path: str | Path, ocr_lang: str = "tur+eng", force_ocr: bool = False,
         encoding: str = "utf-8-sig", delimiter: str | None = None,
         ocr_psm: int = DEFAULT_PSM) -> Document:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _load_pdf(path, ocr_lang, force_ocr, ocr_psm)
    if suffix in IMAGE_TYPES:
        from PIL import Image

        doc = Document(file=path.name, pages=1)
        with Image.open(path) as img:
            doc.lines = _ocr_image(img, 1, ocr_lang, ocr_psm)
        doc.methods[1] = "ocr"
        return doc
    if suffix == ".csv":
        return _load_csv(path, encoding, delimiter)
    return _load_txt(path, encoding)


def _load_pdf(path: Path, ocr_lang: str, force_ocr: bool, ocr_psm: int) -> Document:
    import pdfplumber

    doc = Document(file=path.name, pages=0)
    with pdfplumber.open(str(path)) as pdf:
        doc.pages = len(pdf.pages)
        for page_no, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            if not force_ocr and len(text.strip()) >= MIN_TEXT_CHARS:
                doc.methods[page_no] = "text"
                words = [
                    {"cy": (w["top"] + w["bottom"]) / 2, "h": w["bottom"] - w["top"],
                     "x0": w["x0"], "x1": w["x1"], "text": w["text"], "conf": None}
                    for w in page.extract_words(keep_blank_chars=False, use_text_flow=False)
                ]
                doc.lines.extend(_group_words(words, page_no))
            else:
                doc.methods[page_no] = "ocr"
                img = page.to_image(resolution=300).original
                doc.lines.extend(_ocr_image(img, page_no, ocr_lang, ocr_psm))
    return doc


def _ocr_image(img, page_no: int, lang: str, psm: int = DEFAULT_PSM) -> list[Line]:
    if not ocr_available(lang):
        raise OcrUnavailable(
            "Bu belge OCR gerektiriyor ama Tesseract ya da dil paketi bulunamadı. "
            "Ubuntu: sudo apt install tesseract-ocr tesseract-ocr-tur"
        )
    from PIL import Image

    gray = img.convert("L")
    words = _tesseract_words(gray, lang, psm)
    heights = sorted(w["h"] for w in words)
    if heights and heights[len(heights) // 2] < SMALL_TEXT_PX:
        big = gray.resize((int(gray.width * UPSCALE), int(gray.height * UPSCALE)), Image.LANCZOS)
        words = _tesseract_words(big, lang, psm)
        for w in words:                    # koordinatları özgün ölçeğe döndür
            for k in ("cy", "h", "x0", "x1"):
                w[k] /= UPSCALE
    return _group_words(words, page_no)


def _tesseract_words(gray, lang: str, psm: int) -> list[dict]:
    import pytesseract

    data = pytesseract.image_to_data(gray, lang=lang, config=f"--psm {psm}",
                                     output_type=pytesseract.Output.DICT)
    words = []
    for i, word in enumerate(data["text"]):
        word = word.strip()
        conf = float(data["conf"][i])
        if not word or conf < 0:
            continue
        top, height, left = data["top"][i], data["height"][i], data["left"][i]
        words.append({"cy": top + height / 2, "h": height, "x0": left,
                      "x1": left + data["width"][i], "text": word, "conf": conf / 100})
    return words


def _group_words(words: list[dict], page_no: int) -> list[Line]:
    """Kelimeleri sayfadaki dikey konumlarına göre görsel satırlara toplar.

    OCR, "Anahtar ........ Değer" gibi iki sütuna yayılan satırları ayrı bloklara
    bölebilir; bu yüzden bloklara değil konuma bakılır. Satır içindeki büyük yatay
    boşluklar (sütun aralığı) ayrıca not edilir: "Ders: X   Kredi: 4" iki parçadır.
    """
    words = sorted(words, key=lambda w: (w["cy"], w["x0"]))
    rows: list[list[dict]] = []
    for w in words:
        if rows:
            last = rows[-1]
            ref_cy = sum(x["cy"] for x in last) / len(last)
            ref_h = max(x["h"] for x in last)
            if abs(w["cy"] - ref_cy) <= max(ref_h, w["h"]) * 0.5:
                last.append(w)
                continue
        rows.append([w])

    lines: list[Line] = []
    for row in rows:
        row.sort(key=lambda x: x["x0"])
        texts = [unicodedata.normalize("NFC", x["text"]) for x in row]
        chars = sum(len(t) for t in texts) or 1
        char_w = sum(x["x1"] - x["x0"] for x in row) / chars
        segments, current = [], [texts[0]]
        for prev, w, t in zip(row, row[1:], texts[1:]):
            if w["x0"] - prev["x1"] > COLUMN_GAP_CHARS * char_w:
                segments.append(" ".join(current))
                current = []
            current.append(t)
        segments.append(" ".join(current))
        text = normalize(" ".join(texts))
        if not text:
            continue
        confs = [x["conf"] for x in row if x["conf"] is not None]
        line = Line(page_no, text,
                    round(sum(confs) / len(confs), 2) if confs else None,
                    [(t, round(x["conf"], 2)) for t, x in zip(texts, row)] if confs else [],
                    [normalize(sg) for sg in segments] if len(segments) > 1 else [])
        lines.append(line)
    return lines


def page_images(path: str | Path, dpi: int = 150, max_pages: int = 10) -> list:
    """Görüntü destekli modellere göndermek için sayfa görüntüleri."""
    from PIL import Image

    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in IMAGE_TYPES:
        with Image.open(path) as img:
            return [img.convert("RGB")]
    if suffix == ".pdf":
        import pdfplumber

        with pdfplumber.open(str(path)) as pdf:
            return [p.to_image(resolution=dpi).original.convert("RGB")
                    for p in pdf.pages[:max_pages]]
    return []


def _load_txt(path: Path, encoding: str) -> Document:
    content = path.read_text(encoding=encoding)
    pages = content.split("\f")
    doc = Document(file=path.name, pages=len(pages))
    for page_no, page in enumerate(pages, start=1):
        doc.methods[page_no] = "text"
        for raw in page.splitlines():
            line = normalize(raw)
            if line:
                doc.lines.append(Line(page_no, line))
    return doc


def _load_csv(path: Path, encoding: str, delimiter: str | None) -> Document:
    content = path.read_text(encoding=encoding)
    raw_lines = content.splitlines()
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(content[:4096], delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    doc = Document(file=path.name, pages=1, methods={1: "text"})
    if not raw_lines:
        return doc
    header = [h.strip() for h in next(csv.reader([raw_lines[0]], delimiter=delimiter))]
    rows, numbers = [], []
    for row_no, line in enumerate(raw_lines[1:], start=2):
        if not line.strip():
            continue
        values = next(csv.reader([line], delimiter=delimiter))
        rows.append({h: (values[i].strip() if i < len(values) else "") for i, h in enumerate(header)})
        numbers.append(row_no)
    doc.tables.append(Table(header, rows, numbers))
    doc.lines = [Line(1, normalize(l)) for l in raw_lines if l.strip()]
    return doc
