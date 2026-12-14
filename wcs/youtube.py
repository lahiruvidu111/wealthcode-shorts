"""YouTube: one-time sign-in, channel safety check, scheduled upload.

Standard library only (no Google client packages needed).

One-time, on your own computer:
    python -m wcs auth-youtube client_secret.json
  -> opens Google sign-in, you pick The Wealth Code channel, it prints a
     refresh token + the channel it was granted for.

Then (locally or in GitHub Actions), with env vars
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN, YT_CHANNEL_ID:
    python -m wcs upload out/d07_price_99
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import http.server
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from zoneinfo import ZoneInfo

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",  # comments, playlists, channel description
]
FORCE_SSL = SCOPES[-1]
REDIRECT = "http://127.0.0.1:8765"
CATEGORY_EDUCATION = "27"


class YouTubeError(RuntimeError):
    pass


class ThumbnailForbidden(YouTubeError):
    """Custom thumbnails need a phone-verified channel (youtube.com/verify)."""


class ScopeError(YouTubeError):
    """The saved sign-in doesn't include the permission this call needs (run the sign-in again)."""


# ---------------------------------------------------------------- http helpers
def _request(method, url, headers=None, data=None, timeout=120):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def _json(body):
    try:
        return json.loads(body or b"{}")
    except ValueError:
        return {"raw": body.decode("utf-8", "replace")}


# ---------------------------------------------------------------- auth
def load_client(path):
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    c = raw.get("installed") or raw.get("web") or raw
    return c["client_id"], c["client_secret"]


def manual_auth(client_id, client_secret, port=8765, _input=input, _req=None):
    """Sign-in for cloud machines (GitHub Codespaces, Cloud Shell) that can't
    receive the browser redirect: you approve in your browser, the browser then
    fails to load http://127.0.0.1:8765/?code=..., and you paste that address."""
    _req = _req or _request
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    redirect = f"http://127.0.0.1:{port}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent",
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
    })
    print("\n1) Open this link in your browser:\n\n" + url + "\n")
    print("2) Choose THE WEALTH CODE channel. At 'Google hasn't verified this app':")
    print("   Advanced -> Go to Wealth Code Shorts Uploader. Tick all boxes -> Continue.")
    print("3) Your browser then shows 'This site can't be reached' - that's expected.")
    print("   Copy the whole address from the address bar (starts with http://127.0.0.1) and paste it here.\n")
    pasted = _input("Paste the address: ").strip()
    q = urllib.parse.parse_qs(urllib.parse.urlparse(pasted).query)
    if q.get("error"):
        raise YouTubeError(f"sign-in was cancelled or failed: {q['error'][0]}")
    if q.get("state", [""])[0] != state or "code" not in q:
        raise YouTubeError("that address doesn't contain a valid sign-in code - run the command again")
    status, _, body = _req("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
                           urllib.parse.urlencode({
                               "code": q["code"][0], "client_id": client_id, "client_secret": client_secret,
                               "redirect_uri": redirect, "grant_type": "authorization_code",
                               "code_verifier": verifier}).encode())
    tok = _json(body)
    if status != 200 or "refresh_token" not in tok:
        raise YouTubeError(f"token exchange failed ({status}): {tok}")
    return tok


