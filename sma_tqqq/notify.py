"""Pushes a phone alert through ntfy when the 5/218 signal flips at a close."""

import json
import sys
import time
import urllib.request

from . import config, sources, stats

STATE = "notify_state"


def send(title, message, priority="default", tags=""):
    topic = config.ntfy_topic()
    if not topic:
        raise RuntimeError("SMA_TQQQ_NTFY_TOPIC is not set")
    headers = {"Title": title, "Priority": priority}
    if tags:
        headers["Tags"] = tags
    req = urllib.request.Request(
        config.ntfy_server().rstrip("/") + "/" + topic,
        data=message.encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()


def _body(s):
    t, sig = s["tqqq"], s["tqqq_5218"]
    side = "below" if s["signal"] == "CASH" else "above"
    return (
        "Close %s at $%.2f. 5 day avg %.2f is %s the 218 day avg %.2f (gap %+.1f%%). "
        "A close %s $%.2f next session flips the signal. In this state %d sessions since %s."
        % (t["date"], t["last"], sig["sma5"], side, sig["sma218"], sig["gap_pct"],
           "above" if s["signal"] == "CASH" else "below", sig["flip_level"],
           sig["days_in_state"], sig["state_since"]))


def check():
    """Fetches the latest closes and alerts if the signal differs from the last stored one.

    Each official close is handled once, so running this several times an evening is safe.
    """
    rows, meta = sources.cached(
        "tqqq_history", config.history_ttl_seconds(),
        lambda: sources.fetch_history("TQQQ", "etf"), force=True)
    s = stats.compute(rows, None)
    date = s["tqqq"]["date"]
    prev = sources.load_state(STATE) or {}
    now = {"signal": s["signal"], "date": date, "checked_at": time.time()}
    if prev.get("date") == date:
        return {"action": "already handled this close", "date": date, "signal": s["signal"]}
    if prev.get("signal") and prev["signal"] != s["signal"]:
        title = "TQQQ 5/218: %s" % ("SELL, go to cash" if s["signal"] == "CASH" else "BUY TQQQ")
        send(title, _body(s), priority="high",
             tags="rotating_light" if s["signal"] == "CASH" else "rocket")
        action = "flip notified"
    elif config.ntfy_heartbeat():
        send("TQQQ 5/218: still %s" % s["signal"], _body(s), priority="low", tags="bar_chart")
        action = "heartbeat sent"
    else:
        action = "no change"
    sources.store_state(STATE, now)
    return {"action": action, "date": date, "signal": s["signal"],
            "flip_level": round(s["tqqq_5218"]["flip_level"], 2), "stale": meta.get("stale")}


def main():
    if "--test" in sys.argv:
        send("TQQQ 5/218: test", "If you can read this, the dashboard can reach your phone.", tags="white_check_mark")
        print("test notification sent to topic %s" % config.ntfy_topic())
        return
    print(json.dumps(check(), indent=2))


if __name__ == "__main__":
    main()
