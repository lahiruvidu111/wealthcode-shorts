"""Country Clash: real numbers for two countries, so the writer compares facts instead of guessing them.

Every video compares two countries on one topic area. The numbers come from the World Bank's free open-data
API (no key needed): https://datahelpdesk.worldbank.org/knowledgebase/articles/898581
The writer gets them as a fact sheet and must use only those numbers; check_numbers() rejects a script that
states a figure the fact sheet does not support.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
import re
import urllib.parse

API = ("https://api.worldbank.org/v2/country/{codes}/indicator/{indicator}?format=json&date={years}"
       "&per_page=2000")
YEARS = "2012:2030"
UA = {"User-Agent": "Mozilla/5.0 (compatible; wealthcode-shorts/1.0; +https://github.com/lahiruvidu111/wealthcode-shorts)",
      "Accept": "application/json"}
TIMEOUT = 40           # seconds per request (the API can be slow, but must never hang a run)
CACHE = os.path.join("data", "worldbank_cache.json")
CACHE_DAYS = 30        # refresh an indicator after this many days; older values are still used if the API is down
SOURCE = "World Bank Open Data"

# iso3, iso2 (flag file), short name (<= 12 chars, fits a versus card), full name
COUNTRIES = [
    ("USA", "us", "USA", "the United States"), ("CAN", "ca", "Canada", "Canada"),
    ("GBR", "gb", "UK", "the United Kingdom"), ("AUS", "au", "Australia", "Australia"),
    ("NZL", "nz", "New Zealand", "New Zealand"), ("IRL", "ie", "Ireland", "Ireland"),
    ("DEU", "de", "Germany", "Germany"), ("FRA", "fr", "France", "France"), ("ITA", "it", "Italy", "Italy"),
    ("ESP", "es", "Spain", "Spain"), ("PRT", "pt", "Portugal", "Portugal"), ("NLD", "nl", "Netherlands", "the Netherlands"),
    ("BEL", "be", "Belgium", "Belgium"), ("CHE", "ch", "Switzerland", "Switzerland"), ("AUT", "at", "Austria", "Austria"),
    ("SWE", "se", "Sweden", "Sweden"), ("NOR", "no", "Norway", "Norway"), ("DNK", "dk", "Denmark", "Denmark"),
    ("FIN", "fi", "Finland", "Finland"), ("POL", "pl", "Poland", "Poland"), ("GRC", "gr", "Greece", "Greece"),
    ("JPN", "jp", "Japan", "Japan"), ("KOR", "kr", "South Korea", "South Korea"), ("SGP", "sg", "Singapore", "Singapore"),
    ("ARE", "ae", "UAE", "the United Arab Emirates"), ("SAU", "sa", "Saudi", "Saudi Arabia"),
    ("IND", "in", "India", "India"), ("LKA", "lk", "Sri Lanka", "Sri Lanka"), ("BGD", "bd", "Bangladesh", "Bangladesh"),
    ("PHL", "ph", "Philippines", "the Philippines"), ("IDN", "id", "Indonesia", "Indonesia"),
    ("MYS", "my", "Malaysia", "Malaysia"), ("THA", "th", "Thailand", "Thailand"), ("VNM", "vn", "Vietnam", "Vietnam"),
    ("NGA", "ng", "Nigeria", "Nigeria"), ("KEN", "ke", "Kenya", "Kenya"), ("ZAF", "za", "South Africa", "South Africa"),
    ("EGY", "eg", "Egypt", "Egypt"), ("BRA", "br", "Brazil", "Brazil"), ("MEX", "mx", "Mexico", "Mexico"),
    ("ARG", "ar", "Argentina", "Argentina"), ("CHL", "cl", "Chile", "Chile"), ("COL", "co", "Colombia", "Colombia"),
    ("TUR", "tr", "Turkey", "Turkey"),
]
BY_ISO3 = {c[0]: c for c in COUNTRIES}

# Pairs people already argue about: friendly rivals and neighbours (no pairs in an armed conflict).
RIVALS = [
    ("USA", "CAN"), ("GBR", "FRA"), ("AUS", "NZL"), ("DEU", "FRA"), ("ESP", "PRT"), ("NOR", "SWE"), ("DNK", "SWE"),
    ("JPN", "KOR"), ("SGP", "MYS"), ("BRA", "ARG"), ("USA", "MEX"), ("GBR", "IRL"), ("ITA", "ESP"), ("NLD", "BEL"),
    ("CHE", "AUT"), ("FIN", "NOR"), ("IND", "LKA"), ("PHL", "IDN"), ("THA", "VNM"), ("NGA", "KEN"), ("ZAF", "NGA"),
    ("ARE", "SAU"), ("USA", "GBR"), ("CAN", "AUS"), ("CHL", "ARG"), ("COL", "MEX"), ("GRC", "TUR"), ("POL", "DEU"),
    ("IND", "BGD"), ("EGY", "TUR"), ("USA", "JPN"), ("GBR", "AUS"), ("LKA", "SGP"), ("PHL", "USA"), ("IND", "USA"),
]

# label for the writer, unit, how to say it. "kind": money (US$), pct, years, count, per100, km2, rate
INDICATORS = {
    "NY.GDP.PCAP.CD": ("GDP per person (current US dollars)", "money"),
    "NY.GDP.PCAP.PP.CD": ("GDP per person adjusted for local prices (PPP, international dollars)", "money"),
    "FP.CPI.TOTL.ZG": ("inflation, consumer prices (% per year)", "pct"),
    "SL.UEM.TOTL.ZS": ("unemployment (% of the labour force)", "pct"),
    "SP.DYN.LE00.IN": ("life expectancy at birth (years)", "years"),
    "SH.XPD.CHEX.PC.CD": ("health spending per person per year (US dollars)", "money"),
    "SP.DYN.TFRT.IN": ("births per woman", "rate"),
    "SP.POP.65UP.TO.ZS": ("people aged 65 and over (% of population)", "pct"),
    "SP.POP.TOTL": ("population", "count"),
    "AG.SRF.TOTL.K2": ("total area (square kilometres)", "km2"),
    "EN.POP.DNST": ("people per square kilometre of land", "rate"),
    "SP.URB.TOTL.IN.ZS": ("people living in cities (% of population)", "pct"),
    "IT.NET.USER.ZS": ("people using the internet (% of population)", "pct"),
    "IT.CEL.SETS.P2": ("mobile phone subscriptions per 100 people", "rate"),
    "EG.ELC.ACCS.ZS": ("people with electricity at home (% of population)", "pct"),
    "NY.GDP.MKTP.CD": ("size of the whole economy, GDP (current US dollars)", "money"),
    "NE.EXP.GNFS.ZS": ("exports (% of GDP)", "pct"),
    "BX.TRF.PWKR.DT.GD.ZS": ("money sent home by workers abroad (% of GDP)", "pct"),
    "NE.IMP.GNFS.ZS": ("imports (% of GDP)", "pct"),
    "SL.TLF.CACT.FE.ZS": ("women in the workforce (% of women 15+)", "pct"),
    "SL.AGR.EMPL.ZS": ("jobs in farming (% of all jobs)", "pct"),
    "SL.SRV.EMPL.ZS": ("jobs in services (% of all jobs)", "pct"),
    "AG.LND.FRST.ZS": ("land covered by forest (%)", "pct"),
    "EG.FEC.RNEW.ZS": ("renewable energy (% of energy used)", "pct"),
}

TOPICS = {
    "money and income": ["NY.GDP.PCAP.CD", "NY.GDP.PCAP.PP.CD", "FP.CPI.TOTL.ZG", "SL.UEM.TOTL.ZS"],
    "health and lifespan": ["SP.DYN.LE00.IN", "SH.XPD.CHEX.PC.CD", "SP.POP.65UP.TO.ZS", "SP.DYN.TFRT.IN"],
    "size and people": ["SP.POP.TOTL", "AG.SRF.TOTL.K2", "EN.POP.DNST", "SP.URB.TOTL.IN.ZS"],
    "tech and internet": ["IT.NET.USER.ZS", "IT.CEL.SETS.P2", "EG.ELC.ACCS.ZS", "NY.GDP.PCAP.CD"],
    "economy and trade": ["NY.GDP.MKTP.CD", "NE.EXP.GNFS.ZS", "BX.TRF.PWKR.DT.GD.ZS", "NE.IMP.GNFS.ZS"],
    "work and jobs": ["SL.TLF.CACT.FE.ZS", "SL.AGR.EMPL.ZS", "SL.SRV.EMPL.ZS", "SL.UEM.TOTL.ZS"],
    "nature and energy": ["AG.LND.FRST.ZS", "EG.FEC.RNEW.ZS", "EN.POP.DNST", "AG.SRF.TOTL.K2"],
}
MAX_YEAR_GAP = 2       # never compare a 2023 value with a 2019 one
MIN_FACTS = 2           # at least this many indicators with a value for BOTH countries
RECENT_PAIRS = 40       # a pair is not repeated within this many videos
RECENT_COUNTRY = 2      # a country sits out the next 2 videos after it appears


class FactsError(RuntimeError):
    pass


def flag(iso2):
    """The flag emoji for a two-letter code (drawn crisp from fonts/flags by the renderer)."""
    return "".join(chr(0x1F1E6 + ord(ch) - ord("a")) for ch in iso2.lower())


def pair_key(a, b):
    return "-".join(sorted((a, b)))


def pick_pair(history, rng=None, allowed=None):
    """Two countries for the next video: a rival pair half the time, otherwise a random contrast pair.
    Avoids recent pairs and the countries of the last couple of videos."""
    rng = rng or random.Random()
    used = [h.get("pair") for h in history if h.get("pair")]
    recent_pairs = set(used[-RECENT_PAIRS:])
    resting = {c for p in used[-RECENT_COUNTRY:] for c in p.split("-")}

    def ok(a, b):
        if allowed is not None and not (a in allowed and b in allowed):
            return False
        return a != b and pair_key(a, b) not in recent_pairs and a not in resting and b not in resting

    rivals = [p for p in RIVALS if ok(*p)]
    if rivals and rng.random() < 0.5:
        a, b = rng.choice(rivals)
    else:
        codes = [c[0] for c in COUNTRIES if allowed is None or c[0] in allowed]
        options = [(a, b) for a in codes for b in codes if a < b and ok(a, b)]
        if not options:  # everything was used recently: fall back to any pair not used last time
            options = [(a, b) for a in codes for b in codes if a < b and pair_key(a, b) not in set(used[-1:])]
        if not options:
            raise FactsError("not enough countries with data")
        a, b = rng.choice(options)
    return (a, b) if rng.random() < 0.5 else (b, a)


class _Api:
    """Calls the World Bank API with short timeouts; after 3 network failures in a row it stops trying for
    the rest of the run (the saved copy is used instead)."""

    def __init__(self, _req):
        self._req, self.fails, self.down = _req, 0, False

    def get(self, url, tries=2):
        if self.down:
            raise FactsError("World Bank API is unreachable this run")
        err = None
        for _ in range(tries):
            try:
                status, _, body = self._req("GET", url, UA, None, TIMEOUT)
            except (OSError, ValueError) as e:  # timeouts, DNS, connection resets
                err = FactsError(f"World Bank API did not answer: {type(e).__name__}: {e}")
                self.fails += 1
                if self.fails >= 3:
                    self.down = True
                    break
                continue
            self.fails = 0
            if status != 200:
                raise FactsError(f"World Bank API answered {status}")
            try:
                data = json.loads(body if isinstance(body, str) else body.decode("utf-8"))
            except ValueError as e:
                raise FactsError(f"World Bank API sent bad JSON: {e}") from e
            if not isinstance(data, list) or len(data) < 2 or not isinstance(data[1], list):
                msg = data[0].get("message") if isinstance(data, list) and data and isinstance(data[0], dict) else data
                raise FactsError(f"unexpected World Bank answer: {str(msg)[:200]}")
            return data[1]
        raise err


def load_cache(path=CACHE):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def save_cache(cache, path=CACHE):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=0, sort_keys=True)


def refresh(indicators, api, cache, today, log=print):
    """Fetch each indicator for ALL our countries in one request (newest value per country) unless the saved
    copy is fresh. Returns True if the cache changed. API trouble only logs - the saved copy still works."""
    codes = ";".join(c[0] for c in COUNTRIES)
    changed = False
    for ind in indicators:
        got = (cache.get(ind) or {}).get("_fetched", "")
        if got and (today - dt.date.fromisoformat(got)).days < CACHE_DAYS:
            continue
        try:
            rows = api.get(API.format(codes=urllib.parse.quote(codes, safe=";"), indicator=ind, years=YEARS))
        except FactsError as e:
            log(f"World Bank {ind}: {e}" + (" - using the saved copy" if ind in cache else ""))
            continue
        vals = {}
        for r in sorted(rows, key=lambda r: str(r.get("date") or ""), reverse=True):  # newest first
            iso = r.get("countryiso3code") or ""
            if iso in BY_ISO3 and r.get("value") is not None and iso not in vals:
                vals[iso] = [float(r["value"]), str(r.get("date") or "")]
        if vals:
            cache[ind] = dict(vals, _fetched=today.isoformat())
            changed = True
    return changed


def _close_years(a, b):
    try:
        return abs(int(a) - int(b)) <= MAX_YEAR_GAP
    except (TypeError, ValueError):
        return False


def fetch(pair, topic, cache):
    """{"pair", "topic", "facts": [{"id", "label", "kind", "values": {iso3: (value, year)}}]} from the cache."""
    facts = []
    for ind in TOPICS[topic]:
        label, kind = INDICATORS[ind]
        got = cache.get(ind) or {}
        if all(c in got for c in pair) and _close_years(got[pair[0]][1], got[pair[1]][1]):
            facts.append({"id": ind, "label": label, "kind": kind,
                          "values": {c: (float(got[c][0]), str(got[c][1])) for c in pair}})
    if len(facts) < MIN_FACTS:
        raise FactsError(f"only {len(facts)} facts for {pair} on {topic}")
    return {"pair": list(pair), "topic": topic, "facts": facts}


def gather(history, topic, _req, rng=None, tries=6, cache_path=CACHE, today=None, log=print):
    """Refresh the topic's numbers if needed, then pick a pair that has enough data."""
    rng = rng or random.Random()
    today = today or dt.date.today()
    cache = load_cache(cache_path) if cache_path else {}
    if refresh(TOPICS[topic], _Api(_req), cache, today, log) and cache_path:
        save_cache(cache, cache_path)
    have = {c[0] for c in COUNTRIES
            if sum(c[0] in (cache.get(ind) or {}) for ind in TOPICS[topic]) >= MIN_FACTS}
    err = None
    for _ in range(tries):
        pair = pick_pair(history, rng, allowed=have)
        try:
            return fetch(pair, topic, cache)
        except FactsError as e:
            err = e
            history = history + [{"pair": pair_key(*pair)}]  # don't pick it again this run
    raise FactsError(f"no usable country data for '{topic}': {err}")


