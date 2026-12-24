# Wealth Code Shorts pipeline

Turns one JSON **spec** into a finished 1080x1920 Short: scenes animated on the
exact words of the voiceover, word-by-word captions, mixed audio, an automatic
layout check, and the upload metadata (title, description, tags, Facebook caption).

```
spec.json ──► timing (Google TTS | ElevenLabs | your mp3 | estimate) ──► scenes ──► QA ──► video.mp4 + meta.json
```

## Setup

```bash
pip install -r requirements.txt     # Pillow, pytest
# ffmpeg + ffprobe must be on PATH
python -m pytest -q                 # 86 tests
```

## Commands

```bash
python -m wcs check  specs/d07_price_99.json                 # validate + QA + contact sheet, no video
python -m wcs render specs/d07_price_99.json --estimate      # silent preview
python -m wcs render specs/d07_price_99.json --audio voice.mp3   # voice you made by hand
GOOGLE_TTS_API_KEY=... python -m wcs render specs/d07_price_99.json --google-tts   # Google voice
ELEVENLABS_API_KEY=... python -m wcs render specs/d07_price_99.json --elevenlabs   # generate the voice
```

Output goes to `out/<spec id>/`: `video.mp4`, `meta.json`, `timeline.json`,
`qa.json`, `sheet.jpg`. Rendering stops if QA finds an **error** (text off the
frame). Warnings (text under the Shorts UI, overlapping text) are listed;
add `--strict` to stop on those too.

### Timing modes
| mode | how scenes are timed | use |
|---|---|---|
| `--google-tts` | each scene synthesized separately (exact scene starts); words aligned inside each scene | production (default in GitHub) |
| `--elevenlabs` | exact per-character timestamps from the ElevenLabs `with-timestamps` API | production |
| `--audio file` | pauses in your file matched to the script's punctuation (best-fit alignment) | voices made by hand |
| `--estimate` | reading-speed estimate | previews |

Google voice settings go in the spec: `"voice": {"google": {"name": "en-US-Chirp3-HD-Charon", "rate": 1.0, "gap": 0.18}}`
(`rate` optional, `gap` = silence between scenes). Needs an API key restricted to the Cloud
Text-to-Speech API, stored as the GitHub secret `GOOGLE_TTS_API_KEY`.

The audio alignment was checked against hand-measured timings on three real
voiceovers (Days 2, 3, 5): every scene start matched within 0.35 s.

## YouTube upload

One-time, on your own computer (plain Python 3.10+, no packages needed):

```bash
python -m wcs auth-youtube client_secret.json
```

