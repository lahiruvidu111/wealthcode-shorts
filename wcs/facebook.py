"""Facebook Page Reels: upload + schedule (Graph API, standard library only).

Flow (Meta "Reels Publishing API"):
  1. POST /{page-id}/video_reels  upload_phase=start           -> video_id
  2. POST rupload.facebook.com/video-upload/{ver}/{video_id}  (the mp4 bytes)
  3. POST /{page-id}/video_reels  upload_phase=finish, video_state=SCHEDULED + scheduled_publish_time
     (or PUBLISHED / DRAFT)

Env: FB_PAGE_ID, FB_PAGE_TOKEN (a never-expiring Page access token with pages_manage_posts).
Reels must be 3-90 s, 9:16, 24-60 fps, AAC 48 kHz stereo - the renderer already produces that.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import time
import urllib.parse

from . import youtube

VERSION = os.environ.get("FB_GRAPH_VERSION", "v27.0")
GRAPH = "https://graph.facebook.com"
RUPLOAD = "https://rupload.facebook.com/video-upload"
DISCLAIMER = "Not financial advice. For educational purposes only."


class FacebookError(RuntimeError):
    pass


def _err(data):
    e = (data or {}).get("error") or {}
    msg = e.get("message") or str(data)[:200]
    code = e.get("code")
    hint = ""
    if code == 190:
        hint = " (the FB_PAGE_TOKEN secret is invalid or expired - make a new Page token)"
    elif code in (10, 200):
        hint = " (the token is missing the pages_manage_posts permission for this Page)"
    elif code == 613:
        hint = " (Facebook limit: 30 Reels per 24 hours)"
    return f"{msg} [code {code}]{hint}"


def caption(meta):
    text = (meta.get("fb_caption") or meta.get("description") or meta.get("title") or "").strip()
    disclaimer = meta.get("fb_disclaimer", DISCLAIMER)  # extra Pages set their own ("" = none)
    if disclaimer and disclaimer.lower() not in text.lower() and "not financial advice" not in text.lower():
        text = (text + "\n\n" + disclaimer).strip()
    return text[:2200]


def fb_title(meta):
    """The Reel title without YouTube's hashtags (#shorts etc. make a Reel look reposted from YouTube)."""
    t = re.sub(r"(^|\s)#\w+", " ", meta.get("fb_title") or meta.get("title") or "")
    return " ".join(t.split()).strip(" -|:")[:255]


def publish_reel(video_path, meta, page_id, token, publish_at=None, draft=False, _req=None, sleep=time.sleep):
    """Upload the Reel and schedule it (publish_at = 'YYYY-MM-DDTHH:MM:SSZ'), publish now, or keep as draft.
    Returns {"video_id", "state", "publish_time"}."""
    _req = _req or youtube._request
    if not (page_id and token):
        raise FacebookError("FB_PAGE_ID / FB_PAGE_TOKEN are not set")
    base = f"{GRAPH}/{VERSION}/{page_id}/video_reels"
    form = {"Content-Type": "application/x-www-form-urlencoded"}

    # 1. start
    status, _, body = _req("POST", base, form, urllib.parse.urlencode(
        {"upload_phase": "start", "access_token": token}).encode())
    data = youtube._json(body)
    if status != 200 or not data.get("video_id"):
        raise FacebookError(f"could not start the Reel upload: {_err(data)}")
    vid = data["video_id"]

    # 2. upload the bytes
    with open(video_path, "rb") as f:
        blob = f.read()
    status, _, body = _req("POST", f"{RUPLOAD}/{VERSION}/{vid}",
                           {"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(blob)),
                            "Content-Type": "application/octet-stream"}, blob)
    data = youtube._json(body)
    if status != 200 or not data.get("success"):
        raise FacebookError(f"video upload failed: {_err(data)}")

    # 3. finish
    params = {"upload_phase": "finish", "video_id": vid, "access_token": token,
              "description": caption(meta), "title": fb_title(meta),
              "is_ai_generated": "true"}
    if draft:
        params["video_state"] = "DRAFT"
        when = None
    elif publish_at:
        when = int(dt.datetime.fromisoformat(publish_at.replace("Z", "+00:00")).timestamp())
        params.update(video_state="SCHEDULED", scheduled_publish_time=str(when))
    else:
        params["video_state"] = "PUBLISHED"
        when = None
    data = {}
    for attempt in range(3):  # finish can briefly fail while Facebook is still receiving the file
        status, _, body = _req("POST", base, form, urllib.parse.urlencode(params).encode())
        data = youtube._json(body)
        if status == 200 and data.get("success"):
            break
        sleep(10 * (attempt + 1))
    else:
        raise FacebookError(f"could not publish/schedule the Reel: {_err(data)}")
    return {"video_id": vid, "state": params["video_state"], "publish_time": when}


