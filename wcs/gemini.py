"""Minimal Gemini API client (standard library only).

Uses the generateContent REST endpoint with an API key. The request carries
only the prompt, so it doesn't depend on optional fields that change between
API versions; JSON is asked for in the prompt and parsed by the caller.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")


class GeminiError(RuntimeError):
    pass


def _post(url, headers, body, timeout=180):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"error": {"message": raw[:300].decode("utf-8", "replace")}}


def response_text(data: dict) -> str:
    """Joined text of the first candidate, skipping thought parts."""
    cands = data.get("candidates") or []
    if not cands:
        fb = data.get("promptFeedback") or {}
        raise GeminiError(f"no answer from Gemini (blocked: {fb.get('blockReason', 'unknown')})")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        raise GeminiError(f"empty answer from Gemini (finishReason {cands[0].get('finishReason')})")
    return text


class Gemini:
    def __init__(self, api_key: str, models=None, _post=_post, sleep=time.sleep):
        if not api_key:
            raise GeminiError("no Gemini API key (set GEMINI_API_KEY)")
        self.key = api_key
        self.models = list(models or DEFAULT_MODELS)
        self._post = _post
        self._sleep = sleep
        self.usage = {"input": 0, "output": 0, "calls": 0}
        self.model_used = None

    def ask(self, prompt: str, retries: int = 3) -> str:
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        headers = {"x-goog-api-key": self.key, "Content-Type": "application/json"}
        last = None
        for model in self.models:
            for attempt in range(retries + 1):
                status, data = self._post(URL.format(model=model), headers, body)
                if status == 200:
                    um = data.get("usageMetadata") or {}
                    self.usage["input"] += um.get("promptTokenCount", 0)
                    self.usage["output"] += um.get("candidatesTokenCount", 0) + um.get("thoughtsTokenCount", 0)
                    self.usage["calls"] += 1
                    self.model_used = model
                    return response_text(data)
                msg = (data.get("error") or {}).get("message", str(data))[:300]
                last = f"{model}: HTTP {status}: {msg}"
                if status in (402, 404):
                    break  # model not available / not covered by this tier -> try the next one
                if status in (429, 500, 502, 503, 504) and attempt < retries:
                    self._sleep(5 * (attempt + 1))
                    continue
                if status in (400, 401, 403):
                    hint = ""
                    if status == 403:
                        hint = (" (enable the 'Generative Language API' in the Google Cloud project and allow it"
                                " on the API key)")
                    raise GeminiError(f"Gemini refused the request - {last}{hint}")
                break
        hint = ""
        if last and "HTTP 402" in last:
            hint = (" (the key's project is on prepaid billing with no credits: add credits in AI Studio > Billing,"
                    " or remove billing from that project to use the free tier)")
        raise GeminiError(f"Gemini failed - {last}{hint}")
