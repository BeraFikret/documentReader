"""FUNSD üzerinde ölçüm: GERÇEK, gürültülü, taranmış formlar.

FUNSD (Jaume, Ekenel, Thiran; ICDAR-OST 2019): 199 gerçek taranmış form, İngilizce.
Her formda metin parçaları "question" (anahtar), "answer" (değer), "header", "other"
olarak etiketlenmiş ve soru-cevap çiftleri birbirine bağlanmıştır. Bu bağlantılar
doğru cevap (ground truth) olarak kullanılır.

Veri seti bu depoda YOKTUR (lisansı ve dağıtımı bize ait değil). İndir:
    https://guillaumejaume.github.io/FUNSD/  ->  dataset.zip
    unzip dataset.zip -d datasets/funsd      (datasets/ git'e eklenmez)

Kullanım:
    python scripts/benchmarks/funsd.py --data datasets/funsd/dataset
    python scripts/benchmarks/funsd.py --data datasets/funsd/dataset --limit 10 --details

Eşleştirme:
- Anahtar ve değer metinleri sadeleştirilir: küçük harf, baştaki/sondaki noktalama
  ve iki nokta kaldırılır, boşluklar teke indirilir.
- katı:  sadeleştirilmiş anahtar VE değer birebir aynı
- esnek: anahtar ve değer benzerliği >= 0.8 (karakter düzeyinde; küçük OCR
         hatalarını tolere eder)
Her doğru çift en çok bir tahminle eşleşir.

Ölçütler:
- kesinlik (precision): bulunan çiftlerin ne kadarı doğru
- duyarlılık (recall):  doğru çiftlerin ne kadarı bulundu
- F1: ikisinin harmonik ortalaması
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from document_reader import scan  # noqa: E402

FUZZY = 0.8


def norm(text: str) -> str:
    text = str(text).casefold()
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip(" :;.,-_*#|()[]\"'").strip()


def sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def load_truth(annotation: Path) -> list[tuple[str, str]]:
    """FUNSD bağlantılarından (anahtar, değer) çiftleri. Boş metinliler atlanır."""
    form = json.loads(annotation.read_text(encoding="utf-8"))["form"]
    by_id = {e["id"]: e for e in form}
    pairs = set()
    for e in form:
        for a, b in e.get("linking", []):
            ea, eb = by_id.get(a), by_id.get(b)
            if not ea or not eb:
                continue
            if ea["label"] == "question" and eb["label"] == "answer":
                q, ans = ea, eb
            elif ea["label"] == "answer" and eb["label"] == "question":
                q, ans = eb, ea
            else:
                continue
            k, v = norm(q["text"]), norm(ans["text"])
            if k and v:
                pairs.add((q["id"], ans["id"], k, v))
    return [(k, v) for _, _, k, v in sorted(pairs)]


def match(truth: list[tuple[str, str]], pred: list[tuple[str, str]]) -> dict:
    """Açgözlü bire bir eşleştirme; katı ve esnek sayımlar."""
    def count(threshold: float) -> int:
        cands = []
        for i, (tk, tv) in enumerate(truth):
            for j, (pk, pv) in enumerate(pred):
                ks, vs = sim(tk, pk), sim(tv, pv)
                if ks >= threshold and vs >= threshold:
                    cands.append((ks + vs, i, j))
        cands.sort(reverse=True)
        used_t, used_p = set(), set()
        for _, i, j in cands:
            if i not in used_t and j not in used_p:
                used_t.add(i)
                used_p.add(j)
        return len(used_t)

    return {"truth": len(truth), "pred": len(pred), "strict": count(1.0), "fuzzy": count(FUZZY)}


def prf(hit: int, pred: int, truth: int) -> tuple[float, float, float]:
    p = hit / pred if pred else 0.0
    r = hit / truth if truth else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def find_split(data: Path, split: str) -> tuple[Path, Path]:
    for base in (data, data / "dataset"):
        d = base / f"{split}_data"
        if (d / "images").is_dir() and (d / "annotations").is_dir():
            return d / "images", d / "annotations"
    raise SystemExit(f"FUNSD bulunamadı: {data}/{split}_data/images ve annotations olmalı. "
                     "dataset.zip'i açtığın klasörü --data ile ver.")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="FUNSD üzerinde anahtar-değer ölçümü")
    p.add_argument("--data", type=Path, required=True, help="dataset.zip'in açıldığı klasör")
    p.add_argument("--split", choices=["testing", "training"], default="testing")
    p.add_argument("--limit", type=int, help="ilk N belge")
    p.add_argument("--details", action="store_true", help="belge başına sonuç")
    p.add_argument("--examples", type=int, default=0,
                   help="her belge için kaçan/yanlış ilk N çifti göster")
    p.add_argument("--json", type=Path, help="tüm sonuçları JSON olarak kaydet")
    p.add_argument("--locale", default="en")
    p.add_argument("--ocr-lang", default="eng")
    p.add_argument("--llm-provider", choices=["openai", "anthropic"])
    p.add_argument("--llm-model")
    p.add_argument("--llm-base-url")
    args = p.parse_args(argv)

    images, annotations = find_split(args.data, args.split)
    files = sorted(images.glob("*.png"))
    if args.limit:
        files = files[: args.limit]
    opts = {"locale": args.locale, "ocr_lang": args.ocr_lang}
    if args.llm_model:
        from document_reader.llm import LLMConfig

        opts["llm"] = LLMConfig(provider=args.llm_provider or "openai", model=args.llm_model,
                                base_url=args.llm_base_url)

    tot = {"truth": 0, "pred": 0, "strict": 0, "fuzzy": 0}
    rows = []
    started = time.time()
    for n, img in enumerate(files, 1):
        ann = annotations / f"{img.stem}.json"
        if not ann.exists():
            continue
        truth = load_truth(ann)
        ir = scan(img, **opts)
        pred = [(norm(v["label"]), norm(v["raw"])) for v in ir["variables"]]
        pred = [(k, v) for k, v in pred if k and v]
        m = match(truth, pred)
        for k in tot:
            tot[k] += m[k]
        row = {"file": img.name, **m}
        if args.examples:
            row["missed_examples"] = [t for t in truth
                                      if not any(sim(t[0], q[0]) >= FUZZY and sim(t[1], q[1]) >= FUZZY
                                                 for q in pred)][: args.examples]
            row["wrong_examples"] = [q for q in pred
                                     if not any(sim(t[0], q[0]) >= FUZZY and sim(t[1], q[1]) >= FUZZY
                                                for t in truth)][: args.examples]
        rows.append(row)
        if args.details:
            sp, sr, _ = prf(m["fuzzy"], m["pred"], m["truth"])
            print(f"{img.name:24} doğru çift {m['truth']:3}  bulunan {m['pred']:3}  "
                  f"esnek eşleşen {m['fuzzy']:3}  (kesinlik {sp:.0%}, duyarlılık {sr:.0%})")
            for t in row.get("missed_examples", []):
                print(f"      kaçan  {t[0]!r} -> {t[1]!r}")
            for q in row.get("wrong_examples", []):
                print(f"      fazla  {q[0]!r} -> {q[1]!r}")
        else:
            print(f"\r{n}/{len(files)} belge", end="", file=sys.stderr, flush=True)
    print(file=sys.stderr)

    print(f"\nFUNSD {args.split}: {len(rows)} belge, {tot['truth']} doğru anahtar-değer çifti, "
          f"araç {tot['pred']} çift buldu  ({time.time() - started:.0f} sn)")
    for name in ("strict", "fuzzy"):
        pr, rc, f1 = prf(tot[name], tot["pred"], tot["truth"])
        label = "katı " if name == "strict" else "esnek"
        print(f"  {label}: eşleşen {tot[name]:4}  kesinlik {pr:6.1%}  duyarlılık {rc:6.1%}  F1 {f1:6.1%}")
    if args.json:
        args.json.write_text(json.dumps({"split": args.split, "totals": tot, "documents": rows},
                                        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