def human(v, kind):
    """How a value should be read out: 85373.4 money -> '$85,373'; 333287557 count -> '333.3 million'."""
    if kind == "money":
        if abs(v) >= 1e12:
            return f"${v / 1e12:.2f} trillion"
        if abs(v) >= 1e9:
            return f"${v / 1e9:.1f} billion"
        return f"${v:,.0f}"
    if kind in ("count", "km2"):
        unit = " km²" if kind == "km2" else ""
        if abs(v) >= 1e9:
            return f"{v / 1e9:.2f} billion{unit}"
        if abs(v) >= 1e6:
            return f"{v / 1e6:.1f} million{unit}"
        return f"{v:,.0f}{unit}"
    if kind == "pct":
        return f"{v:.1f}%"
    if kind == "years":
        return f"{v:.1f} years"
    return f"{v:,.1f}" if abs(v) < 1000 else f"{v:,.0f}"


def facts_block(f):
    """The fact sheet the writer gets."""
    a, b = f["pair"]
    na, nb = BY_ISO3[a][2], BY_ISO3[b][2]
    lines = []
    for x in f["facts"]:
        va, ya = x["values"][a]
        vb, yb = x["values"][b]
        big, small = max(va, vb), min(va, vb)
        ratio = f" (about {big / small:.1f}x)" if small > 0 and big / small >= 1.3 else ""
        lines.append(f"  - {x['label']}: {na} {human(va, x['kind'])} ({ya}) vs {nb} {human(vb, x['kind'])} ({yb}){ratio}")
    return (
        f"- This video compares {BY_ISO3[a][3]} ({na}, flag {flag(BY_ISO3[a][1])}) and {BY_ISO3[b][3]} ({nb}, flag "
        f"{flag(BY_ISO3[b][1])}) on: {f['topic']}.\n"
        "- FACT SHEET (World Bank Open Data, latest year available). These are the ONLY statistics you may state;\n"
        "  round them sensibly (\"about $85,000\", \"78 years\") and never invent other figures:\n" + "\n".join(lines) + "\n"
        "- Write every number with digits in the narration (\"$12,500\", \"82 years\", \"about 3 times\").\n"
        "- Build the story around the most surprising contrast in the sheet; you may use 2-3 of the facts.\n"
        "  Ratios (\"about 3 times\") and differences between the two countries are fine if they follow from the sheet.\n"
        f"- Use the short names \"{na}\" and \"{nb}\" on screen (versus card labels), and the two flag emoji as the\n"
        "  emoji of the scenes about each country.\n"
        f"- topic: \"{na} vs {nb}: <what is compared>\". category: {f['topic']}.\n")


