"""AI script writer: Gemini writes a spec, code checks it, Gemini reviews it.

  plan  -> code picks the theme, topic area and hook style (rotation, so
           videos don't look templated)
  write -> Gemini returns the script + scenes as JSON
  check -> spec loads, word counts, cue words exist, no repeats of past
           topics, no banned money claims, layout QA on sampled frames
  review-> a second Gemini pass checks facts/maths, advice wording, hook
  retry -> problems are sent back for a rewrite (up to `attempts` rounds)

If no attempt passes, WriterError is raised and nothing is published.
"""
from __future__ import annotations

import json
import os
import random
import re

from . import spec as specmod
from .canvas import THEMES
from .timing import norm

CATEGORIES = [
    "spending psychology and marketing tricks", "debt and credit cards", "saving habits",
    "compound interest and investing basics", "bank fees and how banks make money", "inflation and prices",
    "budgeting systems", "big purchases (cars, phones, houses)", "money myths", "subscriptions and hidden costs",
    "income and side income basics", "emergency funds and insurance basics", "scams and money safety",
]
HOOKS = [
    "a shocking number on screen in the first second",
    "two people, the same money, two different choices - and a big gap at the end",
    "a quick story about one person and one decision",
    "a 'what happens if...' scenario with a big number",
    "a side-by-side comparison (choice A vs choice B)",
    "a myth stated, then busted",
    "a direct question the viewer can't ignore",
]
# The Wealth Code's own Shorts open on a PERSON and their NUMBER (audit, Dec 2026: ~70 % of feed viewers swiped before
# engaging; the Shorts that opened on "your raise" / "your budget" held best, and animated "same salary, different
# choice" stories are breaking out in the niche). Other Pages keep the general HOOKS.
PERSON_HOOKS = [
    "one named person and their money number in the first sentence, then the twist (e.g. 'Sam got a $5,000 raise and lost money.')",
    "two named people, the same money, two different choices - and a big gap at the end",
    "the same paycheck, two named people: who ends up richer?",
    "one named person, one everyday decision, and exactly what it cost them",
    # formats breaking out on big finance Shorts channels (Apify research, Dec 2026): a famous brand, then-vs-now
    # prices, cost-vs-price and "where do you rank" benchmarks. Each still opens on a person and a number.
    "BRAND STORY: one named person at a famous brand everyone knows (e.g. Costco, McDonald's, Starbucks, Netflix,"
    " Amazon), their money number, then how that business really makes its money",
    "THEN vs NOW: one named person and what an everyday item cost back then vs now (say the year), and what that"
    " gap means for their money",
    "COST vs PRICE: one named person pays $X for an everyday item, then roughly what it costs to make and where the"
    " rest of their money goes",
    "WHERE DO YOU RANK: one named person's net worth or income at their age, roughly where that ranks (top 50, 25 or"
    " 10 percent), and the one habit that moves them up",
]
_MONEY_AREAS = ["saving habits", "compound interest and investing basics", "income and side income basics",
                "emergency funds and insurance basics", "debt and credit cards", "budgeting systems", "money myths"]
# the formats above only make sense in some topic areas (plan() pairs them only there)
HOOK_AREAS = {
    PERSON_HOOKS[4]: ["spending psychology and marketing tricks", "subscriptions and hidden costs",
                      "bank fees and how banks make money", "big purchases (cars, phones, houses)", "money myths",
                      "inflation and prices"],
    PERSON_HOOKS[5]: ["inflation and prices", "big purchases (cars, phones, houses)", "saving habits",
                      "compound interest and investing basics", "money myths"],
    PERSON_HOOKS[6]: ["spending psychology and marketing tricks", "inflation and prices",
                      "subscriptions and hidden costs", "big purchases (cars, phones, houses)"],
    PERSON_HOOKS[7]: _MONEY_AREAS,
}
# fact rules for those formats: real brands and real history need care
HOOK_RULES = {
    PERSON_HOOKS[4]: "Name ONE real, widely known brand in the hook and the title. Use only well-known, widely "
                     "reported facts about how it makes money (e.g. membership fees, the drinks are the profitable "
                     "item) and say 'roughly' for any number. Never accuse the company of wrongdoing and never state "
                     "its current prices as fact.",
    PERSON_HOOKS[5]: "Use well-known approximate past prices with the year and say 'about' (e.g. 'about $1 in "
                     "1990'). Say 'back then' or 'years ago' once. If you are not sure of a real figure, pick a "
                     "different everyday item.",
    PERSON_HOOKS[6]: "Use rough, widely cited cost splits and say 'roughly' or 'about'. The item can be generic (a "
                     "coffee, a bottle of water) or famous; never claim a company's exact margins.",
    PERSON_HOOKS[7]: "Use rough, widely cited US benchmarks and say they are approximate ('about', 'roughly'). Say "
                     "'net worth' or 'income' and the person's age in the first sentence.",
}
PERSON_RE = re.compile(r"\b(I|I'm|I've|my|me|you|your|you're|he|she|his|her|him|they|their)\b", re.I)
NOT_NAMES = {"the", "a", "an", "this", "that", "these", "those", "what", "why", "how", "when", "if", "every", "most",
             "some", "most", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "it", "there",
             "here", "imagine", "same", "just", "never", "always", "only", "but", "and", "so", "now", "today", "banks",
             "stores", "credit", "debt", "money", "prices", "inflation"}


def has_person(text):
    """a pronoun (I / you / she ...) or a capitalised word that is not an ordinary sentence opener (a first name)"""
    if PERSON_RE.search(text):
        return True
    return any(w[0].isupper() and w.lower() not in NOT_NAMES and w.isalpha() for w in re.findall(r"[A-Za-z']+", text))
BANNED = ["guaranteed", "guarantee", "risk-free", "risk free", "get rich", "you should buy", "you should invest in",
          "double your money", "100% safe", "can't lose", "cannot lose", "financial advisor", "not a scam"]
