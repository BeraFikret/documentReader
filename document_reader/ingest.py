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
from dataclasses import dataclass, field
from pathlib import Path

from .readers import normalize

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
# Bir PDF sayfasında bundan az seçilebilir karakter varsa taranmış kabul edilir.
MIN_TEXT_CHARS = 20


class OcrUnavailable(RuntimeError):
    pass


@dataclass
class Line:
    page: int
    text: str
    confidence: float | None = None   # OCR ise satır ortalaması (0-1), metin katmanıysa None
    words: list[tuple[str, float]] = field(default_factory=list)   # OCR: (kelime, güven)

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
         encoding: str = "utf-8-sig", delimiter: str | None = None) -> Document:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _load_pdf(path, ocr_lang, force_ocr)
    if suffix in IMAGE_TYPES:
        from PIL import Image

        doc = Document(file=path.name, pages=1)
        with Image.open(path) as img:
            doc.lines = _ocr_image(img, 1, ocr_lang)
        doc.methods[1] = "ocr"
        return doc
    if suffix == ".csv":
        return _load_csv(path, encoding, delimiter)
    return _load_txt(path, encoding)


def _load_pdf(path: Path, ocr_lang: str, force_ocr: bool) -> Document:
    import pdfplumber

    doc = Document(file=path.name, pages=0)
    with pdfplumber.open(str(path)) as pdf:
        doc.pages = len(pdf.pages)
        for page_no, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            if not force_ocr and len(text.strip()) >= MIN_TEXT_CHARS:
                doc.methods[page_no] = "text"
                for raw in text.splitlines():
                    line = normalize(raw)
                    if line:
                        doc.lines.append(Line(page_no, line))
            else:
                doc.methods[page_no] = "ocr"
                img = page.to_image(resolution=300).original
                doc.lines.extend(_ocr_image(img, page_no, ocr_lang))
    return doc


def _ocr_image(img, page_no: int, lang: str) -> list[Line]:
    if not ocr_available(lang):
        raise OcrUnavailable(
            "Bu belge OCR gerektiriyor ama Tesseract ya da dil paketi bulunamadı. "
            "Ubuntu: sudo apt install tesseract-ocr tesseract-ocr-tur"
        )
    import pytesseract

    data = pytesseract.image_to_data(img.convert("L"), lang=lang,
                                     output_type=pytesseract.Output.DICT)
    words = []
    for i, word in enumerate(data["text"]):
        word = word.strip()
        conf = float(data["conf"][i])
        if not word or conf < 0:
            continue
        top, height = data["top"][i], data["height"][i]
        words.append((top + height / 2, height, data["left"][i], word, conf))

    # Tesseract, "Anahtar ........ Değer" gibi iki sütuna yayılan satırları ayrı
    # bloklara bölebilir. Bu yüzden kelimeleri bloklara göre değil, sayfadaki dikey
    # konumlarına göre görsel satırlara topluyoruz.
    words.sort()
    rows: list[list[tuple]] = []
    for w in words:
        center, height = w[0], w[1]
        if rows:
            last = rows[-1]
            ref_center = sum(x[0] for x in last) / len(last)
            ref_height = max(x[1] for x in last)
            if abs(center - ref_center) <= max(ref_height, height) * 0.5:
                last.append(w)
                continue
        rows.append([w])

    lines: list[Line] = []
    for row in rows:
        row.sort(key=lambda x: x[2])
        text = normalize(" ".join(x[3] for x in row))
        conf = sum(x[4] for x in row) / len(row) / 100
        if text:
            lines.append(Line(page_no, text, round(conf, 2),
                              [(x[3], round(x[4] / 100, 2)) for x in row]))
    return lines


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