Pick **The Wealth Code** when Google asks which channel. It prints the values to
store as GitHub secrets: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`,
`YT_CHANNEL_ID`.

```bash
python -m wcs upload out/d07_price_99 --dry-run      # show the request, send nothing
python -m wcs upload out/d07_price_99 --unscheduled  # private test upload
python -m wcs upload out/d07_price_99                # private + publishAt from spec.publish
```

Every upload first checks the signed-in channel ID equals `YT_CHANNEL_ID` and
stops if not. Scheduled uploads also stop if a video with the same title is
already on the channel, so re-running a workflow never double-posts (`--force` overrides). In GitHub: **Actions → Publish Short → Run workflow**.

## Autopilot (daily, no manual work)

`.github/workflows/daily.yml` runs every day at 08:17 UTC (13:47 Sri Lanka) and
schedules the **next day's** Shorts at 05:30 and 22:30 Sri Lanka time. A second
run at 16:17 UTC (21:47 Sri Lanka) fills any slot the first run couldn't:

1. **Plan**: code rotates theme, topic area and hook style (least recently used),
   so videos don't look templated.
2. **Write**: Gemini (`gemini-3.8-flash`, falls back to `gemini-3.6-flash`) returns
   the script and scenes as JSON.
3. **Check**: word counts, hook length, cue words exist in their scene, no banned
   money claims or tickers, not similar to any past title on the channel, scene
   order differs from recent videos, layout QA on sampled frames.
4. **Review**: a second Gemini pass checks maths/facts, advice wording and hook
   strength (must score 7/10+). Problems go back for a rewrite, up to 4 rounds.
   If nothing passes, that slot publishes **nothing** and the run is marked failed
   (GitHub emails you).
5. **Voice, render, upload**: Google TTS → video → scheduled upload (channel
   safety check + duplicate-title guard).
6. **Facebook** (PAUSED 20 Dec 2026 - off unless `FB_ENABLED=1`): if `FB_ENABLED=1` and `FB_PAGE_ID` + `FB_PAGE_TOKEN` are set, the same video is uploaded as a
   Facebook Page Reel scheduled for the same minute (test mode: saved as a draft). A Facebook
   failure never undoes the YouTube upload; it marks the run failed so you get an email.
7. **Remember**: the script goes to `specs/auto/`, the topic to `data/history.json`.

A slot is skipped if any video is already scheduled within 90 minutes of it, so
hand-made videos always win.

```bash
python -m wcs daily --mode test        # one private video, no publish date, nothing recorded
python -m wcs daily                    # tomorrow 05:30 + 22:30 (Asia/Colombo)
python -m wcs daily --slots 07:00 --days-ahead 2
```

Secrets: `GEMINI_API_KEY` (optional - falls back to `GOOGLE_TTS_API_KEY` if that
key is also allowed to use the Generative Language API), `GOOGLE_TTS_API_KEY`,
and the four `YT_*` secrets. Override the model with the `GEMINI_MODEL` env var.

## Retention features (every Short)

* **Hook banner**: 2-5 punchy words (`meta.hook_text`, written by the AI) at the top from the first frame.
* **Progress bar** along the top edge.
* **Punch-in** zoom on every scene change (pairs with the whoosh) and a slow camera drift inside scenes.
* **Loop ending**: the last 0.25 s cross-fades into the first frame, so a replay feels seamless.
* The writer is told to put a new visual beat on screen every 2-4 seconds.

## Trending topics

The second video of each day is **timely**: `wcs/trends.py` reads Google Trends (US) and Google News
money headlines (no API key), keeps money topics (no stocks/crypto/politics/tragedies) and the writer
builds the video around the *timeless lesson* behind one of them - never quoting news facts it can't verify.

## Weekly long video (Sundays)

`.github/workflows/weekly-video.yml` (Sundays 09:17 Sri Lanka) takes this week's best public autopilot
Shorts (up to 10, most viewed first), re-renders them from their specs, and builds one 16:9 video:
blurred background, "Lesson 3 of 8" + title on the left, subscribe prompt on the right, intro and
outro cards with music, chapters in the description and a generated 1280x720 thumbnail. It is
scheduled for 18:30 on YouTube (added to "Weekly Money Recaps") and on the Facebook Page as a normal
video. Needs at least 3 public autopilot videos that week. Custom thumbnails need a phone-verified channel.

## Sequels of winners

Every daily run fetches fresh view counts for the autopilot's recent Shorts (`wcs/sequel.py`). A video is a
winner when, 2-21 days after going public, it has at least 2x the median views of the other recent Shorts
(and 300+ views), and - once retention data exists - it held viewers at least as well as usual. The first
slot of the day then becomes "Part 2" of it: same topic area and opening style, the next question a viewer
would ask, new numbers, "Part 2" in the title, and "Watch part 1: <link>" at the top of the description.
One sequel per winner (a winning Part 2 gets a Part 3), at most one every 2 days. History records
`sequel_of`.

## Monetization tracker (weekly report)

The Monday report has a "Road to monetization" section (`wcs/monetize.py`): subscribers, Shorts views in the
last 90 days and long-form watch hours in the last 12 months against the YouTube Partner Program targets
(today: 1,000 subs + 10M Shorts views or 4,000 hours; new applicants from 1 Feb 2027: 20M or 8,000), the
28-day pace and an estimated date, the early fan-funding tier, and Facebook Page followers (plus minutes
viewed if the token can read insights) against Facebook's usual 10,000 followers / 600,000 minutes.
Week-over-week changes come from `data/monetization.json`. Analytics figures are close to YouTube's
"qualified" counts; YouTube Studio > Earn is the official number.

## TikTok (drafts to the inbox)

Each daily Short is also sent to The Wealth Code's TikTok inbox as a draft (`wcs/tiktok.py`, Content Posting
API "Upload"). Open TikTok, tap the inbox notification, paste the caption from the run summary
("TikTok captions") and Post. Until TikTok audits the app, apps can't post publicly, so drafts are the route.

* App "Wealth Code Autopilot" on developers.tiktok.com, used in its **Sandbox** (target user the.wealth.code31).
  Secrets: TT_CLIENT_KEY / TT_CLIENT_SECRET (Sandbox credentials, key starts with `sbaw`) and
  TT_REFRESH_TOKEN (365 days) from the **TikTok sign-in** workflow.
* Return address, privacy policy and terms: public site https://lahiruvidu111.github.io/thewealthcode/
  (repo lahiruvidu111/thewealthcode).
* TikTok blocks new drafts while 5 are waiting in the inbox - post or delete them.
* If TikTok issues a new refresh token, the run fails on purpose and shows it in the summary: update the secret.
* **TikTok test** workflow: renders the Day 7 example and sends it as a draft (checks the connection).

## Title experiments (daily A/B tests)

Workflow **Title experiments** (`wcs/experiments.py`, daily 08:47 Sri Lanka) tests a new title on a live Short
against its original. The live title follows A B B A (one day each; A = original, B = new), so the slow daily
drop in views affects both titles equally. Views gained while a title is live count for that title. After the
4th day the new title is kept only if it got more views and the difference is real at 95% confidence (exact
binomial test); otherwise the original stays. Up to 2 tests run at a time, on public Shorts aged 7-60 days with
at least 20 views. Gemini writes the new title, which must follow the channel title rules (ends with a topic
hashtag and #shorts). If a title is edited by hand during a test, that test stops and nothing is touched.
Only the title changes; description, tags and category are sent back unchanged. State: `data/experiments.json`.
Run it by hand with mode `test` to see what it would do without changing anything.

Tags are also cleaned before every upload (`youtube.clean_tags`): no `#`, quotes or `< >`, no duplicates, and the
list is kept under YouTube's 500-character limit (when the list is too long, YouTube drops every tag).

