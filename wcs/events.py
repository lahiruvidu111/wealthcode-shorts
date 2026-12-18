"""Money events coming up soon - so a Short about the right thing is ready when people search for it.

Three kinds:
  * fixed dates, worked out for any year (tax day, Valentine's, Halloween, Black Friday, Cyber Monday,
    Christmas, New Year);
  * the Fed's interest-rate decisions, read from the Fed's own calendar page (cached in data/events.json,
    re-read weekly; if the page can't be read the cached dates are used);
  * CPI (inflation) release days, from the BLS schedule kept in data/events.json. BLS does not allow
    automated reading of its site, so that list is updated by hand once a year (the weekly report warns
    when it is about to run out).

`active(day)` returns the events whose window covers a publish date: the writer gets their angle as a
topic option, and the SEO step gets their search phrases.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import urllib.request

PATH = os.path.join("data", "events.json")
FED_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
MON3 = {m[:3]: i for m, i in MONTHS.items()}

# name: label, search phrases (best first), topic areas it fits, days before/after the date it is live,
# and the angle the writer gets (the timeless lesson - never predictions or news facts)
KINDS = {
    "fomc": dict(label="Fed interest-rate decision", phrases=["fed rate", "interest rates"],
                 areas=["debt and credit cards", "compound interest and investing basics", "saving habits",
                        "inflation and prices", "big purchases (cars, phones, houses)"], before=2, after=0,
                 angle="The Fed announces its interest-rate decision on {date}: explain, with a person and their "
                       "number, how a rate change reaches a credit card bill, a savings account or a loan payment "
                       "(no predictions about the decision)"),
    "cpi": dict(label="CPI inflation report", phrases=["inflation explained", "cost of living"],
                areas=["inflation and prices", "saving habits", "budgeting systems",
                       "spending psychology and marketing tricks"], before=1, after=1,
                angle="The new US inflation (CPI) numbers come out on {date}: show what inflation does to one "
                      "person's paycheck or savings, without quoting this month's figure"),
    "tax_day": dict(label="Tax day", phrases=["tax refund", "taxes explained"],
                    areas=["income and side income basics", "money myths", "saving habits", "budgeting systems"],
                    before=10, after=0,
                    angle="US tax day is {date}: a common tax-refund or side-income tax mistake, shown with one "
                          "person and their number"),
    "valentines": dict(label="Valentine's Day", phrases=["valentines day spending"],
                       areas=["spending psychology and marketing tricks", "debt and credit cards"], before=4, after=0,
                       angle="Valentine's Day ({date}): how gift and date pricing nudges people to overspend"),
    "halloween": dict(label="Halloween", phrases=["halloween spending"],
                      areas=["spending psychology and marketing tricks"], before=4, after=0,
                      angle="Halloween ({date}): the seasonal-pricing trick behind costumes and candy"),
    "black_friday": dict(label="Black Friday", phrases=["black friday deals", "black friday"],
                         areas=["spending psychology and marketing tricks", "big purchases (cars, phones, houses)",
                                "debt and credit cards", "subscriptions and hidden costs"], before=6, after=0,
                         angle="Black Friday is {date}: one 'deal' trick stores use and how a buyer can spot it"),
    "cyber_monday": dict(label="Cyber Monday", phrases=["cyber monday deals"],
                         areas=["spending psychology and marketing tricks", "subscriptions and hidden costs",
                                "big purchases (cars, phones, houses)"], before=2, after=0,
                         angle="Cyber Monday is {date}: an online-shopping pricing trick and how to beat it"),
    "christmas": dict(label="Christmas", phrases=["christmas shopping", "holiday spending"],
                      areas=["spending psychology and marketing tricks", "debt and credit cards", "budgeting systems",
                             "saving habits"], before=10, after=0,
                      angle="Christmas ({date}): how holiday spending turns into January credit card debt, with one "
                            "person and their number"),
    "new_year": dict(label="New Year", phrases=["new year financial goals", "how to budget"],
                     areas=["budgeting systems", "saving habits", "debt and credit cards",
                            "emergency funds and insurance basics", "compound interest and investing basics"],
                     before=4, after=6,
                     angle="New Year ({date}): one money habit to start in January, shown with a person and the "
                           "number it changes"),
}
FIXED_PHRASE_SCORE = 6.0  # an event's phrase beats evergreen and exact-match ones while the event is live


def _nth_weekday(year, month, weekday, n):
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(weekday - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def _weekday_or_next(d):
    while d.weekday() >= 5:  # Saturday/Sunday -> Monday
        d += dt.timedelta(days=1)
    return d


def fixed_dates(year):
    thanksgiving = _nth_weekday(year, 11, 3, 4)  # 4th Thursday of November
    return {
        "tax_day": _weekday_or_next(dt.date(year, 4, 15)),
        "valentines": dt.date(year, 2, 14),
        "halloween": dt.date(year, 10, 31),
        "black_friday": thanksgiving + dt.timedelta(days=1),
        "cyber_monday": thanksgiving + dt.timedelta(days=4),
        "christmas": dt.date(year, 12, 25),
        "new_year": dt.date(year, 1, 1),
    }


def parse_fomc(html):
    """Decision days (the last day of each meeting) from the Fed's FOMC calendar page."""
    out = []
    heads = list(re.finditer(r"(\d{4}) FOMC Meetings", html))
    for i, h in enumerate(heads):
        year = int(h.group(1))
        seg = html[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(html)]
        for month, date in re.findall(r'fomc-meeting__month[^>]*>\s*<strong>([^<]+)</strong>.*?'
                                      r'fomc-meeting__date[^>]*>([^<]+)<', seg, re.S):
            m = re.match(r"\s*(\d{1,2})(?:\s*-\s*(\d{1,2}))?", date)
            if not m or "notation" in date.lower() or "unscheduled" in date.lower():
                continue
            months = [MON3.get(x.strip().lower()[:3]) for x in month.replace("/", " ").split()]
            months = [x for x in months if x] or [None]
            first, last = int(m.group(1)), int(m.group(2) or m.group(1))
            mon = months[-1] if (len(months) > 1 and last < first) else months[0]
            if not mon:
                continue
            try:
                out.append(dt.date(year, mon, last).isoformat())
            except ValueError:
                continue
    return sorted(set(out))


