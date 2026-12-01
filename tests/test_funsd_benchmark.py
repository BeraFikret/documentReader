"""FUNSD ölçüm betiğinin kendisi için testler (gerçek veri seti gerekmez).

FUNSD biçiminde küçük bir sahte örnek üretilir: bir görüntü + etiket dosyası.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from benchmarks.funsd import load_truth, main, match, norm  # noqa: E402
from document_reader.ingest import ocr_available  # noqa: E402


def _ann(path, entities):
    path.write_text(json.dumps({"form": entities}), encoding="utf-8")


def test_truth_pairs_follow_links_in_either_direction(tmp_path):
    f = tmp_path / "a.json"
    _ann(f, [
        {"id": 0, "label": "question", "text": "DATE:", "linking": [[0, 1]]},
        {"id": 1, "label": "answer", "text": "12/01/98", "linking": [[0, 1]]},
        {"id": 2, "label": "answer", "text": "Smith", "linking": [[3, 2]]},
        {"id": 3, "label": "question", "text": "Name", "linking": [[3, 2]]},
        {"id": 4, "label": "question", "text": "Fax:", "linking": []},          # cevapsız
        {"id": 5, "label": "header", "text": "MEMO", "linking": [[5, 0]]},      # başlık bağlantısı
    ])
    assert load_truth(f) == [("date", "12/01/98"), ("name", "smith")]


def test_norm_and_matching():
    assert norm("  TO:  ") == "to"
    truth = [("date", "12/01/98"), ("to", "john smith")]
    pred = [("date", "12/01/98"), ("to", "jonh smith"), ("extra", "x")]
    m = match(truth, pred)
    assert m == {"truth": 2, "pred": 3, "strict": 1, "fuzzy": 2}


def test_each_truth_pair_matches_at_most_once():
    m = match([("a", "1")], [("a", "1"), ("a", "1")])
    assert m["strict"] == 1 and m["pred"] == 2


@pytest.mark.skipif(not ocr_available("eng"), reason="Tesseract eng yok")
def test_end_to_end_on_tiny_funsd_like_sample(tmp_path, capsys):
    from PIL import Image, ImageDraw, ImageFont

    split = tmp_path / "dataset" / "testing_data"
    (split / "images").mkdir(parents=True)
    (split / "annotations").mkdir()
    img = Image.new("L", (1000, 300), 255)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(ROOT / "assets" / "fonts" / "DejaVuSans.ttf"), 32)
    d.text((40, 40), "DATE: 12/01/98", font=font, fill=0)
    d.text((40, 120), "TO: John Smith", font=font, fill=0)
    img.save(split / "images" / "s1.png")
    _ann(split / "annotations" / "s1.json", [
        {"id": 0, "label": "question", "text": "DATE:", "linking": [[0, 1]]},
        {"id": 1, "label": "answer", "text": "12/01/98", "linking": [[0, 1]]},
        {"id": 2, "label": "question", "text": "TO:", "linking": [[2, 3]]},
        {"id": 3, "label": "answer", "text": "John Smith", "linking": [[2, 3]]},
    ])
    out = tmp_path / "r.json"
    assert main(["--data", str(tmp_path), "--json", str(out)]) == 0
    r = json.loads(out.read_text())
    assert r["totals"]["truth"] == 2
    assert r["totals"]["fuzzy"] == 2