## Channel growth basics

With the `youtube.force-ssl` permission (Actions -> **YouTube sign-in**, one time):

* the channel comments on each autopilot video once it is public, asking the video's closing question
  (the API can't pin comments - pin it in Studio if you want);
* every autopilot video is added to a public playlist for its topic area (created on first use);
* the channel description and keywords are set for finance search (`wcs/growth.py`).

Without that permission these steps are skipped and everything else keeps working.

## Music and sound effects

Every voiced render gets a background track and sound effects, both **synthesised in code**
(`wcs/audio.py`) - nothing downloaded, so no licences or Content ID claims.

* Music: soft lo-fi loop (electric piano, sub bass, light drums). Key, tempo, chords and drum pattern
  are picked from the video id, so videos don't all sound the same. It dips under the voice
  (-33 dBFS while words are spoken, -25 dBFS in pauses) and fades in/out.
* Effects follow the animation cues: whoosh on scene changes, thud on stamps, pop on cards/overlays,
  rising dings on checklist ticks, riser on counters/charts, cash on totals, coins on flows.
* Turn off per video with `"music": false` in the spec, or `--no-music` on the command line.

## The spec

The narration is the scenes' `say` texts joined with spaces. Each scene starts
when its first word is spoken. Any `*_at` field takes a cue: seconds, `"@word"`,
`"@word#2"` (2nd time it is said), `"start"` or `"end"`.

```json
{
  "id": "d07_price_99",
  "theme": "paper",
  "voice": {"google": {"name": "en-US-Chirp3-HD-Charon"}},
  "emphasis": ["nine", "ten"],
  "meta": {"title": "...", "description": "...", "tags": ["..."], "fb_caption": "..."},
  "publish": {"date": "2026-11-25", "time": "05:30", "tz": "Asia/Colombo"},
  "scenes": [
    {"type": "big_number", "say": "Nine ninety-nine is not nine dollars.",
     "params": {"value": 9.99, "prefix": "$", "decimals": 2},
     "overlays": [{"kind": "stamp", "text": "NOT $9", "tone": "bad", "at": "@not"}]}
  ]
}
```

Every scene also accepts `headline`, `tag` (pill above the headline),
`overlays` (stamp / badge / callout on cue), `character`
(`{"x","y","scale","mood","pose","mood_after","mood_at"}`) and `brand` (false hides
the channel name; the first scene hides it by default so the hook is clean).

### Scene types
| type | what it shows | key params |
|---|---|---|
| `story_text` | big lines appearing on cue | `lines[{text, at, tone, size}]` |
| `big_number` | number counting up | `value, from, prefix, suffix, decimals, count_at, label_top, label_bottom` |
| `versus` | two cards + verdict | `left/right{label,value,sub,tone}, highlight, highlight_at, verdict` |
| `checklist` | items ticking on cue | `items[{text, at}], style` |
| `line_chart` | linear vs compound growth, drawn to scale | `years, series[{label,tone,kind,monthly,rate}], note` |
| `bar_chart` | bars + threshold line | `bars[{label,value}], highlight, threshold{value,label,at}` |
| `statement` | bank statement / receipt | `rows[{name,amount}], highlight, highlight_at, total` |
| `tile_grid` | months/years lighting up + counter | `count, cols, labels, tile_text, per_tile, counter, total` |
| `progress` | cart / goal bar | `from, to, target, change_at, need_fmt, done_text` |
| `flow` | coins moving A → B + counter | `from{label,icon}, to{label,icon}, counter` |
| `phone_feed` | posts filling a phone | `posts, kind, counter_fmt, side_text` |
| `talk` | big character with speech/thought bubble | `bubble, bubble_at, mood, mood_after, pose, thought` |
| `cta` | closing question + arrow | `line1, line2, sub, sub_at` |

Icons for `flow`: bank, wallet, card, person, store, piggy.
Themes: `navy_gold`, `paper`, `mint`, `alert`, `dusk`. Tones: accent, good, bad, neutral, blue.

## Writing for retention (what this format is built for)
* 45–55 seconds, 110–140 words, 7–9 scenes: hook → setup → how it works → worked
  numbers → what it adds up to → the fix → takeaway → question. Never rushed or cut off.
* The first frame already shows the most striking visual. No greeting, no logo.
* Rotate themes and scene types so videos don't look templated.
* Educational framing, never personal advice; the description gets
  "Not financial advice" added automatically.

## Roadmap
1. ✅ Engine: spec → timed, captioned, QA'd video (this step)
2. ✅ YouTube upload (scheduled, channel safety check) + Facebook Page Reels (scheduled)
3. ✅ Autopilot: AI-written scripts, 2 Shorts/day
4. ✅ Weekly report (Mondays): YouTube numbers emailed as an issue + `data/performance.json`;
   the planner favours hook styles / topic areas / looks with the best % viewed (60%), and keeps
   rotating the rest of the time so new ideas are still tested

## Extra YouTube channels (Country Clash)

The PC studio runs this same code (Windows: `resvg_py` draws the flags, workers start with `spawn`). Whichever runs second,
the PC or this workflow, finds the Short already scheduled on YouTube and stops, so the workflow is a backup for missed days.

`data/channels.json` lists extra YouTube channels that reuse the pipeline with their own topic, sign-in, history
(`data/history_<key>.json`) and series playlist. Nothing there touches the main channel, Facebook or TikTok.

**Country Clash** (`clash`) compares two countries on one topic a day, using real numbers from the free
World Bank Open Data API (`wcs/countries.py`). The writer gets a fact sheet and every figure in the script is
checked against it; flags are drawn crisp from `fonts/flags` (flag-icons, MIT).

Setup, once: run the **Country Clash** workflow with task `signin` (paste the address from the Google consent
page after choosing the Country Clash channel). It saves `CLASH_YT_REFRESH_TOKEN` and `CLASH_YT_CHANNEL_ID`
and sets the channel description. Then run task `shorts`, mode `test` for one private test upload. After that
it schedules one Short a day at 05:30 Sri Lanka time (7:00 PM US Eastern the evening before).
