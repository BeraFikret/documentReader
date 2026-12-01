import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from document_reader import render_template, scan  # noqa: E402
from document_reader.__main__ import main  # noqa: E402
from document_reader.ingest import ocr_available  # noqa: E402
from document_reader.values import parse_number, parse_value, to_identifier  # noqa: E402
from make_samples import make_scanned_pdf  # noqa: E402

needs_ocr = pytest.mark.skipif(not ocr_available("tur"),
                               reason="Tesseract ve Türkçe dil paketi kurulu değil")

LEDGER_EXPECTED = {
    "firma": ("Örnek Yazılım Ltd. Şti.", "text", None),
    "belge_no": ("MB-2026-0117", "text", None),
    "tarih": ("2026-11-15", "date", None),
    "malzeme_maliyeti": (7250.0, "money", "TRY"),
    "iscilik_maliyeti": (5250.0, "money", "TRY"),
    "maliyet": (12500.0, "money", "TRY"),
    "kdv_orani": (0.2, "percent", None),
    "kdv_tutari": (2500.0, "money", "TRY"),
    "genel_toplam": (15000.0, "money", "TRY"),
    "odeme_vadesi": (30, "number", "gün"),
    "onaylandi": (True, "bool", None),
}


# --- Değer çözme -------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("12.500,00 TL", {"type": "money", "value": 12500.0, "unit": "TRY"}),
    ("₺12.500", {"type": "money", "value": 12500.0, "unit": "TRY"}),
    ("1250.50 TL", {"type": "money", "value": 1250.5, "unit": "TRY"}),
    ("12,500.00 USD", {"type": "money", "value": 12500.0, "unit": "USD"}),
    ("%20", {"type": "percent", "value": 0.2}),
    ("18 %", {"type": "percent", "value": 0.18}),
    ("15.11.2026", {"type": "date", "value": "2026-11-15"}),
    ("31.02.2026", {"type": "text", "value": "31.02.2026"}),      # geçersiz tarih tahmin edilmez
    ("14:30", {"type": "time", "value": "14:30:00"}),
    ("3,5 kg", {"type": "number", "value": 3.5, "unit": "kg"}),
    ("1.250.000", {"type": "number", "value": 1250000}),
    ("-3,25", {"type": "number", "value": -3.25}),
    ("Evet", {"type": "bool", "value": True}),
    ("MB-2026-0117", {"type": "text", "value": "MB-2026-0117"}),
])
def test_parse_value(raw, expected):
    assert parse_value(raw) == expected


def test_locale_changes_number_reading():
    assert parse_number("12.500", "tr") == 12500
    assert parse_number("12,500", "en") == 12500
    assert parse_number("12,5", "tr") == 12.5
    assert parse_number("1.23.4") is None


def test_identifiers_are_program_friendly():
    assert to_identifier("Fatura Tarihi") == "fatura_tarihi"
    assert to_identifier("KDV Oranı (%)") == "kdv_orani"
    assert to_identifier("2. Ödeme") == "_2_odeme"


# --- Ayarsız tarama: metin katmanlı PDF ---------------------------------------

def _check_ledger(ir, skip=()):
    by_name = {v["name"]: v for v in ir["variables"]}
    for name, (value, vtype, unit) in LEDGER_EXPECTED.items():
        if name in skip:
            continue
        assert name in by_name, name
        v = by_name[name]
        assert (v["value"], v["type"], v["unit"]) == (value, vtype, unit), name
        assert v["source"]["page"] == 1
        assert v["raw"] in v["source"]["quote"]


def test_scan_text_pdf_finds_all_variables_without_config():
    ir = scan(ROOT / "data" / "muhasebe.pdf")
    assert ir["schema"] == "document-reader/v1"
    assert ir["document"]["methods"] == {"1": "text"}
    _check_ledger(ir)
    assert set(ir["values"]) == set(LEDGER_EXPECTED)          # düz cümleler değişken sayılmaz
    assert ir["needs_review"] == []


def test_scan_txt_with_several_pairs_on_one_line(tmp_path):
    f = tmp_path / "not.txt"
    f.write_text("Tarih: 01.12.2026 Saat: 09:15 Süre: 45 dk\nToplam Mesafe 12,4 km\n"
                 "Bu satır bir cümledir ve değişken içermez.\n", encoding="utf-8")
    ir = scan(f)
    assert ir["values"] == {"tarih": "2026-12-01", "saat": "09:15:00",
                            "sure": 45, "toplam_mesafe": 12.4}


def test_scan_multi_row_csv_becomes_typed_table(tmp_path):
    f = tmp_path / "liste.csv"
    f.write_text("ad;miktar;fiyat\nA;2;10,50 TL\nB;5;3 TL\n", encoding="utf-8")
    ir = scan(f)
    assert ir["variables"] == []
    t = ir["tables"][0]
    assert [c["type"] for c in t["columns"]] == ["text", "number", "money"]
    assert t["rows"][0] == {"row": 2, "cells": {"ad": "A", "miktar": 2, "fiyat": 10.5}}


def test_duplicate_labels_get_unique_names(tmp_path):
    f = tmp_path / "x.txt"
    f.write_text("Tutar: 10 TL\nTutar: 20 TL\n", encoding="utf-8")
    assert scan(f)["values"] == {"tutar": 10.0, "tutar_2": 20.0}


# --- Ayarsız tarama: taranmış (yalnızca görüntü) PDF -------------------------

