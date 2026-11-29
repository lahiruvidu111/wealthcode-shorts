"""Title experiments on live Shorts: does a new title get more views than the old one?

Each run (once a day):
  1. Moves every running experiment one block forward. The live title follows the pattern
     A B B A (A = original title, B = new title), one block per day. The views gained during a
     block are credited to whichever title was live. A-B-B-A cancels out the slow, steady drop in
     views that every video has, so neither title gets an unfair head start.
  2. After the 4th block it decides. The new title wins only when it got more views AND the
     difference is real at 95% confidence (exact binomial test on the two equal time windows).
     Winner: the new title stays. Otherwise the original title stays (it is live again after block 4).
  3. Starts a new experiment when fewer than MAX_ACTIVE are running: the most-viewed public Short
     aged 7-60 days that was never tested. Gemini writes the new title, which must follow the
     channel's title rules.

Safety: if a title on YouTube isn't the one the experiment expects (someone edited it), that
experiment stops and nothing is touched. Only the title changes - description, tags and category are
sent back as they are. State lives in data/experiments.json.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re

from . import youtube
from .writer import extract_json

PATTERN = ["A", "B", "B", "A"]
MAX_ACTIVE = 2
MIN_AGE_DAYS, MAX_AGE_DAYS = 7, 60
MIN_START_VIEWS = 20          # a Short with almost no views can't tell two titles apart
MIN_DECISION_VIEWS = 30       # fewer views over all 4 blocks -> inconclusive, original stays
MIN_BLOCK_HOURS = 20          # a manual re-run on the same day doesn't end a block early
ALPHA = 0.05
STATE = os.path.join("data", "experiments.json")

TITLE_PROMPT = """You write YouTube Shorts titles for "The Wealth Code", a personal finance channel for US viewers.

Current title: {title}
What the Short covers (its description): {description}