TICKER = re.compile(r"(?<![\w.])\$[A-Z]{2,5}\b")
CUE_KEYS = re.compile(r"(_at|^at|^until)$")

SCENE_GUIDE = """\
SCENE TYPES (type: what it shows; params)
- story_text: big lines appearing on cue. params: lines [{text, at, tone, size}], y. Lines <= 26 characters, size 70-90, 2-3 lines.
- big_number: number counting up. params: value (number), from, prefix, suffix, decimals, count_at, count_dur, label_top, label_bottom, label_bottom_at, tone, size (150-230), y. Labels <= 30 chars.
- versus: two cards + highlight. params: left/right {label, value, sub, tone}, left_at, right_at, highlight ('left'|'right'), highlight_at, verdict {text, tone, at}. label/value <= 12 chars, sub <= 16 chars.
- checklist: items ticking on cue. params: items [{text, at}] (2-4 items, <= 26 chars each), style 'check'|'cross'.
- line_chart: growth drawn to scale. params: years (5-40), series [{label, tone, kind 'linear'|'compound', monthly (number), rate (yearly %, e.g. 8)}] (1-2 series), draw_at, prefix, note (<= 40 chars).
- bar_chart: bars + optional threshold. params: title (<= 30 chars), bars [{label (<= 8 chars), value}] (3-6 bars), highlight (index), prefix, suffix, show_values (bool), grow_at, threshold {value, label, at}, note.
- statement: bank statement / receipt. params: title, rows [{name (<= 18 chars), amount (string like "$4.99")}] (3-5 rows), highlight (index), highlight_at, total {label, amount, at, tone}.
- tile_grid: tiles lighting up (months/years). params: count (6-24), cols (3-6), labels (list) or label_fmt like 'M{i}', tile_text, tone, fill_at, per_tile (number), counter {label, prefix, suffix}, total {text, at}.
- progress: cart / goal bar. params: title, from, to, target (numbers), prefix, change_at, need_fmt 'Add {need} more', done_text.
- flow: coins moving A -> B with counter. params: from {label, icon}, to {label, icon} (icons: bank, wallet, card, person, store, piggy), coins, start_at, end_at, counter {from, to, prefix, label, tone}.
- phone_feed: posts filling a phone. params: posts (3-6), kind 'shoe'|'bag'|'dot', fill_at, counter_fmt 'x{n}', side_text (<= 20 chars).
- talk: big cartoon character with a bubble. params: mood, mood_after, mood_at, bubble (<= 40 chars), bubble_at, pose ('idle'|'wave'|'shrug'|'point'|'hold'), thought (bool).
- cta: closing question. params: line1 (<= 16 chars), line2 (<= 18 chars), sub (default 'Comment below'), sub_at.

EVERY SCENE may also have: headline (<= 24 chars), tag (pill above headline, <= 14 chars),
overlays [{kind 'stamp'|'badge'|'callout', text (<= 16 chars), sub, tone, at, until, x (200-880), y (650-1300)}],
character {x (300-820), y (1300-1450), scale (0.8-1.2), mood, mood_after, mood_at, pose} - only on story_text or
big_number scenes (their lower half is empty; never on talk, which has its own character).
Moods: neutral, happy, sad, unsure, shock. Tones: accent, good, bad, neutral, blue.

CUES: any field ending in _at (and overlay at/until) is "@word" where word is spoken IN THAT SAME SCENE's "say"
(use "@word#2" for the 2nd time it's said). Use plain words as cues, never numbers. Seconds (e.g. 0.5) also work.
LAYOUT: 1080x1920 frame. Captions are drawn automatically at the bottom; keep visuals above y=1450.
"""


ILLUSTRATED_GUIDE = """
VISUAL STYLE FOR THIS VIDEO: ILLUSTRATED. Every scene is shown as a full-screen cartoon illustration, with the
narration as big captions and one big title at the top for the whole video. Scene graphics are NOT drawn, so
params can be {} and overlays/character are not needed (the scene type still has to be a valid one).
- image_prompt (EVERY scene): 8-20 words describing ONE simple picture: one main subject (a person, an object or
  a place) with a clear emotion or action, e.g. "a shocked young man staring at a long restaurant bill" or
  "a giant smiling bank building swallowing gold coins". No text, numbers, logos or brand names in the picture.
  Avoid hands doing detailed things, and anything that needs readable writing (calendars, receipts, bills,
  phone or computer screens, signs, charts) - the picture can't draw letters or numbers. When a person appears, use the same character: "a young man in a blue hoodie".
  Make the first scene's picture the most eye-catching.
- headline (optional, <= 22 chars): a pill on screen for that scene's key fact or number, e.g. "$1,200 A YEAR".
- title_text: the big on-screen title for the whole video, 3-7 words, max 40 characters, curiosity, no emoji,
  e.g. "WHY YOUR BUDGET KEEPS FAILING". It is also what people see in the Shorts grid.
"""
ILLUSTRATED_KEYS = " Also title_text, and image_prompt in every scene."

EMOJI_GUIDE = """
VISUAL STYLE FOR THIS VIDEO: EMOJI POP. Every scene is a full-screen bright colour background with ONE huge emoji
as the picture, the narration as big captions, one big title at the top for the whole video and a pill with the
scene's key fact. Scene graphics are NOT drawn, so params can be {} and overlays/character are not needed (the
scene type still has to be a valid one).
- emoji (EVERY scene): exactly ONE standard emoji that shows the scene's idea at a glance, e.g. "💳" for a card,
  "🏦" for a bank, "📈" for growth, "😱" for a shock, "🛒" for shopping, "⏳" for time. No two neighbouring scenes
  with the same emoji. Scene 1 gets the most striking one. No flags, no skin-tone or joined sequences.
- headline (most scenes, <= 22 chars): the key number or fact for that scene, e.g. "$1,248 A YEAR" - it must ADD
  to what is said, not repeat the sentence.
- title_text: the big on-screen title for the whole video, 3-7 words, max 40 characters, curiosity, no emoji,
  e.g. "WHY YOUR BUDGET KEEPS FAILING". It is also what people see in the Shorts grid.
"""
EMOJI_KEYS = " Also title_text, and emoji in every scene."