def reel_status(video_id, token, _req=None):
    _req = _req or youtube._request
    q = urllib.parse.urlencode({"fields": "status", "access_token": token})
    status, _, body = _req("GET", f"{GRAPH}/{VERSION}/{video_id}?{q}", {})
    return youtube._json(body).get("status") or {}


def check_published(history, page_token_, now, _req=None, log=print, days=3, grace_min=20):
    """Look up the Reels that should have gone live in the last few days and record whether Facebook really
    published them (scheduled Reels can fail at publish time without telling anyone). Returns the failed ones."""
    failed = []
    for h in history:
        vid, pub = h.get("fb_video_id"), h.get("publish_at")
        if not vid or not pub or h.get("fb_status") in ("published", "failed") or h.get("fb_state") == "DRAFT":
            continue
        try:
            when = dt.datetime.fromisoformat(pub.replace("Z", "+00:00"))
        except ValueError:
            continue
        age = (now - when).total_seconds()
        if age < grace_min * 60 or age > days * 86400:
            continue
        try:
            st = reel_status(vid, page_token_, _req)
        except Exception as e:  # noqa: BLE001 - a status check must never break the run
            log(f"Facebook status check for {vid} failed: {e}")
            continue
        phase = (st.get("publishing_phase") or {}).get("status", "")
        if phase == "complete":
            h["fb_status"] = "published"
        elif phase == "error" or st.get("video_status") == "error":
            h["fb_status"] = "failed"
            failed.append(h)
            log(f"Facebook Reel {vid} ('{h.get('title', '')}') FAILED to publish")
    return failed


def check_page(page_id, token, _req=None):
    """Who is this token for? -> page name (raises if the token can't act for the Page)."""
    _req = _req or youtube._request
    q = urllib.parse.urlencode({"fields": "id,name", "access_token": token})
    status, _, body = _req("GET", f"{GRAPH}/{VERSION}/{page_id}?{q}", {})
    data = youtube._json(body)
    if status != 200 or str(data.get("id")) != str(page_id):
        raise FacebookError(f"FB_PAGE_TOKEN can't access page {page_id}: {_err(data)}")
    return data.get("name")


def page_token(page_id, token, _req=None):
    """Return a Page access token for page_id.

    FB_PAGE_TOKEN may be a Page token, or a (never-expiring) Business Manager *system user* token -
    then the Page token is fetched from it on every run, so nothing ever needs renewing."""
    _req = _req or youtube._request
    q = urllib.parse.urlencode({"fields": "access_token", "access_token": token})
    status, _, body = _req("GET", f"{GRAPH}/{VERSION}/{page_id}?{q}", {})
    data = youtube._json(body)
    if status == 200 and data.get("access_token"):
        return data["access_token"]
    if status == 200:
        return token  # already a Page token (the field isn't returned for those)
    raise FacebookError(f"FB_PAGE_TOKEN can't access page {page_id}: {_err(data)}")


def switched_on(env):
    """Master switch: Facebook is OFF unless FB_ENABLED=1 (paused 20 Dec 2026)."""
    return str(env.get("FB_ENABLED", "")).strip() == "1"


def enabled(env):
    return switched_on(env) and bool(env.get("FB_PAGE_ID") and env.get("FB_PAGE_TOKEN"))


def env_creds(env):
    return "".join(env["FB_PAGE_ID"].split()), "".join(env["FB_PAGE_TOKEN"].split())



def publish_video(video_path, title, description, page_id, token, publish_at=None, _req=None):
    """Regular (long) Page video, scheduled like the Reels. Multipart upload to graph-video."""
    import uuid
    _req = _req or youtube._request
    fields = {"title": title[:255], "description": description[:5000], "access_token": token}
    if publish_at:
        when = int(dt.datetime.fromisoformat(publish_at.replace("Z", "+00:00")).timestamp())
        fields.update(published="false", scheduled_publish_time=str(when))
    boundary = "wcs" + uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    with open(video_path, "rb") as f:
        blob = f.read()
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"source\"; filename=\"video.mp4\"\r\n"
                 f"Content-Type: video/mp4\r\n\r\n".encode() + blob + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    status, _, raw = _req("POST", f"https://graph-video.facebook.com/{VERSION}/{page_id}/videos",
                          {"Content-Type": f"multipart/form-data; boundary={boundary}"}, body)
    data = youtube._json(raw)
    if status != 200 or not data.get("id"):
        raise FacebookError(f"Page video upload failed: {_err(data)}")
    return data["id"]
