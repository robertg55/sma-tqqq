# CLAUDE.md

## What this project is

sma-tqqq is a zero-dependency Python 3.10+ web dashboard for one mechanical
long/flat trading signal on TQQQ (the 3x leveraged Nasdaq-100 ETF): **hold
TQQQ while its 5-day average close is above its 218-day average; otherwise
sit in cash.** Decisions use official closes only; the live quote on the
page is informational. The page carries its own receipts — a ten-year
backtest and a dot-com crash replay — plus a secondary "crash brake" level
(40% below TQQQ's 1-year peak) and the exact close that would flip the
signal next session. It is a mechanical indicator, not financial advice.

## How it runs

- **Local**: `python3 -m sma_tqqq` serves http://127.0.0.1:8742. The
  systemd user service is named `sma-tqqq`
  (`scripts/install-autostart.sh`; restart with
  `systemctl --user restart sma-tqqq`).
- **AWS**: Lambda `sma-tqqq` in us-east-1 (handler `sma_tqqq.aws.handler`,
  cache in the S3 bucket named by its `SMA_TQQQ_S3_BUCKET` env var,
  reserved concurrency 2) behind CloudFront distribution `E3G3SD5JAWJ0EB`
  at https://d10rsbyet4uff1.cloudfront.net. Deploy with
  `scripts/deploy-aws.sh` (AWS CLI profile `perso`;
  `--configure` also reapplies handler/timeout/memory). CloudFront caches
  for ~5 minutes and drops query strings, so `?refresh=1` never reaches
  the Lambda — that is deliberate.

## Architecture

- `sources.py` — the only place the rest of the app fetches market data
  from. Provider chain (yahoo → alphavantage if
  `SMA_TQQQ_ALPHAVANTAGE_KEY` is set → nasdaq), the JSON file cache, and a
  120s cooldown after a full-chain failure so later fetches fail instantly.
- `yahoo.py` — primary source; one chart-API request returns years of
  daily closes plus the live quote. Partial same-day bars are dropped so
  decisions stay on official closes.
- `alphavantage.py` — optional keyed backup (free key, 25 requests/day).
- `nasdaq.py` — the original source, kept as a 5-second last resort: the
  API rejects all non-browser clients since mid-December 2026.
- `fred.py` — 2000-era series for the crash replay (FRED CSV, reliable).
- `server.py` — `gather()` assembles data; `page_html()` / `status_json()`
  build output for both the local `ThreadingHTTPServer` and `aws.py`.
- `stats.py` (FAST=5, SLOW=218), `backtest.py`, `chart.py` (inline SVG),
  `web.py` (single-page HTML, dark theme).
- Configuration via environment or a gitignored `.env` (table in README).

## Hard rules

- The local app stays dependency-free: Python stdlib only. `boto3` may be
  imported only inside `aws.py` (the Lambda runtime bundles it).
- Fetches must fail fast — seconds, not minutes. A dead or throttled
  source must never hang the page: render the stale cache with the warning
  banner instead. The December 2026 Nasdaq cutoff hung both deployments
  for a week; do not reintroduce long timeouts or unbounded retries.
- Routes are `/`, `/api/status`, `/healthz`; `/healthz` must answer
  instantly without touching the network.
- The public AWS handler never forces a refetch, whatever the request
  says.
