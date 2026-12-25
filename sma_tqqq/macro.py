"""Macro context: the VIX and CPI inflation, and what each regime meant for a 3x Nasdaq fund."""

import json
import math
import urllib.request
from datetime import date, timedelta

from . import stats

START = "1991-01-01"
FWD = 252
TQQQ_SPREAD = 0.0060
VIX_URL = "https://cdn.cboe.com/api/global/delayed_quotes/quotes/_VIX.json"
VIX_BUCKETS = [("under 15", 0, 15), ("15 to 20", 15, 20), ("20 to 25", 20, 25),
               ("25 to 30", 25, 30), ("30 to 40", 30, 40), ("over 40", 40, 1e9)]
CPI_BUCKETS = [("under 2%", -1e9, 2), ("2 to 3%", 2, 3), ("3 to 4%", 3, 4),
               ("4 to 6%", 4, 6), ("over 6%", 6, 1e9)]


def fetch_vix_quote():
    """CBOE's delayed quote, about 15 minutes behind; informational like the TQQQ quote."""
    req = urllib.request.Request(VIX_URL, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read())["data"]
    return {"price": float(d["current_price"]), "prev_close": float(d["prev_day_close"]),
            "when": d.get("last_trade_time", "")}


def _synthetic(ndx, ff):
    rates = {d[:7]: v / 100.0 for d, v in ff}
    last = 0.05
    out = [1.0]
    for k in range(1, len(ndx)):
        r = ndx[k][1] / ndx[k - 1][1] - 1
        rate = rates.get(ndx[k][0][:7], last)
        last = rate
        out.append(out[-1] * (1 + 3 * r - (2 * rate + TQQQ_SPREAD) / 252))
    return out


def _cpi_lookup(cpi):
    """Year over year inflation as it was known on a day: a month's print appears around the 12th of the next month."""
    levels = {d[:7]: v for d, v in cpi}
    out = []
    for d, v in cpi:
        y, m = int(d[:4]), int(d[5:7])
        prior = "%04d-%02d" % (y - 1, m)
        if prior not in levels:
            continue
        pub = date(y + (m == 12), m % 12 + 1, 12)
        out.append((pub.isoformat(), d[:7], (v / levels[prior] - 1) * 100))
    return out


def _known_on(table, d, k):
    cur = None
    while k < len(table) and table[k][0] <= d:
        cur = table[k]
        k += 1
    return cur, k


