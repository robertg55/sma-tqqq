"""Lambda entry point serving the dashboard behind CloudFront."""

from . import notify, server

CACHE = "public, max-age=60, s-maxage=300"


def _resp(code, body, ctype, cache=CACHE):
    return {"statusCode": code, "headers": {"Content-Type": ctype, "Cache-Control": cache}, "body": body}


def handler(event, context):
    if event.get("action") == "notify":
        return notify.check()
    path = event.get("rawPath") or "/"
    try:
        if path == "/healthz":
            return _resp(200, "ok", "text/plain; charset=utf-8")
        if path == "/api/status":
            return _resp(200, server.build_status(), "application/json")
        if path == "/":
            return _resp(200, server.build_page(show_refresh=False), "text/html; charset=utf-8")
        return _resp(404, "not found", "text/plain; charset=utf-8")
    except Exception as e:
        return _resp(500, "could not build the page: %s" % e, "text/plain; charset=utf-8", cache="no-store")
