"""Ayar dosyası olmadan, belgedeki değişkenleri kendiliğinden bulur.

Aranan genel kalıplar (hiçbiri belli bir alana, sektöre ya da programa özgü değil):

1. Anahtar: Değer          "Fatura Tarihi: 15.11.2026"   (":" ya da "=")
   Aynı satırda birden çok çift olabilir: "Tarih: 15.11.2026 No: F-12"
2. Anahtar ...... Değer    "Ara Toplam ........ 12.500,00 TL"
3. Anahtar Değer           "Genel Toplam 14.875,00 TL"   (yalnızca değer sayı, para,
                            yüzde, tarih ya da birimli sayı olarak çözülebiliyorsa)
4. CSV tablosu             tek satırlıysa her sütun bir değişken; çok satırlıysa
                            tablo olarak, hücreler türlerine çevrilerek verilir

Her değişken: makine dostu ad, orijinal etiket, değer, tür, birim, ham metin ve kaynak.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .ingest import Document, Line
from .values import parse_value, to_identifier

LETTER = "A-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû"
KEY = rf"[{LETTER}][{LETTER}0-9 ./()&'%-]{{0,58}}?"
MAX_KEY_WORDS = 6
# OCR ile okunan bir değerin kelimelerinden biri bu güvenin altındaysa değer
# "needs_review" olarak işaretlenir. Ölçülmüş bir eşik değil; temkinli bir varsayılan.
REVIEW_BELOW = 0.85

KV_RE = re.compile(rf"^(?P<key>{KEY})\s*[:=]\s*(?P<val>.+)$")
LEADER_RE = re.compile(rf"^(?P<key>{KEY})\s*(?:\.{{3,}}|…+|_{{3,}}|-{{3,}})\s*(?P<val>.+)$")
# "Anahtar Değer": değer satır sonunda, sayıyla başlayan (ya da para simgesiyle) bir parça
TRAIL_RE = re.compile(
    rf"^(?P<key>[{LETTER}][{LETTER} ./()&'-]{{1,58}}?)\s+"
    rf"(?P<val>(?:[₺$€£%]\s*)?[-+]?\d[\d.,:/' ]*(?:\s*[%₺$€£]|\s+[{LETTER}][{LETTER}./²³°]{{0,11}})?)$"
)
# Bir değer parçasının sonunda yeni bir "Anahtar:" başlıyor mu?
NEXT_KEY_RE = re.compile(rf"\s+(?P<key>[A-ZÇĞİÖŞÜ][{LETTER}0-9.()'-]*(?:\s+[{LETTER}0-9.()'-]+){{0,3}})\s*[:=]\s*")


@dataclass
class Variable:
    name: str
    label: str
    value: object
    type: str
    raw: str
    source: dict
    unit: str | None = None
    needs_review: bool = False

    def as_dict(self) -> dict:
        # Alanlar her zaman vardır (yoksa null/false); okuyan program anahtar kontrolü yapmak zorunda kalmaz.
        return {"name": self.name, "label": self.label, "value": self.value, "type": self.type,
                "unit": self.unit, "raw": self.raw, "needs_review": self.needs_review,
                "source": self.source}


@dataclass
class Discovery:
    variables: list[Variable] = field(default_factory=list)
    tables: list[dict] = field(default_factory=list)


def _good_key(key: str) -> bool:
    key = key.strip()
    words = key.split()
    letters = sum(ch.isalpha() for ch in key)
    return 0 < len(words) <= MAX_KEY_WORDS and letters >= 2


def _source(doc: Document, line: Line, raw_value: str) -> dict:
    src = {"file": doc.file, "page": line.page, "quote": line.text,
           "method": doc.methods.get(line.page, "text")}
    conf = line.confidence_of(raw_value)
    if conf is not None:
        src["ocr_confidence"] = conf
    return src


def _split_pairs(line_text: str) -> list[tuple[str, str]]:
    """'Tarih: 15.11.2026 Fatura No: F-12' -> [('Tarih', '15.11.2026'), ('Fatura No', 'F-12')]"""
    m = KV_RE.match(line_text)
    if not m:
        return []
    pairs = []
    key, rest = m["key"], m["val"]
    while True:
        nxt = NEXT_KEY_RE.search(rest)
        if not nxt:
            pairs.append((key, rest))
            break
        pairs.append((key, rest[: nxt.start()]))
        key, rest = nxt["key"], rest[nxt.end():]
    return [(k.strip(), v.strip()) for k, v in pairs if v.strip()]


LEADING_JUNK_RE = re.compile(r"^[^\w(%₺$€£+-]+")


def _candidates_in(text: str) -> list[tuple[str, str, bool]]:
    """(anahtar, ham değer, değer türlü olmak zorunda mı) listesi.

    Ayraçlı kalıplarda (":", "=", noktalı satır) değer yazı da olabilir.
    Ayraçsız "Anahtar Değer" kalıbında değer sayı/para/tarih gibi türlü olmalıdır;
    yoksa düz cümleler değişken sanılır.
    """
    # OCR satır başına sık sık çöp karakter ekler ("— Teslim Alan: ...", "© Toplam ...").
    text = LEADING_JUNK_RE.sub("", text).strip()
    m = LEADER_RE.match(text)
    if m and _good_key(m["key"]):
        return [(m["key"].strip(), m["val"].strip(), False)]
    pairs = [(k, v, False) for k, v in _split_pairs(text) if _good_key(k)]
    if pairs:
        return pairs
    m = TRAIL_RE.match(text)
    if m and _good_key(m["key"]):
        return [(m["key"].strip(), m["val"].strip(), True)]
    # OCR iki noktayı sık sık noktalı virgül okur ("Eşlik Eden; Gülşah ..."). Yalnızca
    # satırda tek ";" varsa ve önündeki kısım form etiketi gibiyse (en çok 3 kelime,
    # her kelime büyük harfle başlıyor) ":" kabul edilir; böylece "Bu belge örnektir;
    # geçerliliği yoktur" gibi düz cümleler değişken sanılmaz.
    if text.count(";") == 1 and ":" not in text:
        key, _, val = text.partition(";")
        words = key.split()
        if (_good_key(key) and len(words) <= 3 and val.strip()
                and all(w[0].isupper() for w in words)):
            return _candidates_in(f"{key}:{val}")
    return []


def _is_bare_key(text: str) -> bool:
    text = LEADING_JUNK_RE.sub("", text).strip()
    return (_good_key(text) and ":" not in text and "=" not in text
            and not any(ch.isdigit() for ch in text))


def _candidates(line: Line, locale: str) -> list[tuple[str, str, bool]]:
    """Satır sütun aralıklarıyla parçalara ayrılmışsa önce parçalara bakılır:
    - iki parça ve ilki çıplak bir anahtarsa: "Toplam KDV      16,32" -> tek çift
    - aksi halde her parça kendi başına: "Ders: X      Kredi: 4" -> iki çift
    Parçalardan bir şey çıkmazsa satırın tamamı denenir.
    """
    if line.segments:
        segs = line.segments
        if len(segs) == 2 and _is_bare_key(segs[0]):
            if parse_value(segs[1], locale)["type"] != "text":
                return [(LEADING_JUNK_RE.sub("", segs[0]).strip(), segs[1].strip(), True)]
        found = [c for seg in segs for c in _candidates_in(seg)]
        if found:
            return found
    return _candidates_in(line.text)


def discover(doc: Document, locale: str = "tr", review_below: float = REVIEW_BELOW) -> Discovery:
    result = Discovery()
    used: dict[str, int] = {}

    def add(label: str, raw: str, source: dict, require_typed: bool = False) -> None:
        parsed = parse_value(raw, locale)
        if require_typed and parsed["type"] == "text":
            return
        base = to_identifier(label)
        used[base] = used.get(base, 0) + 1
        name = base if used[base] == 1 else f"{base}_{used[base]}"
        conf = source.get("ocr_confidence")
        result.variables.append(Variable(
            name=name, label=label, value=parsed["value"], type=parsed["type"],
            raw=raw, source=source, unit=parsed.get("unit"),
            needs_review=conf is not None and conf < review_below,
        ))

    if doc.tables:
        for t_index, table in enumerate(doc.tables):
            if len(table.rows) == 1:
                row, row_no = table.rows[0], table.row_numbers[0]
                quote = next((l.text for l in doc.lines[1:2]), "")
                for col in table.columns:
                    if row.get(col):
                        add(col, row[col], {"file": doc.file, "row": row_no,
                                            "column": col, "quote": quote, "method": "text"})
            else:
                result.tables.append(_table_dict(doc, table, t_index, locale))
        return result

    for line in doc.lines:
        for key, raw, require_typed in _candidates(line, locale):
            add(key, raw, _source(doc, line, raw), require_typed=require_typed)
    return result


def _table_dict(doc: Document, table, index: int, locale: str) -> dict:
    columns = [{"name": to_identifier(c), "label": c} for c in table.columns]
    rows = []
    for row, row_no in zip(table.rows, table.row_numbers):
        cells = {}
        for col in table.columns:
            p = parse_value(row.get(col, ""), locale) if row.get(col) else {"type": "empty", "value": None}
            cells[to_identifier(col)] = p["value"]
        rows.append({"row": row_no, "cells": cells})
    # Sütun türü: boş olmayan hücrelerin hepsi aynı türdeyse o tür, değilse "text"
    for col, meta in zip(table.columns, columns):
        types = {parse_value(r[col], locale)["type"] for r in table.rows if r.get(col)}
        meta["type"] = types.pop() if len(types) == 1 else "text"
    return {"name": f"table_{index + 1}", "file": doc.file, "columns": columns, "rows": rows}