def _bucket_stats(rows, buckets):
    out = []
    for name, lo, hi in buckets:
        sel = [r for r in rows if lo <= r[0] < hi]
        if len(sel) < 60:
            out.append({"bucket": name, "days": len(sel)})
            continue
        fwd = sorted(r[1] for r in sel)
        out.append({
            "bucket": name, "days": len(sel),
            "fwd12m_median_pct": fwd[len(fwd) // 2],
            "fwd12m_positive_pct": 100.0 * sum(1 for x in fwd if x > 0) / len(fwd),
            "fwd12m_worst_pct": fwd[0],
            "signal_vs_hold_12m": math.exp(sum(math.log(r[2]) for r in sel) / len(sel)),
        })
    return out


def _which(buckets, v):
    for name, lo, hi in buckets:
        if lo <= v < hi:
            return name
    return buckets[-1][0]


def _percentile(values, v):
    return 100.0 * sum(1 for x in values if x < v) / max(len(values), 1)


def _read(name, cur, base_hit):
    if "fwd12m_median_pct" not in cur:
        return "Too few days at this level to say anything."
    hit = cur["fwd12m_positive_pct"]
    ratio = cur["signal_vs_hold_12m"]
    if hit >= base_hit + 5:
        lean = "the year that followed was stronger than usual for a 3x fund"
    elif hit <= base_hit - 5:
        lean = "the year that followed was weaker than usual for a 3x fund"
    else:
        lean = "the year that followed was about average for a 3x fund"
    if ratio >= 1.1:
        edge = "and the 5/218 signal came out ahead of holding on average, this is where it earns its keep"
    elif ratio <= 0.9:
        edge = "and holding came out ahead of the 5/218 signal on average, the rule costs money here"
    else:
        edge = "and the 5/218 signal and holding came out about even"
    return "%s: %s (%d%% of the time positive, median %+.0f%%), %s (%.2fx)." % (
        name, lean, hit, cur["fwd12m_median_pct"], edge, ratio)


def compute(ndx, ff, vix, cpi, vix_quote=None):
    """Builds the two indicator blocks from FRED series since 1986 and an optional live VIX quote."""
    syn = _synthetic(ndx, ff)
    dates = [d for d, _ in ndx]
    f = stats.rolling_sma(syn, stats.FAST)
    s = stats.rolling_sma(syn, stats.SLOW)
    lw_h = [0.0]
    lw_s = [0.0]
    for i in range(1, len(syn)):
        r = syn[i] / syn[i - 1]
        lw_h.append(lw_h[-1] + math.log(r))
        on = s[i - 1] is not None and f[i - 1] > s[i - 1]
        lw_s.append(lw_s[-1] + (math.log(r) if on else 0.0))

    vix_map = dict(vix)
    cpi_tab = _cpi_lookup(cpi)
    vrows, crows = [], []
    k = 0
    last_v = None
    cur_cpi = None
    for i, d in enumerate(dates):
        if d in vix_map:
            last_v = vix_map[d]
        got, k = _known_on(cpi_tab, d, k)
        if got:
            cur_cpi = got
        if d < START or i + FWD >= len(dates):
            continue
        fwd = (math.exp(lw_h[i + FWD] - lw_h[i]) - 1) * 100
        ratio = math.exp((lw_s[i + FWD] - lw_s[i]) - (lw_h[i + FWD] - lw_h[i]))
        if last_v is not None:
            vrows.append((last_v, fwd, ratio))
        if cur_cpi is not None:
            crows.append((cur_cpi[2], fwd, ratio))
    base_hit = 100.0 * sum(1 for r in vrows if r[1] > 0) / max(len(vrows), 1)

    v_date, v_close = vix[-1]
    v_level = vix_quote["price"] if vix_quote else v_close
    v_prev = vix_quote["prev_close"] if vix_quote else vix[-2][1]
    v_vals = [v for _, v in vix]
    v_year = v_vals[-252:]
    v_stats = _bucket_stats(vrows, VIX_BUCKETS)
    v_bucket = _which(VIX_BUCKETS, v_level)
    v_cur = next(b for b in v_stats if b["bucket"] == v_bucket)
    spike = vix_quote is not None and vix_quote["prev_close"] > 0 and v_level / vix_quote["prev_close"] >= 1.5 and v_level >= 25
    v_read = _read("VIX", v_cur, base_hit)
    if spike:
        v_read += " Today's jump is a one day fear spike; such spikes have clustered near short term bottoms, not tops."
    v_read += " The VIX measures fear now, it does not forecast; it never overrides the rule."

    c_pub, c_month, c_yoy = cpi_tab[-1]
    six = next((t for t in reversed(cpi_tab) if t[1] <= _shift_month(c_month, -6)), None)
    c_trend = c_yoy - six[2] if six else 0.0
    c_stats = _bucket_stats(crows, CPI_BUCKETS)
    c_bucket = _which(CPI_BUCKETS, c_yoy)
    c_cur = next(b for b in c_stats if b["bucket"] == c_bucket)
    trend_word = "rising" if c_trend > 1 else ("falling" if c_trend < -1 else "flat")
    c_read = _read("Inflation", c_cur, base_hit)
    if trend_word == "rising":
        c_read += " It is rising over six months, historically the weaker setting for leveraged holding."
    elif trend_word == "falling":
        c_read += " It is falling over six months, historically the friendlier setting for leveraged holding."
    else:
        c_read += " It is flat over six months."

    return {
        "available": True,
        "sample": {"start": max(START, dates[0]), "end": dates[-1], "days": len(vrows), "base_positive_pct": base_hit},
        "vix": {
            "level": v_level, "live": bool(vix_quote), "when": (vix_quote or {}).get("when", ""),
            "close": v_close, "close_date": v_date, "prev_close": v_prev,
            "change_pct": (v_level / v_prev - 1) * 100,
            "pct_rank_1y": _percentile(v_year, v_level), "pct_rank_all": _percentile(v_vals, v_level),
            "bucket": v_bucket, "spike": spike, "buckets": v_stats, "read": v_read,
        },
        "inflation": {
            "yoy_pct": c_yoy, "month": c_month, "published": c_pub,
            "six_months_ago_pct": six[2] if six else None, "trend_pts": c_trend, "trend": trend_word,
            "bucket": c_bucket, "buckets": c_stats, "read": c_read,
        },
    }


def _shift_month(ym, n):
    y, m = int(ym[:4]), int(ym[5:7])
    t = y * 12 + (m - 1) + n
    return "%04d-%02d" % (t // 12, t % 12 + 1)