HYBRID_GUIDE = """
VISUAL STYLE FOR THIS VIDEO: HYBRID. The scenes are drawn exactly as described above (numbers, cards, charts,
checklists) on a bright colour background, and a big 3D emoji fills the empty space below the drawing.
- emoji (EVERY scene): exactly ONE standard emoji that shows the scene's idea at a glance, e.g. "💳" card,
  "🏦" bank, "📈" growth, "😱" shock, "🛒" shopping, "⏳" time, "💡" fix. No two neighbouring scenes with the same
  emoji. No flags, skin tones or joined sequences.
- Do NOT use the talk scene type and do NOT add character blocks - the emoji replaces the cartoon character.
- Keep each drawing compact (it sits in the top half) so the emoji has room below it.
"""
HYBRID_KEYS = " EVERY scene object must also have an \"emoji\" key with one emoji, e.g. {\"type\": \"big_number\", \"emoji\": \"💳\", ...}."

# Fallback pictures when the model leaves out or garbles a scene's emoji: first keyword found in the narration wins.
EMOJI_KEYWORDS = [
    ("bank", "🏦"), ("card", "💳"), ("credit", "💳"), ("debt", "⛓️"), ("loan", "🧾"), ("interest", "📈"),
    ("invest", "📈"), ("stock", "📈"), ("grow", "🌱"), ("compound", "🌱"), ("save", "🐷"), ("saving", "🐷"),
    ("emergency", "🛟"), ("insurance", "🛡️"), ("tax", "🧾"), ("fee", "💸"), ("cost", "💸"), ("price", "🏷️"),
    ("inflation", "🎈"), ("shop", "🛒"), ("grocer", "🛒"), ("store", "🏬"), ("subscription", "🔁"),
    ("phone", "📱"), ("car", "🚗"), ("house", "🏠"), ("home", "🏠"), ("rent", "🏠"), ("food", "🍔"),
    ("coffee", "☕"), ("gas", "⛽"), ("time", "⏳"), ("year", "📅"), ("month", "📅"), ("scam", "🚨"),
    ("brain", "🧠"), ("habit", "🔁"), ("fix", "💡"), ("rule", "💡"), ("budget", "📊"), ("income", "💼"),
    ("job", "💼"), ("rich", "💎"), ("broke", "🪫"), ("trap", "🪤"), ("secret", "🤫"), ("comment", "💬"),
    ("?", "🤔"),
]


def fill_emoji(raw_spec):
    """Give every scene a drawable emoji (hybrid/emoji styles): keep the model's if valid, else pick one from
    the narration; never the same as the scene before. Returns how many were filled in."""
    from . import images
    if raw_spec.get("style") not in ("hybrid", "emoji") or not images.emoji_available():
        return 0
    n, prev = 0, None
    pool = ["💰", "📈", "💡", "🤔", "🔥", "⭐"]
    for s in raw_spec.get("scenes") or []:
        e = (s.get("emoji") or "").strip()
        if images.is_emoji(e) and e != prev:
            prev = e
            continue
        say = (s.get("say") or "").lower()
        pick = next((em for k, em in EMOJI_KEYWORDS if k in say and images.is_emoji(em) and em != prev), None)
        pick = pick or next(em for em in pool if em != prev and images.is_emoji(em))
        s["emoji"] = pick
        prev = pick
        n += 1
    return n


class WriterError(RuntimeError):
    pass


# ---------------------------------------------------------------- planning
MIN_GAP = {"theme": 2, "category": 4, "hook": 2}  # don't reuse within this many of our recent videos
# vidIQ, Dec 2026: "Wealth Psychology" Shorts average 223 views vs 133-143 for the rest, and the channel's two best
# Shorts (decoy pricing 718, restaurant menu trick 84) are spending-psychology stories - so about half the main
# channel's videos go there (never two in a row; the writer's repeat check keeps the angles fresh).
FOCUS, FOCUS_SHARE = "spending psychology and marketing tricks", 0.5
EXPLOIT = 0.6  # chance of picking the best-performing fresh option (else rotate: least recently used)


def plan(history, rng=None, slot_index=0, performance=None, categories=None, hooks=None):
    """Pick theme, topic area and hook style.

    Rotation keeps videos varied (nothing reused within MIN_GAP videos). Once the weekly report has
    data (data/performance.json), options that held viewers best are chosen more often (EXPLOIT),
    while the rest of the time the least recently used option is tried, so new ideas still get tested.
    """
    rng = rng or random.Random()
    recent = [h for h in history if h.get("theme") or h.get("hook")][-30:]  # our own videos only
    perf_all = performance or {}

    def pick(options, key):
        used = [h.get(key) for h in recent]  # oldest .. newest

        def age(o):
            for k, u in enumerate(reversed(used)):
                if u == o:
                    return k
            return 10 ** 6  # never used

        fresh = [o for o in options if age(o) >= MIN_GAP[key]] or list(options)
        perf = perf_all.get(key) or {}
        proven = [o for o in fresh if (perf.get(o) or {}).get("n", 0) >= 2]
        if proven and rng.random() < EXPLOIT:
            return max(proven, key=lambda o: perf[o]["score"])
        best = max(age(o) for o in fresh)
        return rng.choice([o for o in fresh if age(o) == best])

    theme = pick(sorted(THEMES), "theme")
    category = pick(categories or CATEGORIES, "category")
    if not categories and FOCUS not in [h.get("category") for h in recent[-1:]] and rng.random() < FOCUS_SHARE:
        category = FOCUS
    hook_opts = [h for h in (hooks or HOOKS) if h not in HOOK_AREAS or category in HOOK_AREAS[h]]
    return {"theme": theme, "category": category, "hook": pick(hook_opts, "hook"), "slot_index": slot_index}


