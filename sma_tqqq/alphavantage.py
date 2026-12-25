"""Optional Alpha Vantage source, used when SMA_TQQQ_ALPHAVANTAGE_KEY is set.

A free key from https://www.alphavantage.co/support/#api-key allows 25
requests a day, which the cache TTLs keep well under. It is the insurance
source: official, keyed, and happy to serve scripts and cloud IPs.
"""

import json
import urllib.request

from . import config

API = "https://www.alphavantage.co/query?function=%s&symbol=%s&apikey=%s"
TIMEOUT = 10


class FetchError(RuntimeError):
    pass


def _get_json(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "sma-tqqq/1.0"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read())
    except Exception as e:
        raise FetchError(str(e))
    for bad in ("Error Message", "Information", "Note"):
        if isinstance(data, dict) and data.get(bad):
            raise FetchError("alphavantage: %s" % str(data[bad])[:200])
    return data


def _key():
    key = config.alphavantage_key()
    if not key:
        raise FetchError("no SMA_TQQQ_ALPHAVANTAGE_KEY configured")
    return key


def fetch_history(symbol, days_back=1100):
    url = API % ("TIME_SERIES_DAILY", symbol, _key()) + "&outputsize=full"
    data = _get_json(url)
    series = data.get("Time Series (Daily)") or {}
    out = []
    for day, row in series.items():
        try:
            out.append({"date": day, "close": round(float(row["4. close"]), 4)})
        except (KeyError, ValueError):
            continue
    out.sort(key=lambda r: r["date"])
    if len(out) < 220:
        raise FetchError("history too short for %s: %d rows" % (symbol, len(out)))
    return out


def fetch_quote(symbol):
    data = _get_json(API % ("GLOBAL_QUOTE", symbol, _key()))
    q = data.get("Global Quote") or {}
    price = q.get("05. price")
    if not price:
        raise FetchError("alphavantage quote missing price for %s" % symbol)
    change = q.get("10. change percent", "").replace("%", "")
    return {
        "price": float(price),
        "change_pct": round(float(change), 2) if change else None,
        "when": q.get("07. latest trading day", ""),
        "market": "",
    }
