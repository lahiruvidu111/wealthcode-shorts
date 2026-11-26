"""TikTok: send each Short to the creator's TikTok inbox as a draft (Content Posting API, "Upload").

Until TikTok audits the app, anything an app posts directly stays private, so the autopilot uses the
inbox route: the video arrives as a notification in the TikTok app, and you tap it, paste the caption
(shown in the run summary) and Post. Once the audit is approved, set TT_DIRECT=1 to post directly.

Env: TT_CLIENT_KEY, TT_CLIENT_SECRET, TT_REFRESH_TOKEN (valid 365 days; from the "TikTok sign-in" workflow).
Standard library only.
"""
from __future__ import annotations

import json
import os
import secrets
import time
import urllib.parse

from . import youtube

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
API = "https://open.tiktokapis.com/v2"
SCOPES = "user.info.basic,video.upload"
REDIRECT = os.environ.get("TT_REDIRECT", "https://lahiruvidu111.github.io/thewealthcode/callback/")
MIN_CHUNK = 5 * 1024 * 1024
MAX_CHUNK = 64 * 1024 * 1024


class TikTokError(RuntimeError):
    pass


def enabled(env):
    return bool(env.get("TT_CLIENT_KEY") and env.get("TT_CLIENT_SECRET") and env.get("TT_REFRESH_TOKEN"))


def _clean(v):
    return "".join((v or "").split())


def auth_url(client_key, state=None, redirect=REDIRECT, scopes=SCOPES):
    q = urllib.parse.urlencode({"client_key": client_key, "response_type": "code", "scope": scopes,
                                "redirect_uri": redirect, "state": state or secrets.token_urlsafe(12)})
    return f"{AUTH_URL}?{q}"


def _token_call(params, _req):
    status, _, body = _req("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
                           urllib.parse.urlencode(params).encode())
    data = youtube._json(body)
    if status != 200 or not data.get("access_token"):
        msg = data.get("error_description") or data.get("error") or str(data)[:200]
        if "client key does not match" in str(msg).lower():
            msg += (" (the sign-in link and TT_CLIENT_KEY/TT_CLIENT_SECRET must come from the same app"
                    " environment - for the Sandbox the key starts with 'sbaw')")
        elif "code" in str(msg).lower() and "expired" in str(msg).lower():
            msg += " (sign-in codes expire within minutes - open the link again and run straight away)"
        raise TikTokError(f"TikTok token request failed ({status}): {msg}")
    return data


def exchange_pasted(client_key, client_secret, pasted, redirect=REDIRECT, _req=youtube._request):
    """pasted = the full address TikTok redirected to (or just the code). -> token dict."""
    pasted = (pasted or "").strip()
    code = pasted
    if "code=" in pasted or "error=" in pasted:
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(pasted).query)
        if q.get("error"):
            raise TikTokError(f"TikTok returned an error: {q.get('error_description', q['error'])[0]}")
        code = (q.get("code") or [""])[0]  # parse_qs already URL-decodes
    else:
        code = urllib.parse.unquote(code)
    if not code:
        raise TikTokError("no ?code= found in the pasted address")
    return _token_call({"client_key": _clean(client_key), "client_secret": _clean(client_secret), "code": code,
                        "grant_type": "authorization_code", "redirect_uri": redirect}, _req)


def refresh(client_key, client_secret, refresh_token, _req=youtube._request):
    """-> token dict (access_token, refresh_token - which may be a NEW value, open_id, scope)."""
    return _token_call({"client_key": _clean(client_key), "client_secret": _clean(client_secret),
                        "grant_type": "refresh_token", "refresh_token": _clean(refresh_token)}, _req)


