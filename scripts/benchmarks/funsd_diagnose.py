"""FUNSD teşhisi: doğru çiftler sayfada nasıl dizilmiş, OCR değerleri okuyabiliyor mu?

Aracın neden kaçırdığını anlamak için: değer anahtarın sağında mı altında mı,
ve değerin metni OCR çıktısında hiç geçiyor mu (geçmiyorsa hiçbir eşleştirme
kuralı onu bulamaz).

Kullanım: python scripts/benchmarks/funsd_diagnose.py datasets/funsd/dataset [testing|training]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from benchmarks.funsd import norm, sim  # noqa: E402
from document_reader.ingest import load  # noqa: E402

data = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "datasets" / "funsd" / "dataset"
split = sys.argv[2] if len(sys.argv) > 2 else "testing"
base = data / f"{split}_data"
layout = {"aynı satır, sağda": 0, "altında": 0, "diğer": 0}
ocr_has_value = ocr_total = 0
empty_or_check = 0
lens = []
for ann in sorted((base / "annotations").glob("*.json")):
    form = json.loads(ann.read_text())["form"]
    by = {e["id"]: e for e in form}
    lines = [norm(l.text) for l in load(base / "images" / f"{ann.stem}.png", ocr_lang="eng").lines]
    alltext = " ".join(lines)
    seen = set()
    for e in form:
        for a, b in e["linking"]:
            q, ans = by.get(a), by.get(b)
            if not q or not ans: continue
            if q["label"] == "answer": q, ans = ans, q
            if q["label"] != "question" or ans["label"] != "answer": continue
            if (q["id"], ans["id"]) in seen: continue
            seen.add((q["id"], ans["id"]))
            if not norm(q["text"]) or not norm(ans["text"]): continue
            qb, ab = q["box"], ans["box"]
            qcy, acy = (qb[1] + qb[3]) / 2, (ab[1] + ab[3]) / 2
            qh = max(qb[3] - qb[1], 1)
            if abs(qcy - acy) <= qh * 0.6 and ab[0] >= qb[2] - 5: layout["aynı satır, sağda"] += 1
            elif ab[1] >= qb[3] - 5: layout["altında"] += 1
            else: layout["diğer"] += 1
            ocr_total += 1
            v = norm(ans["text"])
            ocr_has_value += (v in alltext) or any(sim(v, l) >= .8 for l in lines)
            lens.append(len(v.split()))
tot = sum(layout.values())
print(f"{split}: {tot} doğru çift")
for k, v in layout.items(): print(f"  değer {k:18}: {v:4} ({v/tot:.0%})")
print(f"  değer metni OCR çıktısında (birebir ya da >=0.8 benzer) var: {ocr_has_value}/{ocr_total} ({ocr_has_value/ocr_total:.0%})")
lens.sort(); print(f"  değer uzunluğu (kelime) ortanca: {lens[len(lens)//2]}, 5+ kelime: {sum(l>=5 for l in lens)/len(lens):.0%}")