@needs_ocr
def test_scan_image_only_pdf_uses_ocr():
    ir = scan(ROOT / "data" / "muhasebe_taranmis.pdf")
    assert ir["document"]["methods"] == {"1": "ocr"}
    # Yüzde işareti OCR'da kararsız okunabiliyor; o değer ayrıca ele alınır.
    _check_ledger(ir, skip={"kdv_orani"})
    for v in ir["variables"]:
        assert 0 <= v["source"]["ocr_confidence"] <= 1


@needs_ocr
def test_misread_value_is_flagged_not_silently_trusted():
    ir = scan(ROOT / "data" / "muhasebe_taranmis.pdf")
    kdv = next(v for v in ir["variables"] if v["name"] == "kdv_orani")
    if kdv["value"] != 0.2:                       # OCR yanlış okuduysa
        assert kdv["needs_review"] is True
        assert "kdv_orani" in ir["needs_review"]


@needs_ocr
def test_ocr_on_different_scan(tmp_path):
    pdf = make_scanned_pdf(tmp_path / "s.pdf", ["Maliyet: 12.500,00 TL", "Adet: 40"], seed=1)
    ir = scan(pdf)
    assert ir["values"]["maliyet"] == 12500.0
    assert ir["values"]["adet"] == 40


# --- Çıktı: şablonlar ve başka programa besleme ------------------------------

def test_python_template_output_is_importable(tmp_path):
    ir = scan(ROOT / "data" / "muhasebe.pdf")
    code = render_template(ir, ROOT / "examples" / "templates" / "python_module.py.j2")
    mod_path = tmp_path / "degiskenler.py"
    mod_path.write_text(code, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("degiskenler", mod_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.MALIYET == 12500.0
    assert mod.ONAYLANDI is True
    assert mod.SOURCES["maliyet"]["quote"] == "Maliyet: 12.500,00 TL"


def test_template_cannot_reach_python_internals(tmp_path):
    evil = tmp_path / "evil.j2"
    evil.write_text("{{ values.__class__.__mro__[1].__subclasses__() }}", encoding="utf-8")
    from jinja2.exceptions import SecurityError
    with pytest.raises(SecurityError):
        render_template({"values": {}, "variables": [], "tables": [], "document": {},
                         "needs_review": []}, evil)


def test_cli_scan_json_and_env(tmp_path, capsys):
    out = tmp_path / "scan.json"
    assert main(["scan", str(ROOT / "data" / "muhasebe.pdf"), "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["values"]["maliyet"] == 12500.0
    capsys.readouterr()
    assert main(["scan", str(ROOT / "data" / "muhasebe.pdf"), "--format", "env"]) == 0
    assert 'MALIYET="12500.0"' in capsys.readouterr().out


def test_cli_scan_missing_file(tmp_path):
    assert main(["scan", str(tmp_path / "yok.pdf")]) == 1


# --- Düzen (layout) ve OCR çöpü ---------------------------------------------

from document_reader.discover import discover  # noqa: E402
from document_reader.ingest import Document, Line  # noqa: E402


def _doc(*lines):
    return Document(file="x", pages=1, methods={1: "ocr"}, lines=list(lines))


def test_column_gap_separates_pairs():
    line = Line(1, "Ders: Programlamaya Giriş Kredi: 4",
                segments=["Ders: Programlamaya Giriş", "Kredi: 4"])
    vals = {v.name: v.value for v in discover(_doc(line)).variables}
    assert vals == {"ders": "Programlamaya Giriş", "kredi": 4}


def test_column_gap_joins_bare_key_and_value():
    line = Line(1, "Toplam KDV 16,32", segments=["Toplam KDV", "16,32"])
    vals = {v.name: v.value for v in discover(_doc(line)).variables}
    assert vals == {"toplam_kdv": 16.32}


def test_table_like_rows_are_not_turned_into_variables():
    line = Line(1, "Klavye 4 450,00 TL 1.800,00 TL",
                segments=["Klavye", "4", "450,00 TL", "1.800,00 TL"])
    assert discover(_doc(line)).variables == []


def test_leading_ocr_junk_is_ignored():
    lines = [Line(1, "— Teslim Alan: Selin Demir"), Line(1, "© Toplam Ağırlık: 86,5 kg")]
    vals = {v.name: v.value for v in discover(_doc(*lines)).variables}
    assert vals == {"teslim_alan": "Selin Demir", "toplam_agirlik": 86.5}


def test_slash_dates_follow_locale():
    assert parse_value("11/30/2026", "en") == {"type": "date", "value": "2026-11-30"}
    assert parse_value("30/11/2026", "tr") == {"type": "date", "value": "2026-11-30"}
    assert parse_value("11/30/2026", "tr")["type"] == "text"      # 30. ay yok; tahmin yok


def test_text_pdf_two_column_layout():
    ir = scan(ROOT / "testset" / "dev" / "04_sinav_sonucu.pdf")
    assert ir["values"]["ders"] == "Programlamaya Giriş"
    assert ir["values"]["kredi"] == 4
    assert ir["values"]["agirlikli_ortalama"] == 79.8


def test_semicolon_misread_as_separator_only_for_short_keys():
    lines = [Line(1, "Eşlik Eden; Gülşah Sarıkaya"),
             Line(1, "Bu belge örnektir; geçerliliği yoktur")]
    vals = {v.name: v.value for v in discover(_doc(*lines)).variables}
    assert vals == {"eslik_eden": "Gülşah Sarıkaya"}
