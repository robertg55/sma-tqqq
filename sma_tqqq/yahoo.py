"""Fetches history and quotes from Yahoo Finance's public chart API.

One chart request carries both the daily closes and the live quote, so this
is the primary source. Timeouts stay tight: a dead source must fail in
seconds, not hang the page (Nasdaq's API taught us that in Dec 2026).
"""

import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}

API = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range={range}"
TIMEOUT = 7
THROTTLE_MEMORY = 300

_throttled_until = 0.0


class FetchError(RuntimeError):
    pass


def _get_json(url):
    """One attempt, with short retries only on a 429 throttle (a 429 comes
    back in milliseconds, so waiting it out is cheaper than failing). When a
    429 survives the retries the IP is rate limited for a while, so later
    calls make a single cheap attempt instead of sleeping through backoffs."""
    global _throttled_until
    backoff = [] if time.time() < _throttled_until else [2, 5]
    while True:
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                _throttled_until = 0.0
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 429 and backoff:
                time.sleep(backoff.pop(0))
                continue
            if e.code == 429:
                _throttled_until = time.time() + THROTTLE_MEMORY
            raise FetchError("yahoo returned HTTP %s" % e.code)
        except Exception as e:
            raise FetchError(str(e))


def _chart(symbol, range_):
    data = _get_json(API.format(symbol=symbol, range=range_))
    result = ((data.get("chart") or {}).get("result") or [None])[0]
    if not result:
        err = ((data.get("chart") or {}).get("error") or {}).get("description")
        raise FetchError("yahoo chart empty%s" % (": " + err if err else ""))
    return result


def _rows(result):
    ts = result.get("timestamp") or []
    closes = ((result.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    out = []
    for t, c in zip(ts, closes):
        if c is None:
            continue
        d = datetime.fromtimestamp(t, timezone.utc).date().isoformat()
        out.append({"date": d, "close": round(float(c), 4)})

    # Drop today's bar while the session is still open: decisions use
    # official closes only, and the live price is shown by the quote.
    meta = result.get("meta") or {}
    regular = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    end = regular.get("end")
    rmt = meta.get("regularMarketTime")
    if out and end and rmt and rmt < end:
        last_day = datetime.fromtimestamp(rmt, timezone.utc).date().isoformat()
        if out[-1]["date"] == last_day:
            out.pop()
    return out


def fetch_history(symbol, days_back=1100):
    years = max(2, int(days_back / 365) + 2)
    result = _chart(symbol, "%dy" % years)
    out = _rows(result)
    if len(out) < 220:
        raise FetchError("history too short for %s: %d rows" % (symbol, len(out)))
    return out


def fetch_quote(symbol):
    meta = _chart(symbol, "5d").get("meta") or {}
    price = meta.get("regularMarketPrice")
    if price is None:
        raise FetchError("yahoo quote missing price for %s" % symbol)
    prev = meta.get("previousClose") or meta.get("chartPreviousClose")
    change = round((float(price) / float(prev) - 1) * 100, 2) if prev else None
    when = meta.get("regularMarketTime")
    return {
        "price": float(price),
        "change_pct": change,
        "when": datetime.fromtimestamp(when, timezone.utc).strftime("%b %d, %Y %H:%M UTC") if when else "",
        "market": meta.get("marketState") or "",
    }