_NUM = re.compile(r"(?<![\w.])\$?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(trillion|billion|million|thousand|k\b|%)?",
                  re.I)
_SCALE = {"trillion": 1e12, "billion": 1e9, "million": 1e6, "thousand": 1e3, "k": 1e3}


def numbers_in(text):
    """Numeric values said or shown in text, with their scale words applied."""
    out = []
    for m in _NUM.finditer(text or ""):
        v = float(m.group(1).replace(",", ""))
        out.append(v * _SCALE.get((m.group(2) or "").lower(), 1))
    return out


def _allowed(f):
    a, b = f["pair"]
    vals = []
    for x in f["facts"]:
        va, vb = x["values"][a][0], x["values"][b][0]
        vals += [va, vb, abs(va - vb)]
        if min(va, vb) > 0:
            vals += [va / vb, vb / va]
        vals += [float(x["values"][a][1] or 0), float(x["values"][b][1] or 0)]  # data years
        vals += numbers_in(x["label"])  # "aged 65 and over", "per 100 people"
    return [v for v in vals if v]


def _supported(n, allowed, tol=0.07):
    if n <= 12 or 1900 <= n <= 2100 and n == int(n):
        return True  # small counts ("3 reasons", "2 times") and years
    for v in allowed:
        for scale in (1, 1e3, 1e6, 1e9, 1e12):  # "$27 trillion" vs 2.7e13; "85k"
            if abs(abs(v) - n * scale) <= tol * max(abs(v), 1e-9) or abs(abs(v) / scale - n) <= max(0.51, tol * n):
                return True
    return False


