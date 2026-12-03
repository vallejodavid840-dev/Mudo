"""Cliente LLM mínimo (API Messages de Anthropic, stdlib). La clave sólo viene del entorno.
Soporta texto + imágenes (inspección multimodal). Sin clave -> LLMUnavailable (nunca simula)."""
from __future__ import annotations
import base64, json, re, time, urllib.error, urllib.request
from pathlib import Path


class LLMUnavailable(Exception):
    pass


def extract_json(text: str):
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("sin JSON en la respuesta")
    dec = json.JSONDecoder()
    obj, _ = dec.raw_decode(text[start:])
    return obj


class LLM:
    def __init__(self, settings):
        self.s = settings

    @property
    def configured(self) -> bool:
        return bool(self.s.anthropic_api_key)

    def complete(self, system: str, user: str, images: list[Path] | None = None, max_tokens=8000) -> str:
        if not self.configured:
            raise LLMUnavailable("ANTHROPIC_API_KEY no está definida en el entorno")
        content: list = []
        for p in images or []:
            mt = "image/png" if str(p).lower().endswith("png") else "image/jpeg"
            content.append({"type": "image", "source": {"type": "base64", "media_type": mt,
                                                       "data": base64.b64encode(Path(p).read_bytes()).decode()}})
        content.append({"type": "text", "text": user})
        body = json.dumps({"model": self.s.llm_model, "max_tokens": max_tokens, "system": system,
                           "messages": [{"role": "user", "content": content}]}).encode()
        req = urllib.request.Request(self.s.llm_base_url.rstrip("/") + "/v1/messages", body, {
            "content-type": "application/json", "x-api-key": self.s.anthropic_api_key,
            "anthropic-version": "2023-06-01"})
        last = None
        for i in range(4):
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    data = json.loads(r.read())
                return "".join(b.get("text", "") for b in data["content"])
            except urllib.error.HTTPError as e:
                last = f"HTTP {e.code}: {e.read()[:300]!r}"
                if e.code not in (429, 500, 502, 503, 529):
                    break
            except urllib.error.URLError as e:
                last = str(e)
            time.sleep(2 ** i)
        raise RuntimeError(f"LLM falló: {last}")

    def json(self, system: str, user: str, images=None, max_tokens=8000, tries=3):
        err = ""
        for _ in range(tries):
            txt = self.complete(system, user + (f"\n\nTu respuesta anterior no fue JSON válido ({err}). Responde SOLO JSON." if err else ""),
                                images, max_tokens)
            try:
                return extract_json(txt)
            except Exception as e:
                err = str(e)
        raise RuntimeError(f"El LLM no devolvió JSON válido tras {tries} intentos")
