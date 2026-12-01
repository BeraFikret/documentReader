"""Dil modeli sağlayıcıları — ek kütüphane gerektirmez (yalnızca urllib).

İki protokol desteklenir; piyasadaki modellerin çoğu bunlardan birini konuşur:

openai     OpenAI "chat completions" uyumlu her servis: OpenAI, Ollama (yerel,
           bedava), LM Studio, vLLM, Groq, OpenRouter, DeepSeek, Mistral, Together,
           Google Gemini'nin OpenAI uyumlu uç noktası... (base_url ile seçilir)
anthropic  Anthropic Messages API (Claude modelleri)

API anahtarı yalnızca ORTAM DEĞİŞKENİNDEN okunur; komut satırı argümanı ya da
dosya olarak alınmaz (kabuk geçmişine ve depoya sızmasın diye). Hata mesajları
anahtarı içermez.
"""

from __future__ import annotations

import base64
import io
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
}
DEFAULT_KEY_ENVS = {
    "openai": ["DOCREADER_API_KEY", "OPENAI_API_KEY"],
    "anthropic": ["DOCREADER_API_KEY", "ANTHROPIC_API_KEY"],
}
ANTHROPIC_VERSION = "2023-06-01"


class LLMError(RuntimeError):
    pass


@dataclass
class LLMConfig:
    provider: str                       # "openai" | "anthropic"
    model: str
    base_url: str | None = None         # boşsa sağlayıcının varsayılanı
    api_key_env: str | None = None      # anahtarın okunacağı ortam değişkeni adı
    timeout: float = 120.0
    max_tokens: int = 4096
    temperature: float = 0.0
    extra_headers: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.provider not in DEFAULT_BASE_URLS:
            raise LLMError(f"Bilinmeyen sağlayıcı: {self.provider!r} "
                           f"(desteklenen: {', '.join(DEFAULT_BASE_URLS)})")
        if not self.model:
            raise LLMError("Model adı gerekli (--llm-model).")

    @property
    def url(self) -> str:
        return (self.base_url or DEFAULT_BASE_URLS[self.provider]).rstrip("/")

    def api_key(self) -> str | None:
        names = [self.api_key_env] if self.api_key_env else DEFAULT_KEY_ENVS[self.provider]
        for name in names:
            value = os.environ.get(name)
            if value:
                return value
        return None

    def describe(self) -> dict:
        """Çıktıya yazılabilecek, anahtar içermeyen özet."""
        return {"provider": self.provider, "model": self.model, "base_url": self.url}


def image_to_base64_png(img) -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def chat(cfg: LLMConfig, system: str, user_text: str, images: list | None = None) -> str:
    """Modele tek bir istek gönderir, düz metin yanıtı döndürür."""
    images = images or []
    if cfg.provider == "anthropic":
        return _anthropic(cfg, system, user_text, images)
    return _openai(cfg, system, user_text, images)


def _post(cfg: LLMConfig, url: str, payload: dict, headers: dict) -> dict:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json",
                                          **headers, **cfg.extra_headers})
    try:
        with urllib.request.urlopen(req, timeout=cfg.timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        raise LLMError(f"{cfg.provider} HTTP {e.code}: {detail}") from None
    except urllib.error.URLError as e:
        raise LLMError(f"{cfg.provider} sunucusuna ulaşılamadı ({cfg.url}): {e.reason}") from None
    except TimeoutError:
        raise LLMError(f"{cfg.provider} {cfg.timeout:.0f} sn içinde yanıt vermedi.") from None
    except json.JSONDecodeError:
        raise LLMError(f"{cfg.provider} JSON olmayan bir yanıt döndürdü.") from None


def _openai(cfg, system, user_text, images) -> str:
    content: list | str = user_text
    if images:
        content = [{"type": "text", "text": user_text}] + [
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{image_to_base64_png(im)}"}}
            for im in images
        ]
    payload = {
        "model": cfg.model,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": content}],
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
    }
    headers = {}
    key = cfg.api_key()
    if key:                                 # Ollama/LM Studio gibi yerel sunucular anahtar istemez
        headers["Authorization"] = f"Bearer {key}"
    data = _post(cfg, f"{cfg.url}/chat/completions", payload, headers)
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise LLMError("openai uyumlu yanıtta 'choices[0].message.content' yok.") from None


def _anthropic(cfg, system, user_text, images) -> str:
    key = cfg.api_key()
    if not key:
        raise LLMError("Anthropic için API anahtarı bulunamadı. Ortam değişkeni ayarlayın: "
                       "export ANTHROPIC_API_KEY=...  (ya da DOCREADER_API_KEY)")
    content = [{"type": "image",
                "source": {"type": "base64", "media_type": "image/png",
                           "data": image_to_base64_png(im)}} for im in images]
    content.append({"type": "text", "text": user_text})
    payload = {
        "model": cfg.model,
        "system": system,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": cfg.max_tokens,
        "temperature": cfg.temperature,
    }
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}
    data = _post(cfg, f"{cfg.url}/messages", payload, headers)
    try:
        return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
    except (KeyError, TypeError):
        raise LLMError("anthropic yanıtında 'content' yok.") from None