Write ONE new title for the same Short that more people would click in the Shorts feed and search.
Rules: <= 65 characters including hashtags; SEARCH-FIRST (start with the plain phrase a person would
type into YouTube, then a curiosity twist); do not copy the current wording; no clickbait the video
doesn't deliver; at most 1 emoji; END with one topic hashtag and then #shorts, e.g. "... #debt #shorts".
Answer with only a JSON object: {{"title": "..."}}"""


def load_state(path=STATE):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def save_state(state, path=STATE):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1, ensure_ascii=False)


def p_value(a: int, b: int) -> float:
    """Two-sided exact binomial test: with equal exposure, is a split of a vs b views just chance?"""
    n = a + b
    if n == 0:
        return 1.0
    m = max(a, b)
    from math import comb
    tail = sum(comb(n, k) for k in range(m, n + 1))
    return min(1.0, 2 * tail / 2 ** n)


def title_ok(title: str, control: str) -> bool:
    t = " ".join((title or "").split())
    tags = re.findall(r"#\w+", t)
    emoji = re.findall("[\U0001F300-\U0001FAFF☀-➿]", t)
    return (0 < len(t) <= 70 and re.search(r"#shorts\s*$", t, re.I) is not None and 2 <= len(tags) <= 3
            and len(emoji) <= 1 and not youtube._same_title(t, control))


def propose_title(gem, control, description, attempts=3):
    for _ in range(attempts):
        try:
            t = " ".join(str(extract_json(gem.ask(TITLE_PROMPT.format(
                title=control, description=description[:600]))).get("title", "")).split())
        except Exception:  # noqa: BLE001 - a bad answer just means another try
            continue
        if title_ok(t, control):
            return t
    return None


def _now_iso(now):
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(ts):
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def decide(exp):
    a, b = exp["views"]["A"], exp["views"]["B"]
    p = p_value(a, b)
    exp["p_value"] = round(p, 4)
    if a + b < MIN_DECISION_VIEWS:
        return "inconclusive"
    return "won" if b > a and p < ALPHA else "lost"


def advance(exp, info, token, now, live, _req, log):
    """Move one running experiment forward. Returns a short text of what happened."""
    vid = exp["video_id"]
    if not info:
        exp.update(status="aborted", ended=_now_iso(now), reason="video not found (deleted or private?)")
        return "aborted: video not found"
    sn = info["snippet"]
    arm = PATTERN[exp["block"]]
    expected = exp["control"] if arm == "A" else exp["challenger"]
    if not youtube._same_title(sn.get("title", ""), expected):
        exp.update(status="aborted", ended=_now_iso(now),
                   reason=f"title on YouTube was changed by hand to {sn.get('title', '')!r}; left as it is")
        return "aborted: title edited by hand"
    hours = (now - _parse(exp["block_started"])).total_seconds() / 3600
    if hours < MIN_BLOCK_HOURS:
        return f"block {exp['block'] + 1}/{len(PATTERN)} still running ({hours:.0f}h)"
    gained = max(0, info["views"] - exp["views_at_block_start"])
    exp["views"][arm] += gained
    exp.setdefault("blocks", []).append({"arm": arm, "views": gained, "hours": round(hours, 1)})
    exp["block"] += 1
    if exp["block"] >= len(PATTERN):
        result = decide(exp)
        if result == "won":
            if live:
                youtube.set_title(token, vid, exp["challenger"], sn, _req)
            note = f"WON - new title kept (A {exp['views']['A']} vs B {exp['views']['B']} views, p={exp['p_value']})"
        else:
            note = (f"{result.upper()} - original title kept "
                    f"(A {exp['views']['A']} vs B {exp['views']['B']} views, p={exp['p_value']})")
        exp.update(status=result, ended=_now_iso(now))
        return note
    nxt = PATTERN[exp["block"]]
    title = exp["control"] if nxt == "A" else exp["challenger"]
    if live and not youtube._same_title(sn.get("title", ""), title):
        youtube.set_title(token, vid, title, sn, _req)
    exp.update(views_at_block_start=info["views"], block_started=_now_iso(now))
    return f"block {exp['block']}/{len(PATTERN)} done (+{gained} views on {arm}); now showing {nxt}"


def candidates(token, channel_id, state, now, _req):
    tested = {e["video_id"] for e in state}
    ids = [v for v, _ in youtube.recent_uploads(token, channel_id, _req, 50) if v and v not in tested]
    out = []
    for vid, inf in youtube.video_info(token, ids, _req).items():
        pub = inf["snippet"].get("publishedAt")
        if inf["privacy"] != "public" or not pub:
            continue
        age = (now - _parse(pub)).days
        if MIN_AGE_DAYS <= age <= MAX_AGE_DAYS and inf["views"] >= MIN_START_VIEWS:
            out.append((inf["views"], vid, inf))
    return [(vid, inf) for _, vid, inf in sorted(out, key=lambda x: -x[0])]


def run(gem, env=os.environ, now=None, live=True, _req=youtube._request, path=STATE, log=print):
    now = now or dt.datetime.now(dt.timezone.utc)
    clean = {k: "".join((env.get(k) or "").split())
             for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "YT_CHANNEL_ID")}
    missing = [k for k, v in clean.items() if not v]
    if missing:
        raise youtube.YouTubeError(f"missing environment variables: {', '.join(missing)}")
    token = youtube.access_token(clean["YT_CLIENT_ID"], clean["YT_CLIENT_SECRET"], clean["YT_REFRESH_TOKEN"], _req)
    cid, ctitle = youtube.my_channel(token, _req)
    if cid != clean["YT_CHANNEL_ID"]:
        raise youtube.YouTubeError(f"SAFETY STOP: signed-in channel is '{ctitle}' ({cid}), "
                                   f"expected {clean['YT_CHANNEL_ID']}. Nothing was changed.")
    state = load_state(path)
    report = []
    running = [e for e in state if e.get("status") == "running"]
    infos = youtube.video_info(token, [e["video_id"] for e in running], _req) if running else {}
    for exp in running:
        note = advance(exp, infos.get(exp["video_id"]), token, now, live, _req, log)
        report.append({"video_id": exp["video_id"], "title": exp["control"], "challenger": exp["challenger"],
                       "note": note})
        log(f"{exp['video_id']}: {note}")
    active = sum(1 for e in state if e.get("status") == "running")
    if active < MAX_ACTIVE:
        for vid, inf in candidates(token, cid, state, now, _req):
            if active >= MAX_ACTIVE:
                break
            control = inf["snippet"].get("title", "")
            challenger = propose_title(gem, control, inf["snippet"].get("description", ""))
            if not challenger:
                log(f"{vid}: no usable new title from Gemini - skipped")
                continue
            state.append({"video_id": vid, "control": control, "challenger": challenger, "status": "running",
                          "started": _now_iso(now), "block": 0, "block_started": _now_iso(now),
                          "views_at_start": inf["views"], "views_at_block_start": inf["views"],
                          "views": {"A": 0, "B": 0}, "pattern": "".join(PATTERN)})
            active += 1
            report.append({"video_id": vid, "title": control, "challenger": challenger,
                           "note": f"started (original title live first, {inf['views']} views so far)"})
            log(f"{vid}: started - A {control!r} vs B {challenger!r}")
    if live:
        save_state(state, path)
    return report
