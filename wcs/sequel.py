"""Sequels of winners: when one Short clearly beats the channel's normal, make a Part 2.

A video is a *winner* when, 2-21 days after going public, it has at least twice the median views of our
other recent Shorts (and at least MIN_VIEWS), and - if retention data exists - it held viewers at least
as well as usual (so a clickbait title that people swipe away from doesn't count).

Each winner gets one follow-up; if the follow-up wins too, it gets its own, so a topic that works keeps
going. At most one sequel every SPACING days, always in the first slot of the day (the second one rides
current trends). The Part 2 links back to Part 1 in its description.
"""
from __future__ import annotations

import datetime as dt
import statistics

MIN_BASELINE = 5      # need this many comparable videos before judging
MIN_VIEWS = 300
FACTOR = 2.0
JUDGE_AFTER = dt.timedelta(days=2)
FRESH_FOR = dt.timedelta(days=21)
BASELINE_DAYS = dt.timedelta(days=30)
SPACING = dt.timedelta(days=2)


def _pub(h):
    try:
        return dt.datetime.fromisoformat(h["publish_at"].replace("Z", "+00:00"))
    except (KeyError, AttributeError, TypeError, ValueError):
        return None


def pick(history, stats, now):
    """-> (history entry of the winner, info dict) or (None, reason).

    stats: {video_id: {"views": int, "privacy": str, "avg_pct": float|None}}"""
    ours = [h for h in history if h.get("video_id") and _pub(h)]
    last_seq = max((_pub(h) for h in ours if h.get("sequel_of")), default=None)
    if last_seq and now - last_seq < SPACING:
        return None, "a sequel went out recently"
    done = {h["sequel_of"] for h in history if h.get("sequel_of")}

    def ok(h, lo, hi):
        s = stats.get(h["video_id"]) or {}
        age = now - _pub(h)
        return s.get("privacy") == "public" and lo <= age <= hi

    base = [h for h in ours if ok(h, JUDGE_AFTER, BASELINE_DAYS)]
    if len(base) < MIN_BASELINE:
        return None, f"only {len(base)} videos old enough to compare (need {MIN_BASELINE})"
    views = [stats[h["video_id"]].get("views") or 0 for h in base]
    med = statistics.median(views)
    pcts = [stats[h["video_id"]]["avg_pct"] for h in base if stats[h["video_id"]].get("avg_pct")]
    med_pct = statistics.median(pcts) if len(pcts) >= MIN_BASELINE else None
    best, best_ratio = None, 0.0
    for h in base:
        if h["video_id"] in done or not ok(h, JUDGE_AFTER, FRESH_FOR):
            continue
        s = stats[h["video_id"]]
        v = s.get("views") or 0
        if v < max(MIN_VIEWS, FACTOR * med):
            continue
        if med_pct is not None and s.get("avg_pct") and s["avg_pct"] < med_pct:
            continue
        ratio = v / max(med, 1)
        if ratio > best_ratio:
            best, best_ratio = h, ratio
    if not best:
        return None, f"no clear winner (median {med:,.0f} views)"
    s = stats[best["video_id"]]
    return best, {"views": s.get("views") or 0, "median": med, "ratio": round(best_ratio, 1),
                  "avg_pct": s.get("avg_pct")}


def brief(winner, raw_spec=None):
    """What the writer needs to know about Part 1."""
    scenes = (raw_spec or {}).get("scenes") or []
    part = 1
    title = winner.get("title") or ""
    # a winner that is itself a sequel -> the next part number
    import re
    m = re.search(r"\bpart\s*(\d+)\b", title, re.I)
    if m:
        part = int(m.group(1))
    return {"video_id": winner["video_id"], "title": title, "topic": winner.get("topic", ""),
            "category": winner.get("category"), "hook": winner.get("hook"), "part": part + 1,
            "narration": " ".join(s.get("say", "") for s in scenes)[:1500]}


def link_line(video_id, part):
    return f"Watch part {part - 1}: https://youtube.com/shorts/{video_id}"
