"""Picks a working market data source and owns the file cache.

Yahoo is tried first, CNBC second (Yahoo throttles whole IP ranges since Dec
2026), Nasdaq last (it rejects scripts outright but costs only seconds to
try and may come back). When every source fails, a short cooldown makes
later fetches in the same process fail instantly, so the page renders from
stale cache in moments instead of stacking timeouts.

When SMA_TQQQ_REMOTE_CACHE points at the deployed dashboard, a failed fetch
also asks that instance for its cache before settling for the local stale
copy. The Lambda sits on AWS addresses Yahoo does not throttle, so the home
machine keeps fresh data even while Yahoo rate limits the home IP.
"""

import json
import time
import urllib.request

from . import alphavantage, cnbc, config, nasdaq, yahoo


class FetchError(RuntimeError):
    pass


COOLDOWN_SECONDS = 120
_cooldown_until = 0.0


def _attempt(tries):
    global _cooldown_until
    now = time.time()
    if now < _cooldown_until:
        raise FetchError(
            "all market data sources failed in the last %d seconds; serving cache"
            % COOLDOWN_SECONDS)
    errors = []
    for name, fn in tries:
        try:
            result = fn()
            return result
        except Exception as e:
            errors.append("%s: %s" % (name, e))
    _cooldown_until = time.time() + COOLDOWN_SECONDS
    raise FetchError(" | ".join(errors))


def fetch_history(symbol, assetclass, days_back=1100):
    tries = [("yahoo", lambda: yahoo.fetch_history(symbol, days_back)),
             ("cnbc", lambda: cnbc.fetch_history(symbol, days_back))]
    if config.alphavantage_key():
        tries.append(("alphavantage", lambda: alphavantage.fetch_history(symbol, days_back)))
    tries.append(("nasdaq", lambda: nasdaq.fetch_history(symbol, assetclass, days_back)))
    return _attempt(tries)


def fetch_quote(symbol, assetclass):
    tries = [("yahoo", lambda: yahoo.fetch_quote(symbol)),
             ("cnbc", lambda: cnbc.fetch_quote(symbol))]
    if config.alphavantage_key():
        tries.append(("alphavantage", lambda: alphavantage.fetch_quote(symbol)))
    tries.append(("nasdaq", lambda: nasdaq.fetch_quote(symbol, assetclass)))
    return _attempt(tries)


def _remote_cache(name):
    """Fetches one cache blob from the deployed dashboard, or returns None."""
    base = config.remote_cache_url()
    if not base:
        return None
    url = base.rstrip("/") + "/api/cache/" + name
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            blob = json.loads(r.read())
    except Exception:
        return None
    if isinstance(blob, dict) and "payload" in blob and "fetched_at" in blob:
        return blob
    return None


def cached(name, ttl_seconds, fetcher, force=False):
    """Serves from the file cache while fresh; falls back to stale on failure."""
    path = config.data_dir() / (name + ".json")
    now = time.time()
    old = None
    if path.exists():
        try:
            old = json.loads(path.read_text())
        except Exception:
            old = None
    if old and not force and now - old.get("fetched_at", 0) < ttl_seconds:
        return old["payload"], {"fetched_at": old["fetched_at"], "stale": False, "error": None}
    try:
        payload = fetcher()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"fetched_at": now, "payload": payload}))
        return payload, {"fetched_at": now, "stale": False, "error": None}
    except Exception as e:
        remote = _remote_cache(name)
        if remote and remote.get("fetched_at", 0) > (old or {}).get("fetched_at", 0):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(remote))
            old = remote
        if old:
            stale = now - old.get("fetched_at", 0) >= ttl_seconds
            return old["payload"], {"fetched_at": old.get("fetched_at", 0), "stale": stale,
                                    "error": str(e) if stale else None}
        raise


def load_state(name):
    """Returns a small JSON blob kept alongside the cache, or None."""
    path = config.data_dir() / (name + ".json")
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text()).get("payload")
    except Exception:
        return None


def store_state(name, payload):
    path = config.data_dir() / (name + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fetched_at": time.time(), "payload": payload}))
