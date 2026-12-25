"""AWS Lambda handler: the same dashboard behind CloudFront, cache kept in S3.

Configuration (Lambda environment variables):
  SMA_TQQQ_S3_BUCKET  bucket that holds the cache files (optional but wanted;
                      without it every cold start refetches everything)

The handler never forces a refetch (CloudFront drops query strings anyway),
and the sources module fails fast, so a dead data source serves the stale
cache within seconds instead of wedging the function's concurrency.
"""

import os
import time
from pathlib import Path

DATA_DIR = Path(os.environ.get("SMA_TQQQ_DATA_DIR") or "/tmp/sma-tqqq-data")
os.environ["SMA_TQQQ_DATA_DIR"] = str(DATA_DIR)
BUCKET = os.environ.get("SMA_TQQQ_S3_BUCKET", "")

CACHE_FILES = [
    "tqqq_history.json",
    "tqqq_quote.json",
    "tqqq_history_10y.json",
    "fred_ndx_1998_2003.json",
    "fred_fedfunds_1998_2004.json",
    "fred_ndx_full.json",
    "fred_fedfunds_full.json",
    "fred_vix.json",
    "fred_cpi.json",
    "vix_quote.json",
    "notify_state.json",
]

_s3 = None
if BUCKET:
    import boto3  # bundled in the Lambda Python runtime

    _s3 = boto3.client("s3")

_pulled = False


def _pull_cache():
    """Once per container: warm /tmp from S3 so cold starts serve instantly."""
    global _pulled
    if _pulled or not _s3:
        _pulled = True
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name in CACHE_FILES:
        try:
            _s3.download_file(BUCKET, name, str(DATA_DIR / name))
        except Exception:
            pass
    _pulled = True


def _push_cache(since):
    """Uploads cache files this invocation refreshed, so other containers and
    later cold starts see them."""
    if not _s3:
        return
    for name in CACHE_FILES:
        path = DATA_DIR / name
        try:
            if path.exists() and path.stat().st_mtime >= since:
                _s3.upload_file(str(path), BUCKET, name)
        except Exception:
            pass


def _resp(code, body, ctype, cacheable=False):
    return {
        "statusCode": code,
        "headers": {
            "Content-Type": ctype,
            "Cache-Control": "public, max-age=60, s-maxage=300" if cacheable else "no-store",
        },
        "body": body,
    }


def handler(event, context):
    if event.get("action") == "notify":
        from . import notify

        started = time.time()
        _pull_cache()
        out = notify.check()
        _push_cache(started)
        return out

    path = (event.get("rawPath") or event.get("path") or "/").rstrip("/") or "/"
    if path == "/healthz":
        return _resp(200, "ok", "text/plain; charset=utf-8")

    if path.startswith("/api/cache/"):
        name = path.rsplit("/", 1)[1]
        if name + ".json" not in CACHE_FILES or name == "notify_state":
            return _resp(404, "not found", "text/plain; charset=utf-8")
        _pull_cache()
        blob = DATA_DIR / (name + ".json")
        if not blob.exists():
            return _resp(404, "no cache for %s" % name, "text/plain; charset=utf-8")
        return _resp(200, blob.read_text(), "application/json", cacheable=True)

    from . import server  # imported here so DATA_DIR is set first

    started = time.time()
    _pull_cache()
    try:
        if path == "/api/status":
            out = _resp(200, server.status_json(False), "application/json", cacheable=True)
        elif path == "/":
            out = _resp(200, server.page_html(False, show_refresh=False), "text/html; charset=utf-8", cacheable=True)
        else:
            return _resp(404, "not found", "text/plain; charset=utf-8")
    except Exception as e:
        return _resp(500, "could not build the page: %s" % e, "text/plain; charset=utf-8")
    _push_cache(started)
    return out