NUMERIC_CONTENT = {"value", "to", "target", "amount"}  # numeric params that are shown as data


def _leaves(obj, key=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not (isinstance(v, str) and v.startswith("@")):  # "@word" = a timing cue
                yield from _leaves(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from _leaves(v, key)
    elif isinstance(obj, str):
        yield obj
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool) and key in NUMERIC_CONTENT:
        yield f"{obj}"


def _texts(raw_spec):
    """Everything said or shown: narration, on-screen strings, data values (not timing/layout numbers)."""
    for s in raw_spec.get("scenes") or []:
        yield s.get("say") or ""
        yield from _leaves({k: v for k, v in s.items() if k not in ("say", "type", "emoji", "character")})
    m = raw_spec.get("meta") or {}
    yield m.get("hook_text") or ""
    yield m.get("title") or ""


def check_numbers(raw_spec, f):
    """Problems for every figure in the script that the fact sheet does not support."""
    allowed = _allowed(f)
    bad = []
    for t in _texts(raw_spec):
        for n in numbers_in(t):
            if not _supported(n, allowed) and n not in bad:
                bad.append(n)
    out = [f"the number {n:g} is not on the fact sheet; use only the fact sheet's figures (rounded)" for n in bad[:5]]
    for i, sc in enumerate(raw_spec.get("scenes") or []):
        if _WORD_NUM.search(sc.get("say") or ""):
            out.append(f"scene {i + 1}: write numbers with digits (\"$12,500\", \"82 years\"), not words")
    return out


_WORD_NUM = re.compile(r"\b(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand)\b|"
                       r"(?<![\d.,%]\s)(?<![\d.,%])\b(?:million|billion|trillion)\b", re.I)


def description_footer(f):
    a, b = f["pair"]
    years = sorted({y for x in f["facts"] for y in (x["values"][a][1], x["values"][b][1]) if y})
    span = years[0] if len(years) == 1 else f"{years[0]}-{years[-1]}" if years else "latest"
    return f"Source: {SOURCE} (data.worldbank.org), latest available year ({span})."
