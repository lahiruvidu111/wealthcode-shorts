"""What people are searching / reading about money right now (no API key needed).

Sources (public RSS):
  * Google Trends daily trending searches (US), kept only when money-related
  * Google News search for personal-finance stories from the last 2 days

The writer uses one of these as inspiration for the second video of the day: the *timeless lesson*
behind a current topic (e.g. "Black Friday deals" -> how discount framing works), never specific news
facts it can't verify. If the feeds fail, the day simply uses evergreen topics.
"""
from __future__ import annotations

import html
import re
import urllib.request
import xml.etree.ElementTree as ET

TRENDS_RSS = "https://trends.google.com/trending/rss?geo=US"
NEWS_RSS = ("https://news.google.com/rss/search?q=%22personal+finance%22+OR+budget+OR+savings+OR+%22credit+card%22"
            "+OR+inflation+OR+prices+when:2d&hl=en-US&gl=US&ceid=US:en")
MONEY = re.compile(r"\b(money|price|prices|pay|paid|tax|taxes|bank|banks|credit|debt|loan|loans|mortgage|rate|"
                   r"rates|interest|inflation|deal|deals|sale|sales|black friday|cyber monday|holiday shopping|"
                   r"rent|salary|wage|wages|savings|save|budget|retire|retirement|401k|ira|social security|"
                   r"stimulus|tariff|tariffs|gas|grocery|groceries|insurance|subscription|fee|fees|scam|scams|"
                   r"refund|bonus|raise|cost|costs|cheap|expensive|bill|bills)\b", re.I)
AVOID = re.compile(r"\b(stock|stocks|shares|crypto|bitcoin|ethereum|nvidia|tesla|earnings|ipo|dies|dead|killed|"
                   r"shooting|lawsuit|arrest|election|trump|biden|president|senator)\b", re.I)


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (wealthcode-shorts)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _titles(xml_bytes):
    root = ET.fromstring(xml_bytes)
    out = []
    for item in root.iter("item"):
        t = item.findtext("title") or ""
        t = html.unescape(re.sub(r"\s+-\s+[^-]{2,40}$", "", t)).strip()  # drop " - Publisher"
        if t:
            out.append(t)
    return out


def current(limit=8, _get=_get, log=print):
    """Up to `limit` short money-related topics people are looking at right now."""
    found = []
    for url in (TRENDS_RSS, NEWS_RSS):
        try:
            titles = _titles(_get(url))
        except Exception as e:  # network/format problems just mean no trends today
            log(f"trends: {url.split('/')[2]} unavailable ({type(e).__name__})")
            continue
        for t in titles:
            if MONEY.search(t) and not AVOID.search(t) and len(t) <= 140:
                found.append(t)
    seen, out = set(), []
    for t in found:
        k = t.lower()[:60]
        if k not in seen:
            seen.add(k)
            out.append(t)
    return out[:limit]