def interactive_auth(client_id, client_secret, open_browser=True, port=0):
    """Loopback OAuth with PKCE. Returns the token response dict."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result.update({k: v[0] for k, v in q.items()})
            ok = "code" in q and q.get("state", [""])[0] == state
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Signed in. You can close this tab and go back to the terminal." if ok else \
                "Sign-in failed or was cancelled. Go back to the terminal."
            self.wfile.write(f"<html><body style='font-family:sans-serif;padding:40px'><h2>{msg}</h2></body></html>"
                             .encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", port), Handler)
    redirect = f"http://127.0.0.1:{srv.server_address[1]}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent",
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
    })
    print("\nOpening Google sign-in in your browser. If it doesn't open, paste this link:\n\n" + url + "\n")
    print("When Google asks which account/channel to use, choose THE WEALTH CODE.")
    print("You'll see 'Google hasn't verified this app' - it's your own app: Advanced -> Go to ... (unsafe).\n")
    if open_browser:
        webbrowser.open(url)
    while "code" not in result and "error" not in result:
        srv.handle_request()
    srv.server_close()
    if result.get("state") != state or "code" not in result:
        raise YouTubeError(f"sign-in failed: {result.get('error', 'state mismatch')}")
    status, _, body = _request("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
                               urllib.parse.urlencode({
                                   "code": result["code"], "client_id": client_id, "client_secret": client_secret,
                                   "redirect_uri": redirect, "grant_type": "authorization_code",
                                   "code_verifier": verifier}).encode())
    tok = _json(body)
    if status != 200 or "refresh_token" not in tok:
        raise YouTubeError(f"token exchange failed ({status}): {tok}")
    return tok


def access_token(client_id, client_secret, refresh_token, _req=_request):
    status, _, body = _req("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
                           urllib.parse.urlencode({"client_id": client_id, "client_secret": client_secret,
                                                   "refresh_token": refresh_token,
                                                   "grant_type": "refresh_token"}).encode())
    data = _json(body)
    if status != 200 or "access_token" not in data:
        raise YouTubeError(f"could not refresh access token ({status}): {data.get('error_description', data)}")
    return data["access_token"]


def my_channel(token, _req=_request):
    status, _, body = _req("GET", f"{API}/channels?part=id,snippet&mine=true",
                           {"Authorization": f"Bearer {token}"})
    data = _json(body)
    if status != 200:
        raise YouTubeError(f"channels.list failed ({status}): {data}")
    items = data.get("items", [])
    if not items:
        raise YouTubeError("this sign-in has no YouTube channel")
    it = items[0]
    return it["id"], it["snippet"]["title"]


def recent_uploads(token, channel_id, _req=_request, limit=50):
    """[(video_id, title)] of the channel's latest uploads (includes private/scheduled for the owner)."""
    playlist = "UU" + channel_id[2:]
    status, _, body = _req("GET", f"{API}/playlistItems?part=snippet&maxResults={limit}&playlistId={playlist}",
                           {"Authorization": f"Bearer {token}"})
    data = _json(body)
    if status == 404:
        return []
    if status != 200:
        raise YouTubeError(f"playlistItems.list failed ({status}): {data}")
    return [(it["snippet"].get("resourceId", {}).get("videoId"), it["snippet"].get("title", ""))
            for it in data.get("items", [])]


def scheduled_times(token, video_ids, _req=_request):
    """UTC datetimes of videos that are scheduled (private with publishAt)."""
    out = []
    ids = [v for v in video_ids if v]
    for i in range(0, len(ids), 50):
        chunk = ",".join(ids[i:i + 50])
        status, _, body = _req("GET", f"{API}/videos?part=status&id={chunk}", {"Authorization": f"Bearer {token}"})
        data = _json(body)
        if status != 200:
            raise YouTubeError(f"videos.list failed ({status}): {data}")
        for it in data.get("items", []):
            pa = (it.get("status") or {}).get("publishAt")
            if pa:
                out.append(dt.datetime.fromisoformat(pa.replace("Z", "+00:00")))
    return out


def _same_title(a, b):
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


# ---------------------------------------------------------------- metadata
def publish_at_utc(publish: dict, now=None) -> str | None:
    """{'date':'2026-11-25','time':'05:30','tz':'Asia/Colombo'} -> '2026-11-25T00:00:00Z'."""
    if not publish or not publish.get("date"):
        return None
    tz = ZoneInfo(publish.get("tz", "Asia/Colombo"))
    local = dt.datetime.fromisoformat(f"{publish['date']}T{publish.get('time', '05:30')}").replace(tzinfo=tz)
    utc = local.astimezone(dt.timezone.utc)
    now = now or dt.datetime.now(dt.timezone.utc)
    if utc <= now + dt.timedelta(minutes=15):
        raise YouTubeError(f"publish time {local.isoformat()} is in the past or less than 15 minutes away")
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


TAGS_LIMIT = 480   # YouTube allows 500; it counts commas and the quotes it adds around multi-word tags
MAX_TAGS = 30


