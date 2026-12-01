"""Ayarsız tarama: belge -> standart ara gösterim (JSON) -> isteğe bağlı şablon çıktısı.

Ara gösterim (schema "document-reader/v1"):

{
  "schema": "document-reader/v1",
  "document": {"file": "...", "pages": 1, "methods": {"1": "ocr"}},
  "values":    {"maliyet": 12500.0, ...},          # hızlı erişim: ad -> değer
  "needs_review": ["kdv_orani"],                  # OCR güveni düşük değerler
  "variables": [ {name, label, value, type, unit?, raw, source}, ... ],
  "tables":    [ {name, file, columns: [...], rows: [...]}, ... ]
}

Araç hiçbir hedef programı tanımaz. Başka bir programa beslemek için ya bu JSON
okunur ya da kullanıcının yazdığı bir Jinja2 şablonuna dökülür.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .discover import REVIEW_BELOW, discover
from .ingest import DEFAULT_PSM, load

SCHEMA = "document-reader/v1"


def scan(path: str | Path, locale: str = "tr", ocr_lang: str = "tur+eng",
         force_ocr: bool = False, review_below: float = REVIEW_BELOW,
         ocr_psm: int = DEFAULT_PSM) -> dict[str, Any]:
    """Kütüphane girişi: belgeyi okur, değişkenleri bulur, ara gösterimi döndürür."""
    doc = load(path, ocr_lang=ocr_lang, force_ocr=force_ocr, ocr_psm=ocr_psm)
    found = discover(doc, locale=locale, review_below=review_below)
    variables = [v.as_dict() for v in found.variables]
    return {
        "schema": SCHEMA,
        "document": {
            "file": doc.file,
            "pages": doc.pages,
            "methods": {str(k): v for k, v in sorted(doc.methods.items())},
        },
        "values": {v["name"]: v["value"] for v in variables},
        "needs_review": [v["name"] for v in variables if v.get("needs_review")],
        "variables": variables,
        "tables": found.tables,
    }


def render_template(ir: dict[str, Any], template_path: str | Path) -> str:
    """Ara gösterimi kullanıcının şablonuna döker.

    Şablonda kullanılabilenler: document, values, variables, tables.
    Şablon korumalı (sandbox) ortamda çalışır: dosya sistemine ya da Python
    iç yapılarına erişemez. Tanımsız bir değişkene erişim hata verir.
    """
    from jinja2 import FileSystemLoader, StrictUndefined
    from jinja2.sandbox import SandboxedEnvironment

    template_path = Path(template_path)
    env = SandboxedEnvironment(
        loader=FileSystemLoader(str(template_path.parent)),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["json"] = lambda v: json.dumps(v, ensure_ascii=False)
    env.filters["py"] = repr            # Python sözdizimi: True, None, 'metin'
    return env.get_template(template_path.name).render(**ir)


def to_env(ir: dict[str, Any]) -> str:
    """ANAHTAR=değer satırları (kabuk betikleri ve .env dosyaları için)."""
    out = []
    for name, value in ir["values"].items():
        if isinstance(value, bool):
            value = "true" if value else "false"
        text = str(value).replace("\\", "\\\\").replace('"', '\\"')
        out.append(f'{name.upper()}="{text}"')
    return "\n".join(out) + "\n"
