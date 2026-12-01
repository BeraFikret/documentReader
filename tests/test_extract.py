import json
import sys
from pathlib import Path

import pdfplumber
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from document_reader import ConfigError, read_documents  # noqa: E402
from document_reader.__main__ import main  # noqa: E402
from make_samples import SPEC_LINES, make_control_form, make_spec_pdf  # noqa: E402

CONFIG = ROOT / "config.yaml"


# --- Örnek senaryo (config.yaml) -------------------------------------------

def test_example_config_extracts_all_fields_with_sources():
    r = read_documents(CONFIG)

    assert r["values"] == {
        "product_code": "DEMO-01",
        "revision": "B",
        "screw_count": 4,
        "label": "B",
        "form_decision": "uygun",
    }
    assert r["missing"] == []
    assert r["sources"]["screw_count"] == {
        "file": "spec.pdf", "page": 1, "quote": "Montajda 4 vida ve B etiketi bulunur.",
    }
    assert r["sources"]["form_decision"] == {
        "file": "control_form.csv", "row": 2, "column": "karar", "quote": "DEMO-01,uygun",
    }


def test_quotes_really_exist_in_source_files():
    """Alıntılar sabit metin değil; kaynak dosyada gerçekten geçmeli."""
    r = read_documents(CONFIG)
    with pdfplumber.open(str(ROOT / "data" / "spec.pdf")) as pdf:
        for name in ("product_code", "revision", "screw_count", "label"):
            src = r["sources"][name]
            assert src["quote"] in pdf.pages[src["page"] - 1].extract_text()

    lines = (ROOT / "data" / "control_form.csv").read_text(encoding="utf-8").splitlines()
    src = r["sources"]["form_decision"]
    assert lines[src["row"] - 1] == src["quote"]


def test_missing_fields_are_null(tmp_path):
    spec = make_spec_pdf(tmp_path / "spec.pdf", [l for l in SPEC_LINES if "vida" not in l])
    form = make_control_form(tmp_path / "form.csv", [["DEMO-01", ""]])

    r = read_documents(CONFIG, overrides={"spec": spec, "form": form})

    assert r["values"]["product_code"] == "DEMO-01"
    assert r["values"]["screw_count"] is None
    assert r["values"]["label"] is None
    assert r["values"]["form_decision"] is None
    assert r["sources"]["screw_count"] is None
    assert set(r["missing"]) == {"screw_count", "label", "form_decision"}


def test_where_uses_value_of_earlier_field(tmp_path):
    form = make_control_form(tmp_path / "form.csv",
                             [["DEMO-99", "ret"], ["DEMO-01", "uygun"]])
    r = read_documents(CONFIG, overrides={"form": form})
    assert r["values"]["form_decision"] == "uygun"
    assert r["sources"]["form_decision"]["row"] == 3


def test_unreadable_source_gives_nulls_and_warning(tmp_path):
    r = read_documents(CONFIG, overrides={"spec": tmp_path / "yok.pdf"})
    assert r["values"]["revision"] is None
    assert r["values"]["form_decision"] is None   # ürün kodu okunamadı -> satır seçilemez
    assert any("spec" in w for w in r["warnings"])


# --- Genellik: vida örneğiyle ilgisi olmayan bir belge türü -----------------

def test_works_for_a_different_document_type(tmp_path):
    (tmp_path / "fatura.txt").write_text(
        "ACME Yazılım Ltd.\nFatura No: F-2026-0042\nTarih: 15.11.2026\n"
        "Genel Toplam: 1250.50 TL\n",
        encoding="utf-8",
    )
    (tmp_path / "odemeler.csv").write_text(
        "fatura_no;durum\nF-2026-0041;ödendi\nF-2026-0042;bekliyor\n", encoding="utf-8"
    )
    config = {
        "sources": {
            "fatura": "fatura.txt",
            "odemeler": {"path": "odemeler.csv", "delimiter": ";"},
        },
        "fields": {
            "invoice_no": {"source": "fatura", "pattern": r"Fatura No:\s*(\S+)"},
            "total": {"source": "fatura", "pattern": r"Genel Toplam:\s*([\d.]+)", "type": "float"},
            "status": {
                "source": "odemeler",
                "column": "durum",
                "where": {"column": "fatura_no", "equals": "{invoice_no}"},
            },
        },
    }
    r = read_documents(config, base_dir=tmp_path)

    assert r["values"] == {"invoice_no": "F-2026-0042", "total": 1250.5, "status": "bekliyor"}
    assert r["sources"]["total"] == {"file": "fatura.txt", "page": 1,
                                     "quote": "Genel Toplam: 1250.50 TL"}
    assert r["sources"]["status"]["row"] == 3


# --- Ayar hataları erken yakalanır ------------------------------------------

@pytest.mark.parametrize("bad, message", [
    ({"sources": {"a": "x.pdf"}, "fields": {"f": {"source": "b", "pattern": "x"}}},
     "bilinmeyen kaynağa"),
    ({"sources": {"a": "x.pdf"}, "fields": {"f": {"source": "a", "pattern": "("}}},
     "kalıbı hatalı"),
    ({"sources": {"a": "x.docx"}, "fields": {"f": {"source": "a", "pattern": "x"}}},
     "desteklenmiyor"),
    ({"sources": {"a": "x.csv"},
      "fields": {"f": {"source": "a", "column": "c",
                       "where": {"column": "k", "equals": "{sonra}"}}}},
     "daha önce tanımlanmamış"),
])
def test_config_errors_are_reported(bad, message):
    with pytest.raises(ConfigError, match=message):
        read_documents(bad)


# --- Komut satırı -----------------------------------------------------------

def test_cli_writes_result_json(tmp_path):
    out = tmp_path / "result.json"
    assert main(["extract", "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["values"]["screw_count"] == 4


def test_cli_reports_config_error(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("sources: {}\n", encoding="utf-8")
    assert main(["extract", "--config", str(bad), "--out", str(tmp_path / "o.json")]) == 2