def clean_tags(tags) -> list:
    """Tags the way YouTube accepts them: no '#', quotes, < > or control characters, no duplicates
    (case-insensitive), each <= 100 chars, and the whole list inside YouTube's 500-character budget.
    YouTube silently drops ALL tags when the list is too long, so trimming here keeps the rest."""
    if isinstance(tags, str):
        tags = tags.split(",")
    out, seen, used = [], set(), 0
    for t in tags or []:
        t = "".join(c if c.isprintable() else " " for c in str(t))
        t = " ".join(t.replace('"', "").replace("<", "").replace(">", "").split()).lstrip("#").strip()[:100]
        if not t or t.casefold() in seen:
            continue
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if used + cost > TAGS_LIMIT or len(out) >= MAX_TAGS:
            break
        out.append(t)
        seen.add(t.casefold())
        used += cost
    return out


def build_body(meta: dict, publish_at: str | None, privacy_if_unscheduled="private"):
    title = meta.get("title", "").strip()
    if not title:
        raise YouTubeError("meta.title is empty")
    if len(title) > 100:
        raise YouTubeError("title is longer than 100 characters")
    status = {"selfDeclaredMadeForKids": False, "embeddable": True, "license": "youtube"}
    if publish_at:
        status.update(privacyStatus="private", publishAt=publish_at)
    else:
        status["privacyStatus"] = privacy_if_unscheduled
    if "contains_synthetic_media" in meta:
        status["containsSyntheticMedia"] = bool(meta["contains_synthetic_media"])
    return {
        "snippet": {"title": title, "description": meta.get("description", ""), "tags": clean_tags(meta.get("tags", [])),
                    "categoryId": meta.get("category_id", CATEGORY_EDUCATION),
                    "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": status,
    }


# ---------------------------------------------------------------- upload
def upload(video_path, body, token, _req=_request, retries=4):
    size = os.path.getsize(video_path)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
               "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"}
    status, h, resp = _req("POST", UPLOAD_URL, headers, json.dumps(body).encode())
    loc = h.get("Location") or h.get("location")
    if status != 200 or not loc:
        raise YouTubeError(f"could not start upload ({status}): {_json(resp)}")
    with open(video_path, "rb") as f:
        data = f.read()
    for attempt in range(retries + 1):
        status, _, resp = _req("PUT", loc, {"Authorization": f"Bearer {token}", "Content-Type": "video/mp4",
                                            "Content-Length": str(size)}, data, timeout=600)
        if status in (200, 201):
            return _json(resp)
        if status in (500, 502, 503, 504) and attempt < retries:
            time.sleep(2 ** attempt * 3)
            continue
        raise YouTubeError(f"upload failed ({status}): {_json(resp)}")


def publish_dir(outdir, env=os.environ, _req=_request, now=None, dry_run=False, unscheduled=False, force=False):
    """Upload out/<id>/video.mp4 with out/<id>/meta.json. Returns result dict."""
    video = os.path.join(outdir, "video.mp4")
    with open(os.path.join(outdir, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    if not os.path.exists(video):
        raise YouTubeError(f"{video} not found - render first")
    pub = None if unscheduled else publish_at_utc(meta.get("publish"), now)
    body = build_body(meta, pub)
    if dry_run:
        return {"dry_run": True, "body": body}
    missing = [k for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "YT_CHANNEL_ID") if not env.get(k)]
    if missing:
        raise YouTubeError(f"missing environment variables: {', '.join(missing)}")
    clean = {k: "".join(env[k].split()) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN",
                                                 "YT_CHANNEL_ID")}  # pasted values may contain wraps/spaces
    token = access_token(clean["YT_CLIENT_ID"], clean["YT_CLIENT_SECRET"], clean["YT_REFRESH_TOKEN"], _req)
    cid, ctitle = my_channel(token, _req)
    if cid != clean["YT_CHANNEL_ID"]:
        raise YouTubeError(f"SAFETY STOP: signed-in channel is '{ctitle}' ({cid}), "
                           f"expected {clean['YT_CHANNEL_ID']}. Nothing was uploaded.")
    if not unscheduled and not force:  # a re-run must not post the same Short twice
        for vid, title in recent_uploads(token, cid, _req):
            if _same_title(title, body["snippet"]["title"]):
                raise YouTubeError(f"DUPLICATE: '{title}' is already on the channel (video {vid}). "
                                   "Nothing was uploaded. Delete it first or run with --force.")
    res = upload(video, body, token, _req)
    out = {"video_id": res.get("id"), "url": f"https://youtube.com/shorts/{res.get('id')}",
           "channel": ctitle, "publish_at": pub, "privacy": body["status"]["privacyStatus"]}
    with open(os.path.join(outdir, "youtube.json"), "w") as f:
        json.dump(out, f, indent=1)
    return out