def _example():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "specs", "d07_price_99.json")
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except OSError:
        return "{}"
    m = raw.get("meta", {})
    if raw.get("scenes"):  # the example opens the way our hooks must: a person and their number
        raw["scenes"][0]["say"] = "Sam paid $9.99. His brain did not see ten dollars."
    ex = {"topic": "why prices end in .99 (charm pricing)", "title": m.get("title"),
          "description": m.get("description"), "tags": m.get("tags"), "fb_caption": m.get("fb_caption"),
          "emphasis": raw.get("emphasis"), "scenes": raw.get("scenes")}
    return json.dumps(ex, ensure_ascii=False, indent=1)


FINANCE_INTRO = ('You write YouTube Shorts scripts for "The Wealth Code", a personal-finance education channel.\n'
                 'Audience: young adults worldwide, English. Goal: viewers watch to the end.')
FINANCE_ARC = '- Follow this arc, one scene per beat (5-7 scenes in all), fast but complete:\n  1. HOOK (scene 1): max 10 words. A PERSON and their NUMBER in the first sentence: a first name (or "I"/"you")\n     plus a dollar figure, then the twist, e.g. "Sam got a $5,000 raise and lost money." No greeting, no channel\n     name, no "did you know", no topic label as the opener.\n  2. SETUP + HOW IT WORKS: the everyday situation and the mechanism behind it, in plain words.\n  3. THE NUMBERS: one concrete worked example with simple maths the viewer can check.\n  4. THE TWIST: what it adds up to over a year or ten years.\n  5. THE FIX: one simple, practical habit (educational, not personal advice).\n  6. CTA (last scene): a question that invites comments.\n'
FINANCE_SAFETY = '- Use round, realistic example numbers in US dollars and say they are examples where it matters.\n- Educational only: explain how money works. Never tell the viewer to buy/sell a specific stock, coin or product,\n  never promise returns, never say "guaranteed". No real company is accused of anything.\n- Don\'t overgeneralise: fees and practices vary, so say "some banks", "many stores", "a typical card" -\n  never imply every bank or company does it. Example fee amounts must be realistic for the US.\n'


BASE_TAGS = '"personal finance", "money tips", "usa"'


def _kit(p):
    """Wording that depends on the page: the finance channel's built-ins, or a niche profile (wcs/niches.py)."""
    n = p.get("niche")
    if not n:
        return {"intro": FINANCE_INTRO, "arc": FINANCE_ARC, "safety": FINANCE_SAFETY, "cats": CATEGORIES,
                "desc_tags": "#shorts #money #personalfinance", "ex_title": "credit card minimum payment trap",
                "ex_fb": "Credit card minimum payment trap: why paying only the minimum can keep you in debt for years.",
                "disclaimer": "Not financial advice.", "desc_for": "US viewers", "base_tags": BASE_TAGS}
    return {"intro": n["intro"], "arc": n["arc"], "safety": n["safety"], "cats": n["categories"],
            "desc_tags": n["desc_tags"], "ex_title": n["ex_title"], "ex_fb": n["ex_fb"],
            "disclaimer": n["disclaimer"], "desc_for": n.get("desc_for", "US viewers"),
            "base_tags": n.get("base_tags", BASE_TAGS)}


