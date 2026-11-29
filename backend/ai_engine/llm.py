"""Cliente de IA: Google Gemini (tem camada gratuita) ou qualquer API compatível com OpenAI
(OpenAI, Groq, OpenRouter, Ollama local em http://localhost:11434/v1 ...)."""
from __future__ import annotations

import json
import re
import time

import httpx

from backend.core.logs import get_logger
from backend.services import settings

log = get_logger("llm")


class LLMUnavailable(RuntimeError):
    pass


def configured() -> bool:
    prov = settings.get("ai_provider")
    if prov == "gemini":
        return bool(settings.get_secret("secret:ai_key"))
    if prov == "openai":
        base = settings.get("ai_base_url") or ""
        return bool(settings.get_secret("secret:ai_key")) or "localhost" in base or "127.0.0.1" in base
    return False


def _extract_json(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=0)
    return json.loads(text[start:])


def chat(prompt: str, system: str = "", json_mode: bool = True, temperature: float = 0.8, retries: int = 3):
    prov = settings.get("ai_provider")
    key = settings.get_secret("secret:ai_key") or ""
    model = settings.get("ai_model") or ""
    if not configured():
        raise LLMUnavailable("Nenhum provedor de IA configurado")
    last = None
    for attempt in range(retries):
        try:
            if prov == "gemini":
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                body = {
                    "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": temperature,
                                         **({"responseMimeType": "application/json"} if json_mode else {})},
                }
                if system:
                    body["systemInstruction"] = {"parts": [{"text": system}]}
                r = httpx.post(url, json=body, headers={"x-goog-api-key": key}, timeout=90)
                if r.status_code == 429 or r.status_code >= 500:
                    raise httpx.HTTPStatusError(r.text[:300], request=r.request, response=r)
                r.raise_for_status()
                text = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
            else:
                base = (settings.get("ai_base_url") or "https://api.openai.com/v1").rstrip("/")
                msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
                body = {"model": model, "messages": msgs, "temperature": temperature}
                if json_mode:
                    body["response_format"] = {"type": "json_object"}
                r = httpx.post(f"{base}/chat/completions", json=body,
                               headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=120)
                if r.status_code == 429 or r.status_code >= 500:
                    raise httpx.HTTPStatusError(r.text[:300], request=r.request, response=r)
                r.raise_for_status()
                text = r.json()["choices"][0]["message"]["content"]
            return _extract_json(text) if json_mode else text
        except (httpx.HTTPError, KeyError, ValueError, IndexError) as e:
            last = e
            log.warning("IA tentativa %s falhou: %s", attempt + 1, str(e)[:200])
            time.sleep(2 * (attempt + 1))
    raise LLMUnavailable(f"Falha na IA: {last}")


def list_models() -> list[str]:
    prov = settings.get("ai_provider")
    key = settings.get_secret("secret:ai_key") or ""
    if prov == "gemini" and key:
        r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": key},
                      params={"pageSize": 200}, timeout=30)
        r.raise_for_status()
        return [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
    if prov == "openai":
        base = (settings.get("ai_base_url") or "").rstrip("/")
        r = httpx.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=30)
        r.raise_for_status()
        return sorted(m["id"] for m in r.json().get("data", []))
    return []