# ---------------------------------------------------------------- browser sign-in via GitHub Actions
def auth_url(client_id, state="wealthcode"):
    """Consent link. After approving, the browser lands on http://127.0.0.1:8765/?code=... (which
    doesn't load - that's fine); that address is pasted into the 'YouTube sign-in' workflow."""
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id, "redirect_uri": REDIRECT, "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent", "state": state})


def exchange_pasted(client_id, client_secret, pasted, _req=None):
    _req = _req or _request
    q = urllib.parse.parse_qs(urllib.parse.urlparse(pasted.strip()).query)
    if q.get("error"):
        raise YouTubeError(f"sign-in was cancelled or failed: {q['error'][0]}")
    if "code" not in q:
        raise YouTubeError("that address has no sign-in code - copy the whole address starting with http://127.0.0.1")
    status, _, body = _req("POST", TOKEN_URL, {"Content-Type": "application/x-www-form-urlencoded"},
                           urllib.parse.urlencode({
                               "code": q["code"][0], "client_id": client_id, "client_secret": client_secret,
                               "redirect_uri": REDIRECT, "grant_type": "authorization_code"}).encode())
    tok = _json(body)
    if status != 200 or "refresh_token" not in tok:
        raise YouTubeError(f"token exchange failed ({status}): {tok.get('error_description', tok)}"
                           " - the code works once and expires in minutes; sign in again")
    return tok


