"""Model katmanı testleri — gerçek bir modele bağlanmaz.

Yerel bir sahte sunucu, OpenAI uyumlu ve Anthropic protokollerini taklit eder;
testler isteğin doğru kurulduğunu ve yanıtın doğru DOĞRULANDIĞINI kontrol eder.
"""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from document_reader import scan  # noqa: E402
from document_reader.__main__ import main  # noqa: E402
from document_reader.llm import LLMConfig, LLMError  # noqa: E402
from document_reader.llm.layer import parse_json_reply  # noqa: E402

SECRET = "sk-test-COK-GIZLI-ANAHTAR-123"


class FakeLLM:
    """Her istekte sıradaki hazır yanıtı döndüren sahte sunucu."""

    def __init__(self):
        self.replies: list[str] = []
        self.requests: list[dict] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append({"path": self.path, "body": body,
                                      "headers": {k.lower(): v for k, v in self.headers.items()}})
                text = fake.replies.pop(0) if fake.replies else "{}"
                if self.path.endswith("/messages"):
                    out = {"content": [{"type": "text", "text": text}]}
                else:
                    out = {"choices": [{"message": {"content": text}}]}
                data = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


@pytest.fixture
def fake():
    f = FakeLLM()
    yield f
    f.close()


def cfg(fake, provider="openai"):
    return LLMConfig(provider=provider, model="sahte-model", base_url=fake.url)


SPEC = ROOT / "data" / "spec.pdf"


# --- değişkenler ------------------------------------------------------------

def test_without_model_nothing_changes():
    ir = scan(SPEC)
    assert "llm" not in ir and ir["commands"] == []
    assert "vida_sayisi" not in ir["values"]


def test_model_adds_verified_variables_from_sentences(fake):
    fake.replies.append(json.dumps({"variables": [
        {"name": "vida_sayisi", "label": "vida", "raw": "4",
         "quote": "Montajda 4 vida ve B etiketi bulunur.", "page": 1},
        {"name": "etiket", "label": "etiket", "raw": "B",
         "quote": "Montajda 4 vida ve B etiketi bulunur.", "page": 1},
    ]}))
    ir = scan(SPEC, llm=cfg(fake), schema=ROOT / "examples" / "schemas" / "montaj_sartnamesi.yaml")

    assert ir["values"]["vida_sayisi"] == 4
    assert ir["values"]["etiket"] == "B"
    v = next(x for x in ir["variables"] if x["name"] == "vida_sayisi")
    assert v["source"] == {"file": "spec.pdf", "page": 1,
                           "quote": "Montajda 4 vida ve B etiketi bulunur.",
                           "method": "llm", "verified": True}
    assert ir["values"]["urun_kodu"] == "DEMO-01"          # kural tabanlı sonuç korunur
    assert ir["llm"]["added"] == ["vida_sayisi", "etiket"]

    prompt = fake.requests[0]["body"]["messages"][1]["content"]
    assert "vida_sayisi" in prompt and "Montajda 4 vida" in prompt   # şema ve metin gönderildi


def test_hallucinated_values_are_rejected(fake):
    fake.replies.append(json.dumps({"variables": [
        {"name": "agirlik", "raw": "2,5 kg", "quote": "Ağırlık: 2,5 kg", "page": 1},
        {"name": "vida_sayisi", "raw": "6", "quote": "Montajda 4 vida ve B etiketi bulunur."},
        {"name": "urun_kodu", "raw": "DEMO-99", "quote": "Ürün kodu: DEMO-99"},
    ]}))
    ir = scan(SPEC, llm=cfg(fake))

    assert "agirlik" not in ir["values"]
    assert "vida_sayisi" not in ir["values"]
    assert ir["values"]["urun_kodu"] == "DEMO-01"
    reasons = {r["name"]: r["reason"] for r in ir["llm"]["rejected"]}
    assert reasons["agirlik"] == "alıntı belgede bulunamadı"
    assert reasons["vida_sayisi"] == "ham değer alıntıda geçmiyor"


def test_quote_spanning_two_lines_points_to_its_first_line(fake, tmp_path):
    doc = tmp_path / "x.txt"
    doc.write_text("Başlık\nMontaj sırasında toplam\naltı vida kullanılır.\nSon satır\n",
                   encoding="utf-8")
    fake.replies.append(json.dumps({"variables": [
        {"name": "vida_sayisi", "raw": "altı",
         "quote": "Montaj sırasında toplam altı vida kullanılır."}]}))
    ir = scan(doc, llm=cfg(fake))
    src = next(v for v in ir["variables"] if v["name"] == "vida_sayisi")["source"]
    assert src["quote"] == "Montaj sırasında toplam"


def test_reply_wrapped_in_code_fence_is_parsed():
    reply = 'Tabii, işte sonuç:\n```json\n{"variables": [], "note": "a } b"}\n```'
    assert parse_json_reply(reply) == {"variables": [], "note": "a } b"}


# --- komutlar ---------------------------------------------------------------

SCRIPT = ("ÇEKİM PLANI\n"
          "3. saniyede ekranda Merhaba yazısını göster.\n"
          "5. saniyede 4 tane kutu oluştur.\n"
          "Sonra 2 saniye bekle.\n")


