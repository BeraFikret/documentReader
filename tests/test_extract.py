import json
import sys
from pathlib import Path

import pdfplumber
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from document_reader.__main__ import main  # noqa: E402
from document_reader.extract import build_expected  # noqa: E402
from make_samples import SPEC_LINES, make_control_form, make_spec_pdf  # noqa: E402

SPEC = ROOT / "data" / "spec.pdf"
FORM = ROOT / "data" / "control_form.csv"


def test_demo_fields_extracted_with_evidence():
    r = build_expected(SPEC, FORM)

    assert r["product_code"] == "DEMO-01"
    assert r["revision"] == "B"
    assert r["screw_count"] == 4
    assert r["label"] == "B"
    assert r["form_decision"] == "uygun"

    spec_ev = r["evidence"]["spec"]
    assert spec_ev == {
        "file": "spec.pdf",
        "page": 1,
        "quote": "Montajda 4 vida ve B etiketi bulunur.",
    }
    assert r["evidence"]["form"] == {
        "file": "control_form.csv",
        "row": 2,
        "quote": "DEMO-01,uygun",
    }


def test_quotes_really_exist_in_source_files():
    """Alıntılar sabit metin değil; kaynak dosyada gerçekten geçmeli."""
    r = build_expected(SPEC, FORM)
    with pdfplumber.open(str(SPEC)) as pdf:
        page_text = pdf.pages[r["evidence"]["spec"]["page"] - 1].extract_text()
    assert r["evidence"]["spec"]["quote"] in page_text

    lines = FORM.read_text(encoding="utf-8").splitlines()
    assert lines[r["evidence"]["form"]["row"] - 1] == r["evidence"]["form"]["quote"]


def test_missing_fields_are_null(tmp_path):
    # Vida/etiket cümlesi olmayan şartname, kararı boş form.
    lines = [l for l in SPEC_LINES if "vida" not in l]
    spec = make_spec_pdf(tmp_path / "spec.pdf", lines)
    form = make_control_form(tmp_path / "control_form.csv", [["DEMO-01", ""]])

    r = build_expected(spec, form)

    assert r["product_code"] == "DEMO-01"
    assert r["revision"] == "B"
    assert r["screw_count"] is None
    assert r["label"] is None
    assert r["form_decision"] is None
    assert r["evidence"]["form"] is None
    # Kanıt, vida cümlesi yokken bulunan başka bir alanın gerçek satırına düşer.
    assert r["evidence"]["spec"]["quote"] == "Revizyon: B"


def test_unrelated_product_in_form_gives_null_decision(tmp_path):
    form = make_control_form(tmp_path / "control_form.csv", [["DEMO-99", "uygun"]])
    r = build_expected(SPEC, form)
    assert r["product_code"] == "DEMO-01"
    assert r["form_decision"] is None


def test_cli_writes_expected_json(tmp_path):
    out = tmp_path / "expected.json"
    assert main(["--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["screw_count"] == 4
    assert data["form_decision"] == "uygun"
