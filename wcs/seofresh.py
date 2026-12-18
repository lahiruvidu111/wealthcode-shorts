"""Keep scheduled Shorts pointed at what people search for, right up to the moment they go public.

Every daily run looks at the channel's videos that are still scheduled (private with a publish time) and,
for each, picks the best search phrase for its topic area and its publish day (keyword bank + any money event
live that day - see keywords.py / events.py). When that phrase beats the one the video already has, only the
searchable parts change: the bracket at the end of the title, the first description line, one hashtag and the
first tag. The story part of the title and anything already public are never touched.
Every change is logged to data/seo_changes.json (shown in the weekly report).
"""
from __future__ import annotations

import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

from . import events as evmod
from . import keywords, youtube

CHANGES = os.path.join("data", "seo_changes.json")
KEEP = 200


def load_changes(path=CHANGES):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return []


def save_changes(rows, path=CHANGES):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows[-KEEP:], f, indent=1, ensure_ascii=False)


def scheduled(info, now):
    """{id: info} of videos still waiting to go public."""
    out = {}
    for vid, v in info.items():
        pa = v.get("publish_at")
        if v.get("privacy") != "private" or not pa:
            continue
        when = dt.datetime.fromisoformat(pa.replace("Z", "+00:00"))
        if when > now + dt.timedelta(minutes=10):  # leave alone anything about to publish
            out[vid] = dict(v, when=when)
    return out


def refresh(token, channel_id, history, bank, ev_data, now, _req=youtube._request, log=print, tz="Asia/Colombo",
            changes_path=CHANGES, dry_run=False, limit=10):
    """Update scheduled videos whose search phrase can be improved. Returns the list of change records."""
    ids = [v for v, _ in youtube.recent_uploads(token, channel_id, _req) if v]
    todo = scheduled(youtube.video_info(token, ids, _req), now)
    by_id = {h.get("video_id"): h for h in history if h.get("video_id")}
    log_rows = load_changes(changes_path)
    done = []
    for vid, v in sorted(todo.items(), key=lambda kv: kv[1]["when"])[:limit]:
        sn = v["snippet"]
        h = by_id.get(vid) or {}
        meta = {"title": sn.get("title", ""), "description": sn.get("description", ""),
                "tags": sn.get("tags") or [], "topic": h.get("topic", "")}
        area = h.get("category") or keywords.infer_area(bank, " ".join([meta["title"], meta["description"]]))
        if not area:
            continue
        day = v["when"].astimezone(ZoneInfo(tz)).date()
        live = evmod.active(day, ev_data)
        new, phrase, changes = keywords.optimize(meta, bank, area, live)
        new["tags"] = youtube.clean_tags(new["tags"])  # compare what YouTube would really store
        if new["tags"] == list(meta["tags"]):
            changes = [c for c in changes if not c.startswith("tags:")]
        if not changes or (new["title"], new["description"], new["tags"]) == (
                meta["title"], meta["description"], list(meta["tags"])):
            continue
        rec = {"at": now.isoformat(timespec="minutes"), "video_id": vid, "publish": day.isoformat(), "area": area,
               "phrase": phrase, "events": [e["kind"] for e in live if area in e["areas"]],
               "old_title": meta["title"], "new_title": new["title"], "changes": changes}
        if dry_run:
            log(f"SEO (dry run) {vid}: {changes}")
        else:
            try:
                youtube.update_snippet(token, vid, sn, title=new["title"], description=new["description"],
                                       tags=new["tags"], _req=_req)
            except youtube.YouTubeError as e:
                log(f"SEO update failed for {vid}: {e}")
                continue
            log(f"SEO {vid} ({day}): '{phrase}' - {'; '.join(changes)}")
            log_rows.append(rec)
        done.append(rec)
    if done and not dry_run:
        save_changes(log_rows, changes_path)
    return done


def optimize_new(meta, bank, area, day, ev_data):
    """For a video about to be uploaded: (meta with the best phrase applied, phrase)."""
    new, phrase, _ = keywords.optimize(meta, bank, area, evmod.active(day, ev_data))
    return new, phrase


def report_section(bank, ev_data, today, changes=None):
    """Markdown for the weekly report: what search brought in, what the refresher changed, upcoming events."""
    changes = load_changes() if changes is None else changes
    L = ["", "## Search (SEO autopilot)", ""]
    learned = bank.get("last_learned") or []
    if learned:
        L.append("Search terms that brought viewers (last 90 days), credited to the phrase bank:")
        L += [f"- \"{t}\" -> {p} ({v} views)" for t, p, v in learned[:10]]
    else:
        L.append("No YouTube-search views recorded yet (normal for a young channel - the phrases keep working).")
    week = (dt.datetime.combine(today, dt.time(), dt.timezone.utc) - dt.timedelta(days=7)).isoformat()
    recent = [c for c in changes if c.get("at", "") >= week]
    L += ["", f"Scheduled Shorts re-pointed this week: {len(recent)}"]
    L += [f"- {c['publish']}: '{c['old_title']}' -> '{c['new_title']}'" for c in recent[:10]]
    nxt = [(d, k) for k, d in evmod.all_dates(ev_data, (today.year, today.year + 1))
           if today <= d <= today + dt.timedelta(days=21)]
    if nxt:
        L += ["", "Money events in the next 3 weeks (their search phrases are used automatically):"]
        L += [f"- {d:%a %b %d}: {evmod.KINDS[k]['label']}" for d, k in sorted(nxt)]
    added = bank.get("last_added")
    if added:
        L += ["", f"New search phrases found this week (YouTube autocomplete): {added}"]
    if evmod.cpi_runs_out(ev_data, today):
        L += ["", "**Action:** the CPI release dates in data/events.json run out soon - copy next year's "
                  "dates from bls.gov/schedule/news_release/cpi.htm."]
    return "\n".join(L) + "\n"
