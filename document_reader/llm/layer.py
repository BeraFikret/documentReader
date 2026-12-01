"""İsteğe bağlı dil modeli katmanı.

Kural tabanlı taramanın üzerine eklenir; onu değiştirmez:

1. Modelden belgedeki değişkenleri (ve şema verildiyse komutları) JSON olarak ister.
2. Her sonucu DOĞRULAR:
   - alıntı belgenin metninde birebir (boşluk/büyük-küçük harf farkı hariç) geçmeli,
   - ham değer alıntının içinde geçmeli,
   - komut, şemadaki eylem listesinde olmalı; argümanları tanımlı türlerde olmalı.
   Doğrulanamayan her şey "rejected" listesine gerekçesiyle yazılır, sonuçlara girmez.
3. Kural tabanlı modun bulduğu değişkenler önceliklidir; model yalnızca eksikleri ekler.
4. OCR'ın şüpheli bulduğu değerler için modelden düzeltme ÖNERİSİ alınır. Öneri
   değerin yerine yazılmaz; "suggestion" alanına konur ve değer işaretli kalır.

Araç hiçbir hedef program, alan ya da komut bilmez; hepsi kullanıcının şemasından gelir.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from ..ingest import Document
from ..values import parse_value, to_identifier
from .providers import LLMConfig, LLMError, chat

ARG_TYPES = {"text", "number", "bool", "date", "time", "money", "percent", "any"}


# --- şema --------------------------------------------------------------------

def load_schema(spec: str | Path | dict | None) -> dict:
    """Kullanıcı şeması: isteğe bağlı 'fields' ve 'actions'.

    fields:
      ad: {type: number, description: "..."}
    actions:
      eylem_adi:
        description: "..."
        args: {arg_adi: number, diger: text}
    """
    if spec is None:
        return {"fields": {}, "actions": {}}
    if isinstance(spec, dict):
        raw = spec
    else:
        path = Path(spec)
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() == ".json":
            raw = json.loads(text)
        else:
            import yaml

            raw = yaml.safe_load(text) or {}
    fields = raw.get("fields") or {}
    actions = raw.get("actions") or {}
    for name, a in actions.items():
        for arg, t in ((a or {}).get("args") or {}).items():
            t = t if isinstance(t, str) else (t or {}).get("type", "any")
            if t not in ARG_TYPES:
                raise ValueError(f"Şema: '{name}.{arg}' türü geçersiz: {t!r} "
                                 f"(geçerli: {', '.join(sorted(ARG_TYPES))})")
    return {"fields": fields, "actions": actions}


# --- istem -------------------------------------------------------------------

SYSTEM = """Sen bir belge okuma yardımcısısın. Yalnızca belgede GERÇEKTEN yazan bilgileri çıkarırsın.
Kurallar:
- Tahmin etme, tamamlama, uydurma. Belgede yoksa yazma.
- Her sonuç için "quote" alanına belgedeki satırı HARFİ HARFİNE kopyala (düzeltme yapma).
- "raw" alanına değerin belgede yazdığı haliyle ham metnini koy; "raw" mutlaka "quote" içinde geçmeli.
- Yanıtın YALNIZCA geçerli bir JSON nesnesi olsun; açıklama ya da kod bloğu ekleme."""


def build_prompt(doc: Document, schema: dict, known: list[dict], suspects: list[dict],
                 with_images: bool) -> str:
    parts = []
    if doc.lines:
        numbered = "\n".join(f"[s{l.page}] {l.text}" for l in doc.lines)
        parts.append("BELGE METNİ (her satırın başında sayfa numarası var):\n" + numbered)
    if with_images:
        parts.append("Belgenin sayfa görüntüleri de ekte. Metin ile görüntü çelişirse "
                     "görüntüde gördüğünü 'quote' ve 'raw' olarak yaz.")
    if known:
        parts.append("ZATEN BULUNAN DEĞİŞKENLER (bunları tekrar yazma):\n" +
                     ", ".join(v["name"] for v in known))
    if schema["fields"]:
        parts.append("ARANACAK ALANLAR (bulursan bu adlarla yaz):\n" +
                     json.dumps(schema["fields"], ensure_ascii=False, indent=1))
    if schema["actions"]:
        parts.append(
            "İZİN VERİLEN EYLEMLER (cümlelerde anlatılan işleri yalnızca bunlarla ifade et; "
            "listede olmayan eylem kullanma, uymayanı atla):\n" +
            json.dumps(schema["actions"], ensure_ascii=False, indent=1))
    if suspects:
        parts.append(
            "OCR'IN EMİN OLMADIĞI DEĞERLER (görüntüde/bağlamda doğru yazımı nedir? "
            "Emin değilsen önerme):\n" +
            json.dumps([{"name": s["name"], "raw": s["raw"], "quote": s["source"]["quote"]}
                        for s in suspects], ensure_ascii=False, indent=1))
    parts.append("""YANIT BİÇİMİ:
{
  "variables": [{"name": "snake_case_ad", "label": "belgedeki etiket", "raw": "ham değer",
                 "quote": "belgedeki satır", "page": 1}],
  "commands":  [{"action": "eylem_adi", "args": {"arg": "değer"}, "quote": "belgedeki cümle", "page": 1}],
  "corrections": [{"name": "değişken adı", "suggested_raw": "doğru yazım", "reason": "kısa gerekçe"}]
}
Boş listeler serbest. Değerleri sayıya çevirmene gerek yok; "raw" yeterli.""")
    return "\n\n".join(parts)


# --- yanıtı çözme ve doğrulama ------------------------------------------------

def _norm(text: str) -> str:
    text = unicodedata.normalize("NFC", str(text)).casefold()
    return re.sub(r"\s+", " ", text).strip()


def parse_json_reply(text: str) -> dict:
    """Modeller bazen JSON'u kod bloğuna sarar ya da önüne açıklama ekler; ilk nesneyi bul."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start = text.find("{")
    if start < 0:
        raise LLMError("Model yanıtında JSON nesnesi yok.")
    depth, in_str, esc = 0, False, False
    for i, ch in enumerate(text[start:], start):
        if in_str:
            esc = (ch == "\\") and not esc
            if ch == '"' and not esc:
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except json.JSONDecodeError as e:
                    raise LLMError(f"Model yanıtındaki JSON bozuk: {e}") from None
    raise LLMError("Model yanıtındaki JSON tamamlanmamış.")


