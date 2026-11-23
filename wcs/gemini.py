"""Minimal Gemini API client (standard library only).

Uses the generateContent REST endpoint with an API key. JSON is asked for in
the prompt and parsed by the caller, so the request needs no schema fields.

Robustness:
  * thinking is set to "low" (faster, cheaper); if the API rejects that field
    the request is repeated without it and the client stops sending it
  * timeouts / network errors are retried once, then the next model is tried
  * 402 (prepaid credits empty) and 404 (model not available) -> next model
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODELS = ("gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")
NETWORK = 599  # pseudo status for timeouts / connection errors
TIMEOUT = 150


class GeminiError(RuntimeError):
    pass


def _post(url, headers, body, timeout=TIMEOUT):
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
    except (TimeoutError, socket.timeout, urllib.error.URLError, ConnectionError) as e:
        return NETWORK, {"error": {"message": f"network error: {type(e).__name__}: {e}"}}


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


def _about_thinking(msg: str) -> bool:
    m = msg.lower()
    return "thinking" in m or "generation_config" in m or "generationconfig" in m or "unknown name" in m


class Gemini:
    def __init__(self, api_key: str, models=None, _post=_post, sleep=time.sleep, log=print, clock=time.monotonic):
        if not api_key:
            raise GeminiError("no Gemini API key (set GEMINI_API_KEY)")
        self.key = api_key
        self.models = list(models or DEFAULT_MODELS)
        self._post = _post
        self._sleep = sleep
        self._log = log
        self._clock = clock
        self.thinking = True
        self.usage = {"input": 0, "output": 0, "calls": 0}
        self.model_used = None

    def _body(self, prompt):
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}]}
        if self.thinking:
            body["generationConfig"] = {"thinkingConfig": {"thinkingLevel": "low"}}
        return body

    def ask(self, prompt: str, retries: int = 3, rounds: int = 3, round_wait: int = 90) -> str:
        """Try each model in turn. If every model is only busy (503/429/timeout), wait and go round
        again (up to `rounds` times) - free-tier demand spikes usually pass within minutes."""
        last = None
        for rnd in range(rounds):
            if rnd:
                wait = round_wait * rnd
                self._log(f"  all Gemini models busy - waiting {wait}s before round {rnd + 1}/{rounds}")
                self._sleep(wait)
            text, last, busy = self._one_round(prompt, retries)
            if text is not None:
                return text
            if not busy:
                break
        hint = ""
        if last and "HTTP 402" in last:
            hint = (" (the key's project is on prepaid billing with no credits: add credits in AI Studio > Billing,"
                    " or remove billing from that project to use the free tier)")
        raise GeminiError(f"Gemini failed - {last}{hint}")

    def _one_round(self, prompt, retries):
        """-> (text or None, last error, True if every failure was a temporary 'busy' one)."""
        headers = {"x-goog-api-key": self.key, "Content-Type": "application/json"}
        last, busy = None, True
        for model in list(self.models):
            attempt = 0
            while True:
                t0 = self._clock()
                status, data = self._post(URL.format(model=model), headers, self._body(prompt))
                secs = self._clock() - t0
                if status == 200:
                    um = data.get("usageMetadata") or {}
                    tin = um.get("promptTokenCount", 0)
                    tout = um.get("candidatesTokenCount", 0) + um.get("thoughtsTokenCount", 0)
                    self.usage["input"] += tin
                    self.usage["output"] += tout
                    self.usage["calls"] += 1
                    self.model_used = model
                    if self.models[0] != model:  # earlier models were busy/slow: start here next time
                        self.models.remove(model)
                        self.models.insert(0, model)
                    self._log(f"  gemini {model}: {secs:.0f}s, {tin} in / {tout} out tokens")
                    return response_text(data), last, busy
                msg = (data.get("error") or {}).get("message", str(data))[:300]
                last = f"{model}: HTTP {status}: {msg}"
                self._log(f"  gemini {model}: HTTP {status} after {secs:.0f}s - {msg[:120]}")
                if status == 400 and self.thinking and _about_thinking(msg):
                    self.thinking = False  # this API version doesn't take the field; resend without it
                    continue
                if status in (402, 404):
                    busy = False
                    break  # not available / not covered by this tier -> next model
                if status == NETWORK:
                    if attempt < 1:
                        attempt += 1
                        continue
                    break  # slow or unreachable twice -> next model
                if status == 429 and "quota" in msg.lower():
                    break  # this model's free quota is used up for today -> next model, no point waiting
                if status in (429, 500, 502, 503, 504):
                    if attempt < retries:
                        attempt += 1
                        self._sleep(5 * attempt)
                        continue
                    break
                if status in (400, 401, 403):
                    hint = ""
                    if status == 403:
                        hint = (" (enable the 'Generative Language API' in the Google Cloud project and allow it"
                                " on the API key)")
                    raise GeminiError(f"Gemini refused the request - {last}{hint}")
                busy = False
                break
        return None, last, busy