def _fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (wealthcode-shorts calendar)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def load(path=PATH):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {"cpi": {"dates": []}, "fomc": {"dates": []}}


def save(data, path=PATH):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def refresh_fomc(data, today, fetch=_fetch, log=print, max_age_days=7):
    """Re-read the Fed calendar when the cached copy is older than a week. Returns True if it changed."""
    f = data.setdefault("fomc", {"dates": []})
    try:
        if f.get("fetched") and (today - dt.date.fromisoformat(f["fetched"])).days < max_age_days:
            return False
    except ValueError:
        pass
    try:
        dates = parse_fomc(fetch(FED_URL))
    except Exception as e:  # noqa: BLE001 - keep the cached dates
        log(f"Fed calendar not read ({type(e).__name__}: {e}) - using {len(f.get('dates', []))} cached dates")
        return False
    if not dates:
        log("Fed calendar read but no meeting dates found - keeping the cached ones")
        return False
    f.update(dates=dates, fetched=today.isoformat())
    return True


def all_dates(data, years):
    out = []
    for y in years:
        out += [(k, d) for k, d in fixed_dates(y).items()]
    for kind in ("fomc", "cpi"):
        for s in (data.get(kind) or {}).get("dates", []):
            try:
                out.append((kind, dt.date.fromisoformat(s)))
            except ValueError:
                continue
    return out


def active(day, data):
    """Events whose window covers `day` (a date), nearest first."""
    res = []
    for kind, d in all_dates(data, (day.year - 1, day.year, day.year + 1)):
        k = KINDS[kind]
        if d - dt.timedelta(days=k["before"]) <= day <= d + dt.timedelta(days=k["after"]):
            res.append({"kind": kind, "date": d.isoformat(), "label": k["label"], "phrases": list(k["phrases"]),
                        "areas": list(k["areas"]), "angle": k["angle"].format(date=d.strftime("%B %-d"))})
    res.sort(key=lambda e: abs((dt.date.fromisoformat(e["date"]) - day).days))
    return res


def cpi_runs_out(data, today, warn_days=60):
    """True when the hand-kept CPI list ends within `warn_days` (time to copy next year's dates)."""
    dates = [s for s in (data.get("cpi") or {}).get("dates", []) if s >= today.isoformat()]
    return not dates or dt.date.fromisoformat(max(dates)) - today < dt.timedelta(days=warn_days)
