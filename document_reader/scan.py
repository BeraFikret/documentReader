"""Ayarsız tarama: belge -> standart ara gösterim (JSON) -> isteğe bağlı şablon çıktısı.

Ara gösterim (schema "document-reader/v1"):

{
  "schema": "document-reader/v1",
  "document": {"file": "...", "pages": 1, "methods": {"1": "ocr"}},
  "values":    {"maliyet": 12500.0, ...},          # hızlı erişim: ad -> değer
  "needs_review": ["kdv_orani"],                  # OCR güveni düşük değerler
  "variables": [ {name, label, value, type, unit?, raw, source}, ... ],
  "tables":    [ {name, file, columns: [...], rows: [...]}, ... ],
  "commands":  [ {action, args, source}, ... ],   # yalnızca model + şema ile
  "llm":       {model, mode, added, rejected, ...} # yalnızca model kullanıldıysa
}

Araç hiçbir hedef programı tanımaz. Başka bir programa beslemek için ya bu JSON
okunur ya da kullanıcının yazdığı bir Jinja2 şablonuna dökülür.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .discover import REVIEW_BELOW, discover
from .ingest import DEFAULT_PSM, Document, OcrUnavailable, load

SCHEMA = "document-reader/v1"


def scan(path: str | Path, locale: str = "tr", ocr_lang: str = "tur+eng",
         force_ocr: bool = False, review_below: float = REVIEW_BELOW,
         ocr_psm: int = DEFAULT_PSM, llm=None, schema=None,
         llm_mode: str = "text") -> dict[str, Any]:
    """Kütüphane girişi: belgeyi okur, değişkenleri bulur, ara gösterimi döndürür.

    llm:      isteğe bağlı LLMConfig. Verilmezse yalnızca kural tabanlı tarama yapılır.
    schema:   isteğe bağlı şema (dosya yolu ya da sözlük): aranacak alanlar ve eylemler.
    llm_mode: "text" (belgenin okunan metni gönderilir) ya da "vision" (sayfa
              görüntüleri de gönderilir; görüntü destekli model gerekir).
    """
    try:
        doc = load(path, ocr_lang=ocr_lang, force_ocr=force_ocr, ocr_psm=ocr_psm)
    except OcrUnavailable:
        if not (llm and llm_mode == "vision"):
            raise
        # OCR yoksa görüntüyü doğrudan modele göster; sonuçlar metne karşı doğrulanamaz.
        doc = Document(file=Path(path).name, pages=0)
    found = discover(doc, locale=locale, review_below=review_below)
    variables = [v.as_dict() for v in found.variables]
    ir = {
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
        "commands": [],
    }
    if llm is not None:
        _apply_llm(ir, doc, path, llm, schema, llm_mode, locale)
    return ir


def _apply_llm(ir, doc, path, llm, schema, mode, locale) -> None:
    from .ingest import page_images
    from .llm import load_schema, run_llm

    images = page_images(path) if mode == "vision" else None
    result = run_llm(doc, ir["variables"], llm, load_schema(schema), images, locale)
    for v in result["variables"]:
        ir["variables"].append(v)
        ir["values"][v["name"]] = v["value"]
        if v["needs_review"]:
            ir["needs_review"].append(v["name"])
    by_name = {v["name"]: v for v in ir["variables"]}
    for c in result["corrections"]:
        by_name[c["name"]]["suggestion"] = {k: c[k] for k in
                                            ("suggested_raw", "suggested_value", "reason")}
    ir["commands"] = result["commands"]
    ir["llm"] = {"model": result["model"], "mode": mode,
                 "verified_against_text": result["verified_against_text"],
                 "added": [v["name"] for v in result["variables"]],
                 "rejected": result["rejected"]}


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