def test_commands_follow_user_schema_only(fake, tmp_path):
    doc = tmp_path / "plan.txt"
    doc.write_text(SCRIPT, encoding="utf-8")
    fake.replies.append(json.dumps({"commands": [
        {"action": "yazi_goster", "args": {"metin": "Merhaba", "zaman_sn": 3},
         "quote": "3. saniyede ekranda Merhaba yazısını göster."},
        {"action": "olustur", "args": {"nesne": "kutu", "adet": "4", "zaman_sn": 5},
         "quote": "5. saniyede 4 tane kutu oluştur."},
        {"action": "bekle", "args": {"sure_sn": "iki"}, "quote": "Sonra 2 saniye bekle."},
        {"action": "patlat", "args": {}, "quote": "5. saniyede 4 tane kutu oluştur."},
        {"action": "sil", "args": {"nesne": "kutu", "zaman_sn": 9}, "quote": "9. saniyede kutuyu sil."},
    ]}))
    ir = scan(doc, llm=cfg(fake), schema=ROOT / "examples" / "schemas" / "zaman_cizelgesi.yaml")

    assert [c["action"] for c in ir["commands"]] == ["yazi_goster", "olustur"]
    assert ir["commands"][1]["args"] == {"nesne": "kutu", "adet": 4, "zaman_sn": 5}
    assert ir["commands"][1]["source"]["verified"] is True
    reasons = {r["action"]: r["reason"] for r in ir["llm"]["rejected"]}
    assert "number değil" in reasons["bekle"]
    assert reasons["patlat"] == "şemada olmayan eylem"
    assert reasons["sil"] == "alıntı belgede bulunamadı"


def test_commands_without_schema_are_rejected(fake, tmp_path):
    doc = tmp_path / "plan.txt"
    doc.write_text(SCRIPT, encoding="utf-8")
    fake.replies.append(json.dumps({"commands": [
        {"action": "olustur", "args": {}, "quote": "5. saniyede 4 tane kutu oluştur."}]}))
    ir = scan(doc, llm=cfg(fake))
    assert ir["commands"] == []
    assert ir["llm"]["rejected"][0]["reason"] == "şema verilmedi"


# --- OCR düzeltme önerisi ---------------------------------------------------

def test_corrections_are_suggestions_not_overwrites(fake, tmp_path, monkeypatch):
    doc = tmp_path / "x.txt"
    doc.write_text("Gönderici: Mert Aydin\n", encoding="utf-8")
    # OCR'dan gelmiş gibi işaretli bir değişken üret
    import importlib
    scan_mod = importlib.import_module("document_reader.scan")
    orig = scan_mod.discover

    def flagged(*a, **k):
        r = orig(*a, **k)
        for v in r.variables:
            v.needs_review = True
        return r

    monkeypatch.setattr(scan_mod, "discover", flagged)
    fake.replies.append(json.dumps({"corrections": [
        {"name": "gonderici", "suggested_raw": "Mert Aydın", "reason": "Türkçe soyadı"},
        {"name": "baska", "suggested_raw": "x"}]}))
    ir = scan(doc, llm=cfg(fake))

    v = ir["variables"][0]
    assert v["value"] == "Mert Aydin"                     # değer değişmedi
    assert v["needs_review"] is True
    assert v["suggestion"]["suggested_value"] == "Mert Aydın"
    assert "suggestion" not in json.dumps(ir["llm"])        # şüpheli olmayan ada öneri eklenmez


# --- sağlayıcılar, anahtar güvenliği, görüntü --------------------------------

def test_anthropic_protocol_and_key_from_env(fake, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", SECRET)
    fake.replies.append('{"variables": []}')
    ir = scan(SPEC, llm=cfg(fake, "anthropic"))
    req = fake.requests[0]
    assert req["path"] == "/v1/messages"
    assert req["headers"]["x-api-key"] == SECRET
    assert req["headers"]["anthropic-version"]
    assert SECRET not in json.dumps(ir)                   # anahtar çıktıya sızmaz


def test_anthropic_without_key_gives_clear_error(fake, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "DOCREADER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        scan(SPEC, llm=cfg(fake, "anthropic"))


def test_openai_key_is_sent_as_bearer_and_optional(fake, monkeypatch):
    for k in ("OPENAI_API_KEY", "DOCREADER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    fake.replies.append("{}")
    scan(SPEC, llm=cfg(fake))                              # yerel sunucular anahtarsız çalışır
    assert "authorization" not in fake.requests[0]["headers"]
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    fake.replies.append("{}")
    scan(SPEC, llm=cfg(fake))
    assert fake.requests[1]["headers"]["authorization"] == f"Bearer {SECRET}"


def test_vision_mode_sends_page_image(fake):
    fake.replies.append("{}")
    scan(ROOT / "data" / "muhasebe.pdf", llm=cfg(fake), llm_mode="vision")
    content = fake.requests[0]["body"]["messages"][1]["content"]
    kinds = [c["type"] for c in content]
    assert kinds[0] == "text" and "image_url" in kinds
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_unreachable_server_gives_clear_error():
    bad = LLMConfig(provider="openai", model="m", base_url="http://127.0.0.1:9/v1", timeout=3)
    with pytest.raises(LLMError, match="ulaşılamadı"):
        scan(SPEC, llm=bad)


# --- komut satırı -----------------------------------------------------------

def test_cli_schema_requires_model(capsys):
    assert main(["scan", str(SPEC), "--schema", "x.yaml"]) == 5


def test_cli_with_model(fake, capsys, monkeypatch):
    monkeypatch.setenv("DOCREADER_API_KEY", SECRET)
    fake.replies.append(json.dumps({"variables": [
        {"name": "vida_sayisi", "raw": "4", "quote": "Montajda 4 vida ve B etiketi bulunur."}]}))
    code = main(["scan", str(SPEC), "--llm-provider", "openai", "--llm-model", "sahte",
                 "--llm-base-url", fake.url])
    out, err = capsys.readouterr()
    assert code == 0
    assert json.loads(out)["values"]["vida_sayisi"] == 4
    assert "1 değişken eklendi" in err
    assert SECRET not in out + err
