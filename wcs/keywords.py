"""Search phrases people really type, and putting the right one on every Short.

data/keywords.json holds, for each topic area, real YouTube search phrases with monthly searches and
competition (seeded from vidIQ keyword research). It improves on its own:
  * weekly: YouTube's search autocomplete (what people are typing now) adds new phrases and keeps
    counting how often each one still shows up;
  * weekly: the search terms that actually brought viewers to our Shorts (YouTube Analytics) are
    credited to the phrase they match - phrases that earn views rise, new winning terms are added.

`best(...)` picks the phrase for one video (its topic area, its own words, and any money event live on its
publish day - see events.py). `apply(meta, phrase)` puts it where search looks: the bracket at the end of
the story title, the first line of the description, a hashtag and the first tag. The story part of the
title is never changed.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import urllib.parse
import urllib.request

PATH = os.path.join("data", "keywords.json")
SUGGEST = "https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&hl=en&gl=us&q="
SMALL = {"a", "an", "the", "to", "of", "for", "in", "on", "and", "or", "vs", "with", "as", "at", "by", "is"}
UPPER = {"cpi", "apr", "us", "usa", "ira", "401k", "etf"}
NOISE = re.compile(r"\b(singapore|india|hindi|urdu|kaise|song|songs|family guy|wand|meme|minecraft|roblox|gta|"
                   r"fortnite|lyrics|tier list|prank|asmr|sbi|hdfc|icici|axis|phonepe|paytm|nigeria|pakistan|"
                   r"philippines|uk|canada|australia|20\d\d|subliminal|telugu|tamil|ronnie dunn|paris|thailand|"
                   r"career|podcast|bananas|analysis)\b", re.I)
# a search term we did not know is only added when it is clearly about money (Analytics also reports stray searches)
MONEY = re.compile(r"\b(money|cash|pay|paid|price|prices|cost|costs|save|saving|savings|budget|debt|credit|loan|"
                   r"bank|banks|interest|invest|investing|stock|stocks|tax|taxes|income|salary|rich|wealth|"
                   r"millionaire|insurance|inflation|scam|scams|fee|fees|rent|mortgage|retire|retirement|"
                   r"net worth|spend|spending|bubble|crash)\b", re.I)
NEW_MIN_VIEWS = 3
OUR_LINE = re.compile(r"^.{3,60} in 30 seconds\.\s*$")
MAX_TITLE = 100  # YouTube's limit; the phrase sits at the end so the story still shows first
SHORT_TITLE = 75
EXACT_SCORE = 5.0  # an exact-match phrase beats every evergreen one (those top out near 4.8), but not a live event (6)
CASE = {"mcdonald's": "McDonald's", "mcdonalds": "McDonald's", "costco": "Costco", "starbucks": "Starbucks"}


# ------------------------------------------------------------------ bank
def load(path=PATH):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {"areas": {}, "general": []}


def save(bank, path=PATH):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(bank, f, indent=1, ensure_ascii=False)


def _stem(w):
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def words(text):
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower())}


def score(e):
    """How much a phrase is worth: searches (log) discounted by competition, plus what it earned us."""
    s = e.get("searches")
    if not s:  # autocomplete-only phrase: no measured volume, trust grows with how often it shows up
        s = 3000 * min(int(e.get("seen") or 0), 3)
    comp = e.get("competition")
    comp = 50 if comp is None else comp
    v = math.log10(s + 10) * (1 - comp / 130)
    if e.get("us"):
        v += 0.08 * math.log10(e["us"] + 10)
    v += 0.6 * math.log10(1 + int(e.get("earned") or 0))
    return round(v, 3)


def relevant(e, text_words, text):
    """(fits, specific): general phrases fit any video in their area; others need one of their words."""
    needs = e.get("needs") or []
    if not needs:
        return True, False
    low = (text or "").lower()
    hit = any((n in low) if " " in n else (_stem(n) in text_words) for n in needs)
    return hit, hit


def candidates(bank, area, text, live_events=()):
    """[(value, phrase, source)] best first, for a video in `area` whose words are `text`."""
    tw = words(text)
    out = {}

    def add(value, phrase, source):
        key = phrase.lower()
        if key not in out or value > out[key][0]:
            out[key] = (round(value, 3), phrase, source)

    for e in (bank.get("areas") or {}).get(area, []):
        fits, specific = relevant(e, tw, text)
        if fits:
            v = score(e) * (1.15 if specific else 1.0)
            if specific and e.get("exact"):  # names exactly what the video is about (a brand, "then vs now")
                v = max(v, EXACT_SCORE + 0.01 * len(e["phrase"].split()))  # more specific wins
            add(v, e["phrase"], area)
    for e in bank.get("general") or []:
        fits, _ = relevant(e, tw, text)
        if fits:
            add(score(e) * 0.75, e["phrase"], "general")  # broad: only when the area has nothing better
    from .events import FIXED_PHRASE_SCORE
    for ev in live_events:
        if area in ev.get("areas", []):
            for i, ph in enumerate(ev.get("phrases", [])):
                add(FIXED_PHRASE_SCORE - 0.1 * i, ph, f"event:{ev['kind']}")
    return sorted(out.values(), key=lambda x: -x[0])


def infer_area(bank, text):
    """Topic area for a video we have no record of (e.g. the 3D Shorts made on the PC): most matching words."""
    tw = words(text)
    best, best_n = None, 0
    for area, entries in (bank.get("areas") or {}).items():
        n = 0
        for e in entries:
            fits, specific = relevant(e, tw, text)
            pw = words(e["phrase"])
            n += 2 * specific + len(pw & tw) / max(1, len(pw))
        if n > best_n:
            best, best_n = area, n
    return best


def value_of(bank, phrase, area, text, live_events=()):
    for v, p, _ in candidates(bank, area, text, live_events):
        if p.lower() == (phrase or "").lower():
            return v
    return 0.0


# ------------------------------------------------------------------ putting a phrase on a video
def title_case(phrase):
    out = []
    for i, w in enumerate(phrase.split()):
        lw = w.lower()
        if lw in CASE:
            out.append(CASE[lw])
        elif lw in UPPER:
            out.append(lw.upper())
        elif i and lw in SMALL:
            out.append(lw)
        else:
            out.append(lw[:1].upper() + lw[1:])
    return " ".join(out)


def split_title(title):
    """(story, bracket phrase or '', hashtags string)."""
    t = (title or "").strip()
    m = re.match(r"^(.*?)((?:\s+#\w+)+)\s*$", t)
    core, tags = (m.group(1), m.group(2)) if m else (t, "")
    b = re.search(r"\s*\(([^()]{2,45})\)\s*$", core)
    if b:
        return core[:b.start()].rstrip(), b.group(1).strip(), tags
    return core.rstrip(), "", tags


def current_phrase(meta):
    """The search phrase a video already uses: its title bracket, else our description line, else its first tag."""
    _, bracket, _ = split_title(meta.get("title"))
    if bracket:
        return bracket
    first = (meta.get("description") or "").split("\n", 1)[0]
    if OUR_LINE.match(first):
        return first[: -len(" in 30 seconds.")].strip()
    tags = meta.get("tags") or []
    return tags[0] if tags else ""


def hashtag(phrase):
    h = re.sub(r"[^a-z0-9]", "", phrase.lower())
    return f"#{h}" if 3 <= len(h) <= 24 else ""


def apply(meta, phrase):
    """Return (new meta, list of what changed). Changes only the searchable parts; the story stays."""
    m = dict(meta)
    changes = []
    story, bracket, tags_str = split_title(m.get("title"))
    if phrase.lower() not in story.lower() and bracket.lower() != phrase.lower():
        new = f"{story} ({title_case(phrase)}){tags_str}"
        if len(new) > SHORT_TITLE:  # make room: keep #shorts, drop the topic hashtag
            short_tags = " #shorts" if "#shorts" in tags_str.lower() else ""
            new = f"{story} ({title_case(phrase)}){short_tags}"
        if len(new) <= MAX_TITLE and new != m.get("title"):
            changes.append(f"title: '{m.get('title')}' -> '{new}'")
            m["title"] = new
    desc = m.get("description") or ""
    lines = desc.split("\n")
    line = f"{phrase[:1].upper()}{phrase[1:]} in 30 seconds."
    if lines and OUR_LINE.match(lines[0]):
        if lines[0] != line:
            old_h = hashtag(lines[0][: -len(" in 30 seconds.")].strip())
            lines[0] = line
            if old_h and old_h != hashtag(phrase):  # the old phrase's hashtag goes with it
                lines = [re.sub(r"(?i)\s*" + re.escape(old_h) + r"\b", "", ln) for ln in lines]
    elif phrase.lower() not in desc[:200].lower():
        lines = [line] + lines
    h = hashtag(phrase)
    if h and h not in desc.lower():
        idx = max(range(len(lines)), key=lambda i: len(re.findall(r"#\w+", lines[i])), default=None)
        if idx is not None and re.search(r"#\w+", lines[idx]):
            lines[idx] = lines[idx].rstrip() + " " + h
        else:
            lines.append(h)
    new_desc = "\n".join(lines)
    if new_desc != desc:
        changes.append("description: search line/hashtag")
        m["description"] = new_desc
    tags = [t for t in (m.get("tags") or []) if t.lower() != phrase.lower()]
    tags = [phrase.lower()] + tags
    while sum(len(t) for t in tags) + len(tags) - 1 > 480:
        tags.pop()
    if tags != (m.get("tags") or []):
        changes.append(f"tags: '{phrase.lower()}' first")
        m["tags"] = tags
    return m, changes


def optimize(meta, bank, area, live_events=(), margin=0.15):
    """Best phrase for this video, applied if it beats the one it has. Returns (meta, phrase, changes)."""
    text = " ".join([meta.get("title") or "", meta.get("topic") or "", meta.get("description") or "",
                     " ".join(meta.get("tags") or [])])
    cands = candidates(bank, area, text, live_events)
    if not cands:
        return meta, "", []
    value, phrase, source = cands[0]
    cur = current_phrase(meta)
    if cur and cur.lower() != phrase.lower() and value < value_of(bank, cur, area, text, live_events) + margin:
        phrase = cur  # what it has is about as good: keep it (no churn)
    new, changes = apply(meta, phrase)
    return new, phrase, changes


# ------------------------------------------------------------------ learning
def _suggest(q, fetch=None, timeout=15):
    if fetch:
        return fetch(q)
    req = urllib.request.Request(SUGGEST + urllib.parse.quote(q), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    return [s for s in data[1] if isinstance(s, str)]


def refresh_autocomplete(bank, fetch=None, log=print, per_area=2, max_new=4):
    """Ask YouTube autocomplete about each area's top phrases. Known phrases that still show up get `seen`+1
    (others decay); new 2-5-word money phrases are added as candidates. Returns the number of new phrases."""
    added = 0
    for area, entries in (bank.get("areas") or {}).items():
        seeds = sorted(entries, key=score, reverse=True)[:per_area]
        got = []
        for e in seeds:
            try:
                got += _suggest(e["phrase"], fetch)
            except Exception as ex:  # noqa: BLE001 - autocomplete is a bonus
                log(f"autocomplete '{e['phrase']}' failed: {ex}")
        got = [g.strip().lower() for g in got]
        known = {e["phrase"].lower(): e for e in entries}
        for e in entries:
            if e["phrase"].lower() in got:
                e["seen"] = min(int(e.get("seen") or 0) + 1, 10)
            elif e.get("seen"):
                e["seen"] = int(e["seen"]) - 1
        new = 0
        for g in dict.fromkeys(got):
            n = len(g.split())
            if g in known or not 2 <= n <= 5 or NOISE.search(g) or not re.fullmatch(r"[a-z0-9 '&-]+", g):
                continue
            if new >= max_new:
                break
            entries.append({"phrase": g, "searches": None, "competition": None, "seen": 1, "source": "autocomplete",
                            "needs": [w for w in g.split() if w not in SMALL and len(w) > 3][:2]})
            new += 1
        added += new
    bank["autocomplete_checked"] = dt.date.today().isoformat()
    return added


def learn_search_terms(bank, rows, min_views=2):
    """Credit the search terms that brought us views (YouTube Analytics rows {insightTrafficSourceDetail, views})."""
    credited = []
    every = [(a, e) for a, es in (bank.get("areas") or {}).items() for e in es] + \
            [("general", e) for e in bank.get("general") or []]
    for r in rows or []:
        term = (r.get("insightTrafficSourceDetail") or "").strip().lower()
        views = int(r.get("views") or 0)
        if not term or views < min_views:
            continue
        tw = words(term)
        hit = None
        for area, e in every:
            pw = words(e["phrase"])
            if pw and pw <= tw:
                if hit is None or len(pw) > len(words(hit[1]["phrase"])):
                    hit = (area, e)
        if hit:
            hit[1]["earned"] = int(hit[1].get("earned") or 0) + views
            credited.append((term, hit[1]["phrase"], views))
        elif (2 <= len(term.split()) <= 6 and views >= NEW_MIN_VIEWS and term.isascii() and MONEY.search(term)
              and not NOISE.search(term)):
            bank.setdefault("general", []).append({"phrase": term, "searches": None, "competition": None,
                                                   "earned": views, "source": "our search traffic",
                                                   "needs": [w for w in term.split() if w not in SMALL][:2]})
            every.append(("general", bank["general"][-1]))
            credited.append((term, term, views))
    return credited


def learn_weekly(bank, rows):
    """The Analytics window (90 days) overlaps week to week, so credit only the views each term gained since the
    last run (kept in bank["search_seen"]). Sets bank["last_learned"] to [term, phrase, total views]."""
    seen = bank.setdefault("search_seen", {})
    grown, totals = [], {}
    for r in rows or []:
        t = (r.get("insightTrafficSourceDetail") or "").strip().lower()
        v = int(r.get("views") or 0)
        if not t:
            continue
        totals[t] = v
        if v - int(seen.get(t, 0)) > 0:
            grown.append({"insightTrafficSourceDetail": t, "views": v - int(seen.get(t, 0))})
        seen[t] = max(v, int(seen.get(t, 0)))
    credited = learn_search_terms(bank, grown, min_views=1)
    if credited:
        bank["last_learned"] = [[t, p, totals.get(t, v)] for t, p, v in credited]
    return credited
