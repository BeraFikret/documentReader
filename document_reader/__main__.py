"""Komut satırı.

  python -m document_reader scan BELGE [--template ŞABLON] [--format json|env] [--out DOSYA]
      Ayar dosyası olmadan belgedeki değişkenleri bulur (taranmış PDF/resimde OCR).

  python -m document_reader extract [--config config.yaml] [--source ad=yol] [--out DOSYA]
      Ayar dosyasında tanımlı alanları arar (hedefli, kalıp tabanlı mod).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import ConfigError
from .engine import read_documents
from .ingest import OcrUnavailable
from .scan import render_template, scan, to_env

ROOT = Path(__file__).resolve().parent.parent


def _shown(path: Path) -> Path:
    try:
        return path.resolve().relative_to(Path.cwd().resolve())
    except ValueError:
        return path


def _write(text: str, out: Path | None) -> None:
    if out is None:
        sys.stdout.write(text)
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    print(f"\nYazıldı: {_shown(out)}", file=sys.stderr)


def _cmd_scan(args) -> int:
    llm = None
    if args.llm_provider or args.llm_model:
        from .llm import LLMConfig, LLMError

        try:
            llm = LLMConfig(provider=args.llm_provider or "openai", model=args.llm_model or "",
                            base_url=args.llm_base_url, api_key_env=args.llm_key_env,
                            timeout=args.llm_timeout)
        except LLMError as e:
            print(f"Model ayarı hatası: {e}", file=sys.stderr)
            return 5
    elif args.schema or args.llm_mode == "vision":
        print("Hata: --schema ve --llm-mode vision bir model gerektirir (--llm-model).",
              file=sys.stderr)
        return 5
    try:
        ir = scan(args.document, locale=args.locale, ocr_lang=args.ocr_lang,
                  force_ocr=args.force_ocr, review_below=args.review_below,
                  llm=llm, schema=args.schema, llm_mode=args.llm_mode)
    except FileNotFoundError as e:
        print(f"Hata: dosya bulunamadı: {e}", file=sys.stderr)
        return 1
    except OcrUnavailable as e:
        print(f"Hata: {e}", file=sys.stderr)
        return 3
    except Exception as e:
        from .llm import LLMError

        if isinstance(e, (LLMError, ValueError)):
            print(f"Model hatası: {e}", file=sys.stderr)
            return 5
        raise

    if args.template:
        try:
            text = render_template(ir, args.template)
        except Exception as e:  # şablon kullanıcı dosyasıdır; hatası açıkça gösterilir
            print(f"Şablon hatası ({args.template}): {type(e).__name__}: {e}", file=sys.stderr)
            return 4
    elif args.format == "env":
        text = to_env(ir)
    else:
        text = json.dumps(ir, ensure_ascii=False, indent=2) + "\n"
    _write(text, args.out)

    methods = set(ir["document"]["methods"].values())
    print(f"Bulunan değişken: {len(ir['variables'])}, tablo: {len(ir['tables'])}, "
          f"okuma: {', '.join(sorted(methods))}", file=sys.stderr)
    if ir["needs_review"]:
        print(f"Kontrol edilmeli: {', '.join(ir['needs_review'])}", file=sys.stderr)
    if "llm" in ir:
        m = ir["llm"]
        print(f"Model ({m['model']['provider']}/{m['model']['model']}, {m['mode']}): "
              f"{len(m['added'])} değişken eklendi, {len(ir['commands'])} komut, "
              f"{len(m['rejected'])} sonuç doğrulanamadığı için reddedildi", file=sys.stderr)
        if not m["verified_against_text"]:
            print("Uyarı: belgenin metni okunamadığı için model sonuçları doğrulanamadı.",
                  file=sys.stderr)
    return 0


def _cmd_extract(args) -> int:
    try:
        result = read_documents(args.config, overrides=dict(args.source))
    except (ConfigError, KeyError) as e:
        print(f"Ayar hatası: {e}", file=sys.stderr)
        return 2
    _write(json.dumps(result, ensure_ascii=False, indent=2) + "\n", args.out)
    for w in result["warnings"]:
        print(f"Uyarı: {w}", file=sys.stderr)
    if result["missing"]:
        print(f"Uyarı: bulunamayan alanlar null bırakıldı: {', '.join(result['missing'])}",
              file=sys.stderr)
    return 0


def _override(text: str) -> tuple[str, str]:
    if "=" not in text:
        raise argparse.ArgumentTypeError("--source biçimi: ad=dosya/yolu")
    name, path = text.split("=", 1)
    return name.strip(), path.strip()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="document_reader",
                                description="Belgelerden değişkenleri kaynağıyla birlikte çıkarır.")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("scan", help="Ayarsız: belgedeki değişkenleri kendiliğinden bul")
    s.add_argument("document", type=Path, help="PDF, resim (png/jpg/tif), TXT ya da CSV")
    s.add_argument("--out", type=Path, help="Çıktı dosyası (verilmezse yalnızca ekrana)")
    s.add_argument("--format", choices=["json", "env"], default="json")
    s.add_argument("--template", type=Path, help="Jinja2 şablonu; çıktıyı bu biçime döker")
    s.add_argument("--locale", choices=["tr", "en"], default="tr",
                   help="Sayı biçimi: tr = 12.500,75  en = 12,500.75")
    s.add_argument("--ocr-lang", default="tur+eng", help="Tesseract dil(ler)i")
    s.add_argument("--force-ocr", action="store_true",
                   help="Metin katmanı olsa bile OCR kullan")
    s.add_argument("--review-below", type=float, default=0.85, metavar="0-1",
                   help="OCR güveni bunun altındaki değerleri 'needs_review' işaretle")
    g = s.add_argument_group(
        "isteğe bağlı dil modeli",
        "Kendi modelini bağla. Anahtar yalnızca ortam değişkeninden okunur: "
        "DOCREADER_API_KEY, OPENAI_API_KEY ya da ANTHROPIC_API_KEY (ya da --llm-key-env).")
    g.add_argument("--llm-provider", choices=["openai", "anthropic"],
                   help="openai = OpenAI uyumlu her servis (Ollama, Gemini, Groq...); "
                        "anthropic = Claude")
    g.add_argument("--llm-model", help="Model adı, ör. gpt-4o-mini, qwen2.5:7b, claude-...")
    g.add_argument("--llm-base-url", help="Sunucu adresi, ör. http://localhost:11434/v1 (Ollama)")
    g.add_argument("--llm-key-env", metavar="DEĞİŞKEN", help="Anahtarın okunacağı ortam değişkeni")
    g.add_argument("--llm-mode", choices=["text", "vision"], default="text",
                   help="vision: sayfa görüntülerini de gönder (görüntü destekli model gerekir)")
    g.add_argument("--llm-timeout", type=float, default=120.0)
    g.add_argument("--schema", type=Path,
                   help="Aranacak alanlar ve izin verilen eylemler (YAML/JSON)")
    s.set_defaults(func=_cmd_scan)

    e = sub.add_parser("extract", help="Ayar dosyasındaki alanları ara")
    e.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    e.add_argument("--source", type=_override, action="append", default=[], metavar="AD=YOL")
    e.add_argument("--out", type=Path, default=ROOT / "output" / "result.json")
    e.set_defaults(func=_cmd_extract)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