def build_prompt(p, history, feedback=None):
    K = _kit(p)
    K["end_line"] = f'; end with "{K["disclaimer"]}"' if K["disclaimer"] else ""
    K["title_rule"] = (
        'title (<= 65 chars INCLUDING hashtags; STORY-FIRST: the person and their number with the twist, then the plain\n'
        'search phrase in brackets, e.g. "Sam Got a $5,000 Raise and Lost Money (Bracket Creep) #shorts" or\n'
        '"Same Paycheck, 2 Choices: Who Gets Richer? (Index Funds) #shorts"; no emoji; END with #shorts and use at most\n'
        '1 other hashtag - fewer hashtags leave room for the words people read in the feed)') if not p.get("niche") else (
        'title (<= 65 chars INCLUDING hashtags; SEARCH-FIRST: start with the plain phrase a person would type into YouTube for this topic, e.g.\n'
        f'"{K["ex_title"]}"; then a curiosity twist. Don\'t open with "The Hidden",\n'
        '"The True", "Why You" or "What If" every time; a number or a dollar figure helps; at most 1 emoji; END the title with\n'
        '#shorts plus 1 topic hashtag, e.g. "... #scams #shorts")')
    past = "\n".join(f"- {h.get('title')} ({h.get('topic', '')})" for h in history[-80:]) or "- (none yet)"
    if p.get("trend_options"):
        opts = "\n".join(f"  - {t}" for t in p["trend_options"])
        topic_block = (
            "- This one is TIMELY. People are currently reading/searching about:\n" + opts + "\n"
            "  Pick the ONE that best fits a personal-finance lesson and build the video around the timeless money\n"
            "  lesson behind it (how it works, what it really costs, one habit). Name the current topic in the hook.\n"
            "  Do NOT state specific news facts, figures, dates or company names from these headlines - use only\n"
            "  general, verifiable money knowledge with your own round example numbers.\n"
            f"  If none of them fit, use this topic area instead: {p['category']}.\n")
    elif p.get("sequel"):
        q = p["sequel"]
        topic_block = (
            f"- This is PART {q['part']} of our video \"{q['title']}\", which did much better than usual - viewers\n"
            "  want more of it. Part 1 said:\n"
            f"  \"{q['narration'] or q['topic']}\"\n"
            "  Answer the natural NEXT question a viewer would ask after Part 1 (go deeper, the next step, the\n"
            "  common mistake, or the surprising flip side). Same topic, NEW information and new example numbers -\n"
            "  never repeat Part 1's points. It must still make complete sense to someone who never saw Part 1.\n"
            f"  Title: put \"Part {q['part']}\" in it (e.g. \"... (Part {q['part']})\"). Hook: you may open with\n"
            f"  \"Part {q['part']}:\" but the surprise must come in the same sentence. The rule about not resembling\n"
            "  past videos does not apply to Part 1, only to the others.\n")
    elif p.get("facts"):
        from .countries import facts_block
        topic_block = facts_block(p["facts"])
    else:
        topic_block = f"- Topic area: {p['category']}. Pick a specific, concrete, surprising angle inside it.\n"
    prompt = f"""{K["intro"]}

Write ONE new Short.
{topic_block}- Opening style: {p['hook']}.
{("- " + HOOK_RULES[p['hook']] + chr(10)) if p['hook'] in HOOK_RULES else ""}- Must NOT repeat or closely resemble any past video:
{past}

SCRIPT RULES
- 65-90 words total, 5-7 scenes, about 25-35 seconds spoken. One story, one idea, no filler: short Shorts that
  are watched to the end beat long ones that are swiped away.
{K["arc"]}- Each scene's narration should be 8-16 words.
- Scene 1 must SHOW the hook from the very first frame: type big_number, versus or flow (never story_text,
  talk or cta), with its key number or comparison visible at once (cue it at 0 or at the first word). No tag or
  headline on scene 1 - the picture and the spoken words are the hook.
- Keep the screen moving: in every scene give at least one element an *_at cue or an overlay, so something
  new appears every 2-4 seconds (a stamp, a number, a ticked item, a highlighted card).
- hook_text: 2-5 punchy words (max 28 characters) drawn big at the top of scene 1. It must ADD to the spoken hook
  (the stakes or the number), never repeat its words: if scene 1 says "Overdraft protection costs more than you
  think", hook_text is "$35 PER SWIPE", not "OVERDRAFT PROTECTION". No emoji.
- Plain spoken English, short sentences. Numbers must be correct; show simple maths so a viewer can check it.
- Interest maths (the reviewer rejects unrealistic figures): one month of card interest = balance x APR / 12
  (e.g. $1,000 at 24% APR = about $20 a month, not $60). Minimum payments on a card take years, not 12 months.
  Keep every figure consistent from scene to scene: who paid, who received, and what is still owed.
{K["safety"]}- Last scene is type "cta" with a question that invites comments.
- Use varied scene types; no two consecutive scenes of the same type.

{SCENE_GUIDE}
{ILLUSTRATED_GUIDE if p.get("style") == "illustrated" else EMOJI_GUIDE if p.get("style") == "emoji" else HYBRID_GUIDE if p.get("style") == "hybrid" else ""}OUTPUT: only a JSON object (no markdown) with keys:
topic (short), category (copy exactly one of: {" | ".join(K["cats"])}),
trend (the current topic you used, or ""), hook_text,
{K["title_rule"]},
description (400-900 chars: line 1 = one keyword-rich sentence saying exactly what the Short explains and for whom ({K["desc_for"]}), then 2-3 sentences of value using the topic words naturally, then a comment question, then 6-8 relevant
hashtags incl. {K["desc_tags"]}), tags (12-16 tags: the main keyword phrase, 3-4 long-tail questions
people ask, related terms, {K["base_tags"]}),
fb_caption (Facebook Reel caption, 250-600 chars, search-first: the first 120 chars - all that shows before "See more" -
must hold the main keyword phrase people search on Facebook plus the hook, e.g. "{K["ex_fb"]}"; then 2-3 plain sentences with the key numbers and related
terms, one specific comment question (invites a real answer), then 3-5 hashtags: the main keyword hashtag, 2-3 topic
hashtags, #reels; no #shorts; at most 1 emoji at the start{K["end_line"]}), emphasis (3-6 key words from the narration),
scenes (list of {{type, say, headline?, tag?, params, overlays?, character?}}).{ILLUSTRATED_KEYS if p.get("style") == "illustrated" else EMOJI_KEYS if p.get("style") == "emoji" else HYBRID_KEYS if p.get("style") == "hybrid" else ""}

EXAMPLE of the JSON format only (an older video; yours must be SHORTER - 65-90 words, 5-7 scenes - and follow
the arc above; do not copy its topic):
{_example()}
"""
    if feedback:
        prompt += f"\nYOUR PREVIOUS ATTEMPT:\n{feedback['json']}\n\nFIX ALL OF THESE PROBLEMS and return the full corrected JSON:\n"
        prompt += "\n".join(f"- {x}" for x in feedback["issues"])
    return prompt


REVIEW_PROMPT = """You are a strict editor for a short-video channel about {subject}. Review this script.

NARRATION (scene by scene):
{narration}

ON-SCREEN CONTENT (JSON):
{scenes}

Check:
1. Every number and calculation is correct and realistic; nothing misleading or overgeneralised
   (practices that vary must be framed as "some/many", not "all").
2. Educational framing only: no personal advice, no named stock/coin/product to buy, no promised returns.
3. Scene 1 hooks in the first second (a scenario, a "what if" or a surprising number - not a slow intro); the
   story flows and pays off; ends with a comment question.
4. What's on screen matches what's said in that scene.
5. The explanation is complete for its length: the WHY, one worked example and a fix before the question -
   short and tight, nothing confusing or cut off.

Reply with only JSON: {{"approve": true|false, "hook_score": 1-10, "issues": ["specific problem and fix", ...]}}
Approve only if there are no factual errors or advice problems and hook_score >= 7."""


# ---------------------------------------------------------------- checking
def extract_json(text):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("no JSON object in the answer")
    return json.loads(t[a:b + 1])


def _words(s):
    return re.findall(r"[A-Za-z0-9$%][\w$%.,'-]*", s)


def _keyset(s):
    stop = {"the", "a", "an", "is", "are", "you", "your", "why", "how", "what", "of", "to", "in", "on", "for",
            "and", "it", "this", "that", "with", "do", "does", "be"}
    return {w for w in (norm(x) for x in _words(s)) if w and w not in stop}


def similar(a, b, threshold=0.5):
    ka, kb = _keyset(a), _keyset(b)
    if not ka or not kb:
        return False
    return len(ka & kb) / len(ka | kb) >= threshold


