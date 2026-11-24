"""Channel growth basics: comment prompt, topic playlists, channel description.

All need the YouTube 'force-ssl' permission (added in the second sign-in). Without it the calls
raise youtube.ScopeError and the daily run simply skips them.

* A comment from the channel on each video once it is public, asking the video's closing question
  (YouTube's API can't pin comments - pin it in Studio if you like).
* Each autopilot video is added to a public playlist for its topic area (created on first use), so
  viewers can binge one topic.
* Channel description + keywords tuned for finance search (one-time, from the sign-in workflow).
"""
from __future__ import annotations

import datetime as dt
import json
import os

from . import youtube

PLAYLISTS = os.path.join("data", "playlists.json")

CHANNEL_DESCRIPTION = """The Wealth Code - money explained in under a minute.

New Shorts every day on saving, debt, credit cards, budgeting, investing basics and the psychology of spending: the tricks stores, banks and apps use on you, and the simple habits that beat them.

Clear numbers. No hype. No get-rich-quick.

Educational content only - not financial advice. Do your own research or talk to a licensed professional before making financial decisions.

Subscribe for a new money lesson every day."""

KEYWORDS = ('"personal finance" "money tips" "saving money" budgeting "credit cards" debt "investing for beginners" '
            '"compound interest" "financial literacy" "money psychology" "frugal living" "wealth building" '
            '"money habits" "how to save money"')

PLAYLIST_TITLES = {
    "spending psychology and marketing tricks": "Money Psychology & Marketing Tricks",
    "debt and credit cards": "Debt & Credit Cards Explained",
    "saving habits": "Saving Habits That Work",
    "compound interest and investing basics": "Investing Basics & Compound Interest",
    "bank fees and how banks make money": "How Banks Make Money",
    "inflation and prices": "Inflation & Prices",
    "budgeting systems": "Budgeting Made Simple",
    "big purchases (cars, phones, houses)": "Big Purchases: Cars, Phones, Houses",
    "money myths": "Money Myths Busted",
    "subscriptions and hidden costs": "Subscriptions & Hidden Costs",
    "income and side income basics": "Income & Side Income Basics",
    "emergency funds and insurance basics": "Emergency Funds & Insurance Basics",
    "scams and money safety": "Scams & Money Safety",
    "weekly recap": "Weekly Money Recaps",
}


def playlist_title(category):
    return PLAYLIST_TITLES.get(category) or (category or "Money Lessons").title()


def comment_text(raw_spec):
    """The video's closing question as a comment prompt."""
    import re
    cta = next((s for s in reversed(raw_spec.get("scenes") or []) if s.get("type") == "cta"), None)
    q = ""
    if cta:
        qs = [x.strip() for x in re.findall(r"[^.?!]*\?", cta.get("say") or "") if x.strip()]
        p = cta.get("params") or {}
        q = qs[0] if qs else " ".join(x for x in (p.get("line1"), p.get("line2")) if x).strip()
    q = q or "What would you do?"
    return f"{q} 👇\n\nTell me in the replies. Subscribe for a new money lesson every day."


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def _save(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def ensure_playlist(token, category, _req=youtube._request, cache_path=PLAYLISTS):
    title = playlist_title(category)
    cache = _load(cache_path)
    if title in cache:
        return cache[title]
    existing = youtube.my_playlists(token, _req)
    pid = existing.get(title) or youtube.create_playlist(
        token, title, f"Short, clear lessons on {title.lower()}. Educational only - not financial advice.", _req)
    cache[title] = pid
    _save(cache_path, cache)
    return pid


def add_to_topic_playlist(token, entry, _req=youtube._request, cache_path=PLAYLISTS):
    if not entry.get("video_id") or entry.get("playlist_id"):
        return None
    pid = ensure_playlist(token, entry.get("category"), _req, cache_path)
    youtube.add_to_playlist(token, pid, entry["video_id"], _req)
    entry["playlist_id"] = pid
    return pid


def post_due_comments(token, history, now, _req=youtube._request, specs_dir=os.path.join("specs", "auto"),
                      log=print, max_age_days=7):
    """Comment on autopilot videos that have gone public and have no channel comment yet."""
    done = 0
    for h in history:
        if not h.get("video_id") or h.get("comment_id") or not h.get("publish_at"):
            continue
        pub = dt.datetime.fromisoformat(h["publish_at"].replace("Z", "+00:00"))
        if not (pub + dt.timedelta(minutes=10) <= now <= pub + dt.timedelta(days=max_age_days)):
            continue
        raw = _load(os.path.join(specs_dir, f"{h.get('id')}.json"))
        try:
            h["comment_id"] = youtube.post_comment(token, h["video_id"], comment_text(raw), _req)
            done += 1
            log(f"commented on {h['video_id']} ({h.get('title')})")
        except youtube.ScopeError:
            raise
        except youtube.YouTubeError as e:  # e.g. comments turned off on that video
            h["comment_id"] = "failed"
            log(f"could not comment on {h['video_id']}: {e}")
    return done


def setup_channel(token, channel_id, history, now, _req=youtube._request, log=print):
    youtube.update_branding(token, channel_id, CHANNEL_DESCRIPTION, KEYWORDS, _req)
    log("channel description and keywords updated")
    added = 0
    for h in history:
        try:
            if add_to_topic_playlist(token, h, _req):
                added += 1
        except youtube.ScopeError:
            raise
        except youtube.YouTubeError as e:  # e.g. the video was deleted
            h["playlist_id"] = "skipped"
            log(f"skipped {h.get('video_id')} ({h.get('title')}): {e}")
    log(f"added {added} video(s) to topic playlists")
    n = post_due_comments(token, history, now, _req, log=log)
    log(f"posted {n} comment(s)")
    return added, n
