"""testset/ üzerinde ayarsız taramayı ölçer.

Her beklenen değişken için:
  doğru  : aynı adla bulundu ve değeri aynı
  yanlış : aynı adla bulundu ama değeri farklı
  kaçan  : bulunamadı
Ayrıca:
  fazla  : beklenenler dışında bulunan değişkenler (her zaman hata değildir;
           ör. tablo satırları ya da belgede gerçekten olan ama listelenmemiş bilgiler)
  işaret : needs_review işaretinin yanlış değerleri yakalayıp yakalamadığı

Bu sonuçlar YALNIZCA bu sentetik set içindir; gerçek belgelerdeki doğruluğu göstermez.

Kullanım:
  python scripts/evaluate.py              # tablo
  python scripts/evaluate.py --llm-model qwen2.5:7b --llm-base-url http://localhost:11434/v1
  python scripts/evaluate.py --details    # her yanlış/kaçan değişkeni de göster
  python scripts/evaluate.py --json out.json
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from document_reader import scan  # noqa: E402
from document_reader.ingest import OcrUnavailable  # noqa: E402


def same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    return a == b


def evaluate(testset: Path, **scan_options) -> dict:
    truth = json.loads((testset / "truth.json").read_text(encoding="utf-8"))
    report = {"documents": [], "totals": {}}
    totals = dict(expected=0, correct=0, wrong=0, missed=0, extra=0,
                  wrong_flagged=0, correct_flagged=0)
    for doc in truth["documents"]:
        try:
            ir = scan(testset / doc["file"], **{**scan_options, **doc.get("options", {})})
        except OcrUnavailable as e:
            report["documents"].append({"file": doc["file"], "skipped": str(e)})
            continue
        found = {v["name"]: v for v in ir["variables"]}
        row = dict(file=doc["file"], method=",".join(sorted(set(ir["document"]["methods"].values()))),
                   expected=len(doc["expected"]), correct=0, wrong=0, missed=0,
                   extra=len(set(found) - set(doc["expected"])),
                   wrong_flagged=0, correct_flagged=0, details=[])
        for name, want in doc["expected"].items():
            if name not in found:
                row["missed"] += 1
                row["details"].append({"name": name, "status": "kaçan", "expected": want})
                continue
            got = found[name]
            if same(got["value"], want):
                row["correct"] += 1
                row["correct_flagged"] += got["needs_review"]
            else:
                row["wrong"] += 1
                row["wrong_flagged"] += got["needs_review"]
                row["details"].append({"name": name, "status": "yanlış", "expected": want,
                                       "got": got["value"], "raw": got["raw"],
                                       "flagged": got["needs_review"]})
        row["extra_names"] = sorted(set(found) - set(doc["expected"]))
        for k in totals:
            totals[k] += row[k]
        report["documents"].append(row)
    report["totals"] = totals
    return report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--testset", type=Path, default=ROOT / "testset" / "holdout",
                   help="testset/holdout (varsayılan, tarafsız) ya da testset/dev")
    p.add_argument("--details", action="store_true")
    p.add_argument("--json", type=Path)
    p.add_argument("--ocr-psm", type=int, help="Tesseract sayfa düzeni kipini değiştirerek ölç")
    p.add_argument("--llm-provider", choices=["openai", "anthropic"])
    p.add_argument("--llm-model")
    p.add_argument("--llm-base-url")
    p.add_argument("--llm-mode", choices=["text", "vision"], default="text")
    args = p.parse_args(argv)

    opts = {"ocr_psm": args.ocr_psm} if args.ocr_psm is not None else {}
    if args.llm_model:
        from document_reader.llm import LLMConfig

        opts["llm"] = LLMConfig(provider=args.llm_provider or "openai", model=args.llm_model,
                                base_url=args.llm_base_url)
        opts["llm_mode"] = args.llm_mode
    r = evaluate(args.testset, **opts)
    head = f"{'Belge':28} {'okuma':6} {'beklenen':>8} {'doğru':>6} {'yanlış':>7} {'kaçan':>6} {'fazla':>6}"
    print(head)
    print("-" * len(head))
    for d in r["documents"]:
        if "skipped" in d:
            print(f"{d['file']:28} atlandı: {d['skipped']}")
            continue
        print(f"{d['file']:28} {d['method']:6} {d['expected']:>8} {d['correct']:>6} "
              f"{d['wrong']:>7} {d['missed']:>6} {d['extra']:>6}")
        if args.details:
            for x in d["details"]:
                if x["status"] == "kaçan":
                    print(f"    kaçan  {x['name']}: beklenen {x['expected']!r}")
                else:
                    flag = " [işaretli]" if x["flagged"] else ""
                    print(f"    yanlış {x['name']}: beklenen {x['expected']!r}, "
                          f"okunan {x['got']!r} (ham: {x['raw']!r}){flag}")
            if d["extra_names"]:
                print(f"    fazla  {', '.join(d['extra_names'])}")
    t = r["totals"]
    print("-" * len(head))
    print(f"{'TOPLAM':28} {'':6} {t['expected']:>8} {t['correct']:>6} {t['wrong']:>7} "
          f"{t['missed']:>6} {t['extra']:>6}")
    if t["expected"]:
        print(f"\nDoğru oranı: {t['correct']}/{t['expected']} = {t['correct'] / t['expected']:.1%}"
              "  (yalnızca bu sentetik set için)")
        if t["wrong"]:
            print(f"Yanlış değerlerden işaretlenen: {t['wrong_flagged']}/{t['wrong']}")
        print(f"Doğru olduğu halde işaretlenen: {t['correct_flagged']}/{t['correct']}")
    if args.json:
        args.json.write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
