"""Fetches history and quotes from CNBC's public quote API."""

import json
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "application/json",
}

BARS = "https://ts-api.cnbc.com/harmony/app/bars/%s/1D/%s000000/%s000000/adjusted/EST5EDT.json"
QUOTE = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol"
         "?symbols=%s&requestMethod=itv&noform=1&partnerId=2&fund=1&output=json")
TIMEOUT = 10
EASTERN = ZoneInfo("America/New_York")


class FetchError(RuntimeError):
    pass


def _get_json(url):
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read())
    except Exception as e:
        raise FetchError(str(e))


def fetch_history(symbol, days_back=1100):
    """Daily closes, oldest first. Today's bar is dropped until the close."""
    start = (date.today() - timedelta(days=days_back)).strftime("%Y%m%d")
    end = (date.today() + timedelta(days=2)).strftime("%Y%m%d")
    data = _get_json(BARS % (symbol, start, end))
    bars = (data.get("barData") or {}).get("priceBars") or []
    out = []
    for b in bars:
        t = (b.get("tradeTime") or "")[:8]
        try:
            c = float(b.get("close"))
        except (TypeError, ValueError):
            continue
        if len(t) == 8 and t.isdigit():
            out.append({"date": "%s-%s-%s" % (t[:4], t[4:6], t[6:8]), "close": round(c, 4)})
    out.sort(key=lambda r: r["date"])

    now_et = datetime.now(EASTERN)
    if out and out[-1]["date"] == now_et.date().isoformat() and now_et.hour < 16:
        out.pop()

    if len(out) < 220:
        raise FetchError("history too short for %s: %d rows" % (symbol, len(out)))
    return out


def fetch_quote(symbol):
    data = _get_json(QUOTE % symbol)
    q = ((data.get("FormattedQuoteResult") or {}).get("FormattedQuote") or [{}])[0]
    try:
        price = float(str(q.get("last", "")).replace(",", ""))
    except ValueError:
        raise FetchError("cnbc quote missing price for %s" % symbol)
    try:
        change = float(str(q.get("change_pct", "")).replace("%", "").replace("+", ""))
    except ValueError:
        change = None
    return {
        "price": price,
        "change_pct": change,
        "when": q.get("last_timedate") or q.get("last_time") or "",
        "market": q.get("curmktstatus") or "",
    }
