"""PDF ve CSV çıktılarını sözleşmedeki expected.json yapısına birleştirir."""

from __future__ import annotations

from pathlib import Path

from .csv_reader import find_record
from .pdf_reader import Found, extract_spec

# Şartname kanıtı olarak öncelikle vida/etiket cümlesi gösterilir; o yoksa
# bulunan ilk alanın satırı kullanılır.
SPEC_EVIDENCE_PRIORITY = ("screw_count", "label", "revision", "product_code")


def _val(f: Found | None):
    return f.value if f else None


def _spec_evidence(spec: dict[str, Found | None], file_name: str) -> dict | None:
    for key in SPEC_EVIDENCE_PRIORITY:
        f = spec.get(key)
        if f:
            return {"file": file_name, "page": f.page, "quote": f.quote}
    return None


def build_expected(spec_pdf: Path, control_csv: Path) -> dict:
    spec = extract_spec(spec_pdf)
    product_code = _val(spec["product_code"])
    record = find_record(control_csv, product_code)

    if product_code is None and record is not None:
        product_code = record.product_code

    form_evidence = None
    form_decision = None
    if record is not None:
        form_decision = record.decision
        if form_decision is not None:
            form_evidence = {
                "file": control_csv.name,
                "row": record.row,
                "quote": record.quote,
            }

    return {
        "product_code": product_code,
        "revision": _val(spec["revision"]),
        "screw_count": _val(spec["screw_count"]),
        "label": _val(spec["label"]),
        "form_decision": form_decision,
        "evidence": {
            "spec": _spec_evidence(spec, spec_pdf.name),
            "form": form_evidence,
        },
        # Sözleşmeye ek: her alanın ayrı kaynağı. Okuyan kişi hangi değerin
        # hangi satırdan geldiğini tek tek görebilir.
        "field_sources": {
            key: ({"file": spec_pdf.name, "page": f.page, "quote": f.quote} if f else None)
            for key, f in spec.items()
        },
    }