def _find_quote(doc: Document, quote: str, page: int | None):
    """Alıntıyı belgede ara; (sayfa, alıntının başladığı satır) döndür.

    Önce tek satırlarda aranır. Bulunamazsa alıntının ardışık en çok 3 satıra
    yayıldığı durum denenir; bu durumda alıntının ilk satırla başladığından emin
    olunur (yoksa önceki bir satır yanlışlıkla kaynak gösterilirdi).
    """
    q = _norm(quote)
    if not q:
        return None
    all_pages = sorted({l.page for l in doc.lines})
    order = ([page] if page in all_pages else []) + [p for p in all_pages if p != page]
    for p in order:
        for line in (l for l in doc.lines if l.page == p):
            if q in _norm(line.text):
                return p, line
    for p in order:
        lines = [l for l in doc.lines if l.page == p]
        for i, line in enumerate(lines):
            for n in (2, 3):
                chunk = lines[i:i + n]
                if len(chunk) < n:
                    break
                joined = _norm(" ".join(l.text for l in chunk))
                rest = _norm(" ".join(l.text for l in chunk[1:]))
                if q in joined and q not in rest:
                    return p, line
    return None


def _coerce_arg(value, expected: str, locale: str):
    if expected == "any":
        return value, True
    if isinstance(value, bool):
        return value, expected == "bool"
    if isinstance(value, (int, float)):
        return value, expected in ("number", "money", "percent")
    parsed = parse_value(str(value), locale)
    if expected == "text":
        return str(value), True
    if parsed["type"] == expected or (expected == "number" and parsed["type"] in ("money", "percent")):
        return parsed["value"], True
    return value, False