# ---------------------------------------------------------------- comments, playlists, channel
def _write(_req, method, url, token, body):
    status, _, raw = _req(method, url, {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                          json.dumps(body).encode())
    data = _json(raw)
    if status in (200, 201):
        return data
    reasons = {e.get("reason") for e in (data.get("error") or {}).get("errors", [])}
    if status == 403 and reasons & {"insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"} or \
            "insufficient authentication scopes" in str(data).lower():
        raise ScopeError("the saved YouTube sign-in can't do this yet - run 'YouTube sign-in' once more")
    raise YouTubeError(f"{method} {url.split('?')[0].rsplit('/', 1)[-1]} failed ({status}): "
                       f"{(data.get('error') or {}).get('message', data)}")


def post_comment(token, video_id, text, _req=_request):
    body = {"snippet": {"videoId": video_id, "topLevelComment": {"snippet": {"textOriginal": text}}}}
    return _write(_req, "POST", f"{API}/commentThreads?part=snippet", token, body).get("id")


def my_playlists(token, _req=_request):
    out, page = {}, ""
    while True:
        status, _, body = _req("GET", f"{API}/playlists?part=snippet&mine=true&maxResults=50{page}",
                               {"Authorization": f"Bearer {token}"})
        data = _json(body)
        if status != 200:
            raise YouTubeError(f"playlists.list failed ({status}): {data}")
        for it in data.get("items", []):
            out[it["snippet"]["title"]] = it["id"]
        if not data.get("nextPageToken"):
            return out
        page = f"&pageToken={data['nextPageToken']}"


def create_playlist(token, title, description, _req=_request):
    body = {"snippet": {"title": title[:150], "description": description[:5000], "defaultLanguage": "en"},
            "status": {"privacyStatus": "public"}}
    return _write(_req, "POST", f"{API}/playlists?part=snippet,status", token, body)["id"]


def add_to_playlist(token, playlist_id, video_id, _req=_request):
    body = {"snippet": {"playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}}
    return _write(_req, "POST", f"{API}/playlistItems?part=snippet", token, body).get("id")


def update_branding(token, channel_id, description, keywords, _req=_request):
    status, _, body = _req("GET", f"{API}/channels?part=brandingSettings&id={channel_id}",
                           {"Authorization": f"Bearer {token}"})
    items = _json(body).get("items") or []
    if status != 200 or not items:
        raise YouTubeError(f"channels.list failed ({status})")
    bs = items[0].get("brandingSettings") or {}
    ch = dict(bs.get("channel") or {})
    ch.update(description=description[:1000], keywords=keywords[:500], defaultLanguage="en")
    return _write(_req, "PUT", f"{API}/channels?part=brandingSettings", token,
                  {"id": channel_id, "brandingSettings": {"channel": ch}})


def video_info(token, video_ids, _req=_request):
    """{id: {"snippet": ..., "views": int, "privacy": str}} for the given videos (owner view)."""
    out = {}
    ids = [v for v in video_ids if v]
    for i in range(0, len(ids), 50):
        chunk = ",".join(ids[i:i + 50])
        status, _, body = _req("GET", f"{API}/videos?part=snippet,statistics,status&id={chunk}",
                               {"Authorization": f"Bearer {token}"})
        data = _json(body)
        if status != 200:
            raise YouTubeError(f"videos.list failed ({status}): {data}")
        for it in data.get("items", []):
            out[it["id"]] = {"snippet": it.get("snippet") or {},
                             "views": int((it.get("statistics") or {}).get("viewCount") or 0),
                             "privacy": (it.get("status") or {}).get("privacyStatus", ""),
                             "publish_at": (it.get("status") or {}).get("publishAt")}
    return out


def set_title(token, video_id, title, snippet, _req=_request):
    """Change only the title. videos.update replaces the whole snippet, so the current description, tags,
    category and languages are sent back unchanged (leaving them out would wipe them)."""
    title = " ".join(title.split())
    if not title or len(title) > 100:
        raise YouTubeError(f"refusing to set an empty or too-long title: {title!r}")
    keep = {k: snippet[k] for k in ("description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
            if snippet.get(k) not in (None, "", [])}
    keep.setdefault("categoryId", CATEGORY_EDUCATION)
    return _write(_req, "PUT", f"{API}/videos?part=snippet", token,
                  {"id": video_id, "snippet": dict(keep, title=title)})


def update_snippet(token, video_id, snippet, title=None, description=None, tags=None, _req=_request):
    """Change title/description/tags of a video, sending the rest of its current snippet back unchanged."""
    new = {k: snippet[k] for k in ("title", "description", "tags", "categoryId", "defaultLanguage",
                                     "defaultAudioLanguage") if snippet.get(k) not in (None, "", [])}
    if title is not None:
        new["title"] = " ".join(title.split())
    if description is not None:
        new["description"] = description[:5000]
    if tags is not None:
        new["tags"] = clean_tags(tags)
    if not new.get("title") or len(new["title"]) > 100:
        raise YouTubeError(f"refusing to set an empty or too-long title: {new.get('title')!r}")
    new.setdefault("categoryId", CATEGORY_EDUCATION)
    return _write(_req, "PUT", f"{API}/videos?part=snippet", token, {"id": video_id, "snippet": new})


def processing_status(token, video_ids, _req=_request):
    """{id: processingStatus} ("processing", "succeeded", "failed", "terminated"); missing ids are left out."""
    out = {}
    ids = [v for v in video_ids if v]
    for i in range(0, len(ids), 50):
        status, _, body = _req("GET", f"{API}/videos?part=processingDetails&id={','.join(ids[i:i + 50])}",
                               {"Authorization": f"Bearer {token}"})
        data = _json(body)
        if status != 200:
            raise YouTubeError(f"videos.list failed ({status}): {data}")
        for it in data.get("items", []):
            out[it["id"]] = (it.get("processingDetails") or {}).get("processingStatus", "")
    return out


def set_thumbnail(token, video_id, jpeg_path, _req=_request):
    """Custom thumbnail (needs a phone-verified channel; otherwise YouTube answers 403)."""
    with open(jpeg_path, "rb") as f:
        data = f.read()
    url = f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}&uploadType=media"
    status, _, body = _req("POST", url, {"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg",
                                         "Content-Length": str(len(data))}, data)
    if status == 403:
        raise ThumbnailForbidden(f"thumbnail refused (403): {(_json(body).get('error') or {}).get('message', '')}")
    if status != 200:
        raise YouTubeError(f"thumbnail upload failed ({status}): {(_json(body).get('error') or {}).get('message', '')}")
    return True