def _api(method, path, token, body, _req):
    status, _, raw = _req(method, f"{API}{path}", {"Authorization": f"Bearer {token}",
                                                   "Content-Type": "application/json; charset=UTF-8"},
                          json.dumps(body).encode())
    data = youtube._json(raw)
    err = data.get("error") or {}
    if status != 200 or (err.get("code") not in (None, "", "ok")):
        code = err.get("code")
        hint = {"spam_risk_too_many_pending_share": " (5+ drafts are waiting in your TikTok inbox - post or "
                                                   "delete them)",
                "scope_not_authorized": " (run the TikTok sign-in workflow again)",
                "access_token_invalid": " (the TT_REFRESH_TOKEN secret is no longer valid - sign in again)",
                "unaudited_client_can_only_post_to_private_accounts": " (the app isn't audited yet - use drafts)",
                }.get(code, "")
        raise TikTokError(f"{path} failed ({status}): {code}: {err.get('message', '')}{hint}")
    return data.get("data") or {}


def chunk_plan(size):
    """(chunk_size, total_chunk_count) following TikTok's media transfer rules."""
    if size <= MAX_CHUNK:
        return size, 1  # one chunk (files under 5 MB must be sent whole anyway)
    chunk = 10 * 1024 * 1024
    return chunk, size // chunk  # trailing bytes go into the last chunk (<= 128 MB)


def _put_file(upload_url, blob, chunk, count, _req):
    size = len(blob)
    for i in range(count):
        start = i * chunk
        end = size if i == count - 1 else start + chunk
        part = blob[start:end]
        for attempt in range(3):
            status, _, raw = _req("PUT", upload_url, {"Content-Type": "video/mp4", "Content-Length": str(len(part)),
                                                      "Content-Range": f"bytes {start}-{end - 1}/{size}"}, part)
            if status in (200, 201, 206):
                break
            if status < 500:
                raise TikTokError(f"TikTok upload of bytes {start}-{end - 1} failed ({status}): {raw[:200]!r}")
            time.sleep(5 * (attempt + 1))
        else:
            raise TikTokError(f"TikTok upload kept failing ({status})")


def send_draft(video_path, access_token, _req=youtube._request):
    """Upload to the creator's TikTok inbox. -> publish_id."""
    with open(video_path, "rb") as f:
        blob = f.read()
    chunk, count = chunk_plan(len(blob))
    data = _api("POST", "/post/publish/inbox/video/init/", access_token,
                {"source_info": {"source": "FILE_UPLOAD", "video_size": len(blob), "chunk_size": chunk,
                                 "total_chunk_count": count}}, _req)
    if not data.get("upload_url"):
        raise TikTokError(f"TikTok did not return an upload address: {data}")
    _put_file(data["upload_url"], blob, chunk, count, _req)
    return data.get("publish_id")


def status(publish_id, access_token, _req=youtube._request):
    return _api("POST", "/post/publish/status/fetch/", access_token, {"publish_id": publish_id}, _req)


def caption(meta):
    """Caption to paste in the TikTok app (TikTok drafts can't carry one)."""
    title = (meta.get("title") or "").strip()
    tags = []
    for t in (meta.get("tags") or [])[:4]:
        t = "".join(ch for ch in t if ch.isalnum())
        if t:
            tags.append("#" + t.lower())
    tags += ["#money", "#personalfinance", "#fyp"]
    seen, out = set(), []
    for t in tags:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return f"{title} {' '.join(out[:7])}\nNot financial advice.".strip()


def publish(video_path, meta, env, _req=youtube._request, log=print):
    """Refresh the token and send the draft. -> {"publish_id", "caption", "new_refresh_token"|None}."""
    tok = refresh(env["TT_CLIENT_KEY"], env["TT_CLIENT_SECRET"], env["TT_REFRESH_TOKEN"], _req)
    new_rt = tok.get("refresh_token")
    changed = new_rt if new_rt and new_rt != _clean(env["TT_REFRESH_TOKEN"]) else None
    pid = send_draft(video_path, tok["access_token"], _req)
    return {"publish_id": pid, "caption": caption(meta), "new_refresh_token": changed}