def run_llm(doc: Document, rule_variables: list[dict], cfg: LLMConfig,
            schema: dict | None = None, images: list | None = None,
            locale: str = "tr") -> dict[str, Any]:
    """Modeli çalıştırır; doğrulanmış ekleri ve reddedilenleri döndürür."""
    schema = schema or {"fields": {}, "actions": {}}
    suspects = [v for v in rule_variables if v.get("needs_review")]
    prompt = build_prompt(doc, schema, rule_variables, suspects, with_images=bool(images))
    reply = chat(cfg, SYSTEM, prompt, images)
    data = parse_json_reply(reply)

    known = {v["name"] for v in rule_variables}
    added, commands, rejected, corrections = [], [], [], []
    can_verify = bool(doc.lines)

    for item in data.get("variables") or []:
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or item.get("name") or "").strip()
        name = to_identifier(str(item.get("name") or label))
        raw = str(item.get("raw", "")).strip()
        quote = str(item.get("quote", "")).strip()
        if not raw:
            rejected.append({"kind": "variable", "name": name, "reason": "ham değer yok"})
            continue
        if name in known:
            continue                                   # kural tabanlı sonuç önceliklidir
        if _norm(raw) not in _norm(quote):
            rejected.append({"kind": "variable", "name": name, "raw": raw, "quote": quote,
                             "reason": "ham değer alıntıda geçmiyor"})
            continue
        hit = _find_quote(doc, quote, item.get("page")) if can_verify else None
        if can_verify and not hit:
            rejected.append({"kind": "variable", "name": name, "raw": raw, "quote": quote,
                             "reason": "alıntı belgede bulunamadı"})
            continue
        parsed = parse_value(raw, locale)
        page = hit[0] if hit else item.get("page")
        source = {"file": doc.file, "page": page, "quote": hit[1].text if hit else quote,
                  "method": "llm", "verified": bool(hit)}
        added.append({"name": name, "label": label or name, "value": parsed["value"],
                      "type": parsed["type"], "unit": parsed.get("unit"), "raw": raw,
                      "needs_review": not bool(hit), "source": source})
        known.add(name)

    actions = schema["actions"]
    for item in data.get("commands") or []:
        if not isinstance(item, dict):
            continue
        action = str(item.get("action", "")).strip()
        quote = str(item.get("quote", "")).strip()
        if action not in actions:
            rejected.append({"kind": "command", "action": action, "quote": quote,
                             "reason": "şemada olmayan eylem" if actions else "şema verilmedi"})
            continue
        spec_args = (actions[action] or {}).get("args") or {}
        args, bad = {}, []
        for arg, val in (item.get("args") or {}).items():
            if arg not in spec_args:
                bad.append(f"tanımsız argüman '{arg}'")
                continue
            t = spec_args[arg] if isinstance(spec_args[arg], str) else spec_args[arg].get("type", "any")
            coerced, ok = _coerce_arg(val, t, locale)
            if not ok:
                bad.append(f"'{arg}' {t} değil: {val!r}")
            args[arg] = coerced
        if bad:
            rejected.append({"kind": "command", "action": action, "quote": quote,
                             "reason": "; ".join(bad)})
            continue
        hit = _find_quote(doc, quote, item.get("page")) if can_verify else None
        if can_verify and not hit:
            rejected.append({"kind": "command", "action": action, "quote": quote,
                             "reason": "alıntı belgede bulunamadı"})
            continue
        commands.append({"action": action, "args": args,
                         "source": {"file": doc.file, "page": hit[0] if hit else item.get("page"),
                                    "quote": hit[1].text if hit else quote,
                                    "method": "llm", "verified": bool(hit)}})

    suspect_names = {s["name"] for s in suspects}
    for item in data.get("corrections") or []:
        if not isinstance(item, dict) or item.get("name") not in suspect_names:
            continue
        sraw = str(item.get("suggested_raw", "")).strip()
        if sraw:
            p = parse_value(sraw, locale)
            corrections.append({"name": item["name"], "suggested_raw": sraw,
                                "suggested_value": p["value"], "reason": item.get("reason", "")})

    return {"variables": added, "commands": commands, "corrections": corrections,
            "rejected": rejected, "model": cfg.describe(),
            "verified_against_text": can_verify}