def _cues(obj, path=""):
    """Yield (path, value) for every cue field in a scene."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str) and CUE_KEYS.search(k):
                yield f"{path}{k}", v
            else:
                yield from _cues(v, f"{path}{k}.")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _cues(v, f"{path}{i}.")


def _cue_ok(tok, spoken):
    word = norm(tok[1:].split("#")[0])
    return word in ("end", "start") or any(w == word or (len(word) >= 4 and w.startswith(word)) for w in spoken)


def fix_cues(raw_spec, log=None):
    """Drop cue fields whose word isn't spoken in their scene (the element then appears at its
    default time) instead of paying for a full rewrite. Returns the number removed."""
    removed = 0

    def walk(obj, spoken):
        nonlocal removed
        if isinstance(obj, dict):
            for k in list(obj):
                v = obj[k]
                if isinstance(v, str) and CUE_KEYS.search(k) and v.strip().startswith("@") \
                        and not _cue_ok(v.strip(), spoken):
                    del obj[k]
                    removed += 1
                else:
                    walk(v, spoken)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, spoken)

    for s in raw_spec.get("scenes") or []:
        if not isinstance(s, dict):
            continue
        spoken = [norm(w) for w in str(s.get("say", "")).split()]
        for key in ("params", "overlays", "character"):
            if s.get(key):
                walk(s[key], spoken)
    if removed and log:
        log(f"auto-fixed {removed} cue(s) that pointed at words not spoken in their scene")
    return removed


def to_spec(draft, p, spec_id, publish=None, voice=None):
    cats = (p.get("niche") or {}).get("categories") or CATEGORIES
    cat = draft.get("category") if draft.get("category") in cats else p["category"]
    return {
        "id": spec_id,
        "theme": "navy_gold" if p.get("style") in ("emoji", "hybrid") else p["theme"],  # gold reads on every bright background
        "style": p.get("style", "classic"),
        "voice": voice or {"google": {"name": "en-US-Chirp3-HD-Charon", "gap": 0.25}},
        "tail": 1.6,  # hold the closing question on screen after the last word
        "emphasis": draft.get("emphasis") or [],
        "publish": publish or {},
        "meta": {"title": draft.get("title", ""), "description": draft.get("description", ""),
                 "tags": draft.get("tags") or [], "fb_caption": draft.get("fb_caption", ""),
                 "topic": draft.get("topic", ""), "category": cat, "hook": p["hook"],
                 "hook_text": (draft.get("hook_text") or "").strip(),
                 "title_text": (draft.get("title_text") or "").strip(),
                 "trend": (draft.get("trend") or "").strip() if p.get("trend_options") else "",
                 **({"niche": p["niche"]["label"]} if p.get("niche") else {}),
                 **({"brand": p["niche"]["brand"]} if (p.get("niche") or {}).get("brand") else {})},
        "scenes": draft.get("scenes") or [],
    }


def check(raw_spec, history, layout=True):
    """Return a list of problems (empty = OK)."""
    issues = []
    try:
        sp = specmod.load(raw_spec)
    except specmod.SpecError as e:
        return [f"invalid spec: {e}"]
    m = raw_spec["meta"]
    title = (m.get("title") or "").strip()
    n_words = len(_words(sp.full_script))
    if not 60 <= n_words <= 95:
        issues.append(f"narration has {n_words} words; it must be 65-90 (25-35 seconds - cut every filler word)")
    if not 5 <= len(sp.scenes) <= 7:
        issues.append(f"{len(sp.scenes)} scenes; use 5-7 following the arc")
    if len(_words(sp.scenes[0].say)) > 12:
        issues.append("scene 1 hook is too long; max 10 words")
    drawn = raw_spec.get("style", "classic") in ("classic", "hybrid")  # drawn infographics (not a picture per scene)
    from . import images
    if raw_spec.get("style") == "hybrid" and images.emoji_available():  # no emoji renderer -> drawn scenes only
        prev = None
        for i, s in enumerate(raw_spec["scenes"]):
            e = (s.get("emoji") or "").strip()
            if not images.is_emoji(e):
                issues.append(f"scene {i + 1}: emoji must be exactly one standard emoji (got {e!r})")
            elif e == prev:
                issues.append(f"scene {i + 1}: same emoji as the scene before; pick a different one")
            prev = e
            if s.get("type") == "talk" or s.get("character"):
                issues.append(f"scene {i + 1}: no talk scenes or characters in this style - the emoji replaces them")
    if drawn and sp.scenes[0].type not in ("big_number", "versus", "flow"):
        issues.append("scene 1 must show the hook visually: use big_number, versus or flow")
    hook_words = {norm(w) for w in (m.get("hook_text") or "").split() if len(norm(w)) > 3}
    first_words = {norm(w) for w in sp.scenes[0].say.split()}
    if drawn and hook_words and len(hook_words & first_words) >= 2:
        issues.append("hook_text repeats the spoken hook; make it add the stakes or the number instead")
    if drawn and (raw_spec["scenes"][0].get("headline") or raw_spec["scenes"][0].get("tag")):
        issues.append("scene 1: remove headline and tag - the hook title is drawn at the top of scene 1")
    if sp.scenes[0].type == "cta":
        issues.append("scene 1 cannot be a cta")
    if sp.scenes[-1].type != "cta":
        issues.append("the last scene must be type cta")
    illustrated = raw_spec.get("style") in ("illustrated", "emoji")  # a picture per scene
    for i in range(1, len(sp.scenes)):
        if not illustrated and sp.scenes[i].type == sp.scenes[i - 1].type:
            issues.append(f"scenes {i} and {i + 1} are both {sp.scenes[i].type}; vary the scene types")
    if illustrated:
        tt = (m.get("title_text") or "").strip()
        if not tt or len(tt) > 44 or len(tt.split()) > 8:
            issues.append("add title_text: 3-7 words, max 40 characters (the big on-screen title)")
        prev = None
        for i, s in enumerate(raw_spec["scenes"]):
            if s.get("headline") and len(s["headline"]) > 26 and raw_spec.get("style") == "emoji":
                issues.append(f"scene {i + 1}: headline '{s['headline']}' is too long; max 22 characters")
            if raw_spec.get("style") == "emoji":
                e = (s.get("emoji") or "").strip()
                if not images.is_emoji(e):
                    issues.append(f"scene {i + 1}: emoji must be exactly one standard emoji (got {e!r})")
                elif e == prev:
                    issues.append(f"scene {i + 1}: same emoji as the scene before; pick a different one")
                prev = e
                continue
            ip = (s.get("image_prompt") or "").split()
            if not 4 <= len(ip) <= 30:
                issues.append(f"scene {i + 1}: add image_prompt (8-20 words, one simple picture)")
            if s.get("headline") and len(s["headline"]) > 26:
                issues.append(f"scene {i + 1}: headline '{s['headline']}' is too long; max 22 characters")
    for i, s in enumerate(sp.scenes):
        nw = len(_words(s.say))
        if nw > 20:
            issues.append(f"scene {i + 1} narration has {nw} words; max 16")
    if not title or len(title) > 70:
        issues.append("title missing or longer than 70 characters")
    tail_tags = re.findall(r"#\w+", title)
    own = not (m.get("niche") or "")  # The Wealth Code itself: story-first titles, person + number hooks
    if own:
        if not re.search(r"#shorts\s*$", title, re.I) or len(tail_tags) > 2:
            issues.append("title must end with #shorts and use at most 1 other hashtag")
        first = sp.scenes[0].say
        if not re.search(r"\d", first) or not has_person(first):
            issues.append("scene 1 must open on a PERSON and their NUMBER: a first name (or I/you) and a dollar "
                          "figure in the first sentence, e.g. 'Sam got a $5,000 raise and lost money.'")
    elif not re.search(r"#shorts\s*$", title, re.I) or not 2 <= len(tail_tags) <= 3:
        issues.append("title must end with #shorts plus 1 topic hashtag (2-3 hashtags total)")
    hook_text = (m.get("hook_text") or "").strip()
    if not hook_text:
        issues.append("add hook_text: 2-5 punchy words for the top banner")
    elif len(hook_text) > 28 or len(hook_text.split()) > 6:
        issues.append(f"hook_text '{hook_text}' is too long; max 28 characters, 2-5 words")
    desc = m.get("description") or ""
    if len(desc) < 300:
        issues.append("description too short: 400-900 chars, keyword sentence first, 6-8 hashtags at the end")
    elif len(re.findall(r"#\w+", desc)) < 4:
        issues.append("description needs 6-8 hashtags at the end (incl. #shorts)")
    tags = m.get("tags") or []
    if not 8 <= len(tags) <= 18 or sum(len(t) for t in tags) > 450:
        issues.append("use 12-16 tags (main keyword phrase, long-tail questions, related terms)")
    generic = not (m.get("niche") or "")  # the What If Facts / other Pages are allowed their own openers
    if generic and re.match(r"(the hidden|the true|why you|what if)\b", title, re.I):
        issues.append("title: lead with the searchable topic phrase, not 'The Hidden/The True/Why You/What If'")
    fb = (m.get("fb_caption") or "").strip()
    if not fb:
        issues.append("fb_caption missing")
    else:
        if len(fb) < 200:
            issues.append("fb_caption too short: 250-600 chars, keyword phrase in the first sentence")
        if not 3 <= len(re.findall(r"#\w+", fb)) <= 6:
            issues.append("fb_caption needs 3-5 hashtags at the end (incl. #reels)")
        if generic and re.match(r"\W*(the hidden|the true|why you|what if)\b", fb, re.I):
            issues.append("fb_caption: open with the searchable topic phrase, not a generic opener")
    text_all = " ".join([title, desc, m.get("fb_caption", ""), sp.full_script,
                         json.dumps(raw_spec["scenes"], ensure_ascii=False)]).lower()
    for b in BANNED:
        if b in text_all:
            issues.append(f"remove the phrase '{b}' (no promises / personal advice)")
    if TICKER.search(" ".join([title, desc, sp.full_script])):
        issues.append("no stock/crypto tickers")
    for h in history:
        old_t = h.get("title") or ""
        if old_t and (" ".join(old_t.split()).casefold() == " ".join(title.split()).casefold()
                      or similar(old_t, title)
                      or (h.get("topic") and m.get("topic") and similar(h["topic"], m["topic"], 0.6))):
            issues.append(f"too similar to a past video: '{old_t}'; choose a different angle")
            break
    seq = [s.type for s in sp.scenes]
    for h in ([] if illustrated else history[-6:]):
        if h.get("scene_types") == seq:
            issues.append("same scene sequence as a recent video; change the scene types or order")
            break
    # cue words must be spoken in their own scene
    for i, s in enumerate(raw_spec["scenes"]):
        spoken = [norm(w) for w in sp.scenes[i].say.split()]
        for path, v in _cues({k: s.get(k) for k in ("params", "overlays", "character") if s.get(k)}):
            tok = v.strip()
            if not tok.startswith("@"):
                continue
            word = norm(tok[1:].split("#")[0])
            if word in ("end", "start"):
                continue
            if not any(w == word or (len(word) >= 4 and w.startswith(word)) for w in spoken):
                issues.append(f"scene {i + 1}: cue {path}='{tok}' - that word is not in this scene's say")
    if issues or not layout:
        return issues
    # layout QA on sampled frames (estimated timing)
    from . import qa, timing
    from .render import Composer
    try:
        comp = Composer(sp, timing.estimate(sp))
        found = qa.check(comp)
    except Exception as e:  # bad params crash the renderer
        return [f"scene params could not be drawn: {type(e).__name__}: {e}"]
    for q in found[:12]:
        issues.append(f"layout: scene {q['scene'] + 1} {q['issue']}: '{q['text']}' - shorten or move it")
    return issues


def review(gem, raw_spec, subject="personal finance"):
    narration = "\n".join(f"{i + 1}. [{s['type']}] {s['say']}" for i, s in enumerate(raw_spec["scenes"]))
    scenes = json.dumps([{k: v for k, v in s.items() if k != "say"} for s in raw_spec["scenes"]],
                        ensure_ascii=False)
    try:
        res = extract_json(gem.ask(REVIEW_PROMPT.format(subject=subject, narration=narration, scenes=scenes)))
    except ValueError:
        return ["the editor could not read the script; rewrite it more clearly"]
    issues = [str(x) for x in (res.get("issues") or [])]
    score = res.get("hook_score") or 0
    try:
        score = float(score)
    except (TypeError, ValueError):
        score = 0
    if res.get("approve") is True and score >= 7:
        return []
    if score < 7:
        issues.append(f"hook scored {score:g}/10; make scene 1 more surprising and concrete")
    return issues or ["editor did not approve; make it clearer and more accurate"]


# ---------------------------------------------------------------- main entry
EVENT_REST = 3  # a live event (Christmas, CPI day...) leads at most one of the last 3 videos, else it repeats daily


def fresh_events(events, history):
    """Drop live events that one of the last EVENT_REST videos already covered (by label in its trend or title,
    or by the event's own angle as the recorded trend)."""
    recent = [f"{h.get('trend') or ''} {h.get('title') or ''}".casefold() for h in history[-EVENT_REST:]]
    keep = []
    for e in events or []:
        label = (e.get("label") or "").casefold()
        angle = (e.get("angle") or "").casefold()[:60]
        if any((label and label in r) or (angle and angle in r) for r in recent):
            continue
        keep.append(e)
    return keep


def write(gem, history, spec_id, publish=None, attempts=4, rng=None, slot_index=0, log=print, performance=None,
          trends=None, sequel=None, style="classic", niche=None, facts=None, events=None):
    if events:
        rested = fresh_events(events, history)
        if len(rested) < len(events):
            log("events resting (covered by a recent video): "
                + ", ".join(e.get("label") or e.get("kind", "?") for e in events if e not in rested))
        events = rested
    p = plan(history, rng, slot_index, performance, categories=(niche or {}).get("categories"),
             hooks=None if niche else PERSON_HOOKS)
    p["style"] = style
    if niche:
        p["niche"] = niche
    if facts:  # Country Clash: the topic and every statistic come from the fact sheet
        p["facts"] = facts
        p["category"] = facts["topic"]
    check_history = history
    if sequel and slot_index == 0:  # first video of the day: Part 2 of a recent winner
        p["sequel"] = sequel
        if sequel.get("category") in CATEGORIES:
            p["category"] = sequel["category"]
        if sequel.get("hook") in HOOKS:
            p["hook"] = sequel["hook"]  # the opening style that worked
        parent = " ".join((sequel.get("title") or "").split()).casefold()
        check_history = [h for h in history if " ".join((h.get("title") or "").split()).casefold() != parent]
    elif trends and slot_index == 1:  # second video of the day rides a current topic
        p["trend_options"] = list(trends)[:8]
    elif events and slot_index == 0 and not facts:  # a money event is live on the publish day (Fed, CPI, holidays)
        p["trend_options"] = [e["angle"] for e in events][:3]
        areas = [a for a in events[0].get("areas", []) if a in CATEGORIES]
        if areas and p["category"] not in areas:
            p["category"] = areas[0]
    log(f"plan: theme={p['theme']} | area={p['category']} | hook={p['hook']}"
        + (f" | timely ({len(p['trend_options'])} trends)" if p.get("trend_options") else "")
        + (f" | PART {sequel['part']} of '{sequel['title']}'" if p.get("sequel") else ""))
    feedback = None
    for n in range(1, attempts + 1):
        try:
            draft = extract_json(gem.ask(build_prompt(p, history, feedback)))
        except ValueError as e:
            feedback = {"json": "(unreadable)", "issues": [f"answer was not valid JSON ({e}); return only JSON"]}
            log(f"attempt {n}: not JSON")
            continue
        raw = to_spec(draft, p, spec_id, publish)
        fix_cues(raw, log)
        filled = fill_emoji(raw)
        if filled:
            log(f"filled in {filled} scene emoji")
        issues = check(raw, check_history)
        if facts:
            from .countries import check_numbers
            issues += check_numbers(raw, facts)
        if not issues and p.get("sequel") and f"part {p['sequel']['part']}" not in raw["meta"]["title"].lower():
            issues = [f"the title must contain 'Part {p['sequel']['part']}'"]
        if not issues:
            issues = review(gem, raw, (niche or {}).get("review") or "personal finance")
            stage = "review"
        else:
            stage = "checks"
        if not issues:
            log(f"attempt {n}: passed - '{raw['meta']['title']}'"
                + (f" (timely: {raw['meta']['trend']})" if raw["meta"].get("trend") else ""))
            p["category"] = raw["meta"]["category"]
            if facts:
                from .countries import description_footer, pair_key
                raw["meta"]["description"] = raw["meta"]["description"].rstrip() + "\n\n" + description_footer(facts)
                raw["meta"]["pair"] = pair_key(*facts["pair"])
            if p.get("sequel"):
                from .sequel import link_line
                q = p["sequel"]
                raw["meta"]["sequel_of"] = q["video_id"]
                raw["meta"]["description"] = link_line(q["video_id"], q["part"]) + "\n\n" + raw["meta"]["description"]
            return raw, p
        log(f"attempt {n}: {len(issues)} problem(s) at {stage}: " + " | ".join(issues[:6]))
        if p.get("trend_options") and any(i.startswith("too similar to a past video") for i in issues):
            p.pop("trend_options")  # the timely topic keeps landing on an angle already made: write an evergreen one
            log("dropping the timely topic for the next attempt: it keeps matching a past video")
        feedback = {"json": json.dumps(draft, ensure_ascii=False), "issues": issues}
    raise WriterError(f"no script passed the checks after {attempts} attempts; nothing published")
