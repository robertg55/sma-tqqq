# sma-tqqq

A tiny web dashboard for a moving average long/flat signal on TQQQ. It runs on your own machine (or as an AWS Lambda behind CloudFront, see below), fetches fresh data whenever you open the page, and tells you plainly: in market (hold or buy TQQQ) or out (sell, sit in cash). No accounts, no database, no required API keys, and zero Python dependencies.

## Data sources

Quotes and daily closes come from Yahoo Finance's public chart API first. Nasdaq's API, the original source, started rejecting all non-browser clients in mid-December 2026; it stays as a last-resort fallback in case it comes back. Every fetch fails fast (seconds, not minutes), and when every source is down the page still renders instantly from the last good data with a stale warning, instead of hanging.

CNBC's public quote API is the keyless backup: Yahoo first, CNBC second. Optionally, set `SMA_TQQQ_ALPHAVANTAGE_KEY` (free key from [alphavantage.co](https://www.alphavantage.co/support/#api-key), 25 requests/day is plenty here) and Alpha Vantage slots in after those as a keyed backup. The 2000-era series for the crash replay still come from FRED.

## The rule it implements

One long/flat signal (TQQQ 5/218): hold TQQQ while its own 5 day average close is above its 218 day average. When the fast line crosses below, sell everything to cash; when it crosses back above, buy back in. The smoothed short side filters one day head fakes, and computing both lines on the leveraged fund itself makes exits more aggressive in bad regimes. Earlier versions also tracked the classic index SMA200 signal; the 5/218 beat it in both the decade backtest and the crash replay, so the dashboard now follows only the 5/218.

Decisions use official closes only; the live quote on the page is informational. The page also shows a secondary "crash brake" level (40 percent below TQQQ's 1 year peak) that deep drawdown backtests favored, the exact TQQQ close that would flip the signal at the next session, and crossing counts.

This is a mechanical indicator, not financial advice.

## Built in backtests

The page carries its own receipts, recomputed from freshly fetched data:

- Ten year backtest: the signal and plain buy and hold start with $10,000 on the first session that has a full 218 day warmup, then trade their rules at official closes through today. Shown as a log scale wealth chart plus final wealth, yearly growth, worst drop, time invested and trade counts.
- Dot-com stress test: the Nasdaq-100's real daily path around its March 2000 peak through the end of 2003 (83% down at the bottom) is replayed with today standing at the exact peak. The whole era series, melt-up year included, is scaled so the peak equals today's prices, which puts both averages where they sat at the top; since scaling moves no crossing, the signal's sell day lands on the same session as in the real tape. TQQQ is simulated at 3 times the daily index move minus the financing costs of that era. A trigger chart shows the melt-up and crash around a today-equals-the-peak divider with the exact sell day, and the text notes how much sooner the sell would come against today's real, much smaller gap. Both strategies enter the crash with their wealth from the ten year backtest.

The 2000 era index and fed funds series, and the long index, VIX, CPI and rate histories behind the macro section, come from FRED and are cached in data/ like everything else. The top of the page also has a plain words explainer of TQQQ and the strategy for first time visitors.

## Quick start

Requires Python 3.10+ and nothing else.

```bash
git clone https://github.com/robertg55/sma-tqqq.git
cd sma-tqqq
python3 -m sma_tqqq
```

Open http://127.0.0.1:8742 in a browser. Every visit uses cached data when it is fresh and refetches when it is not; add `?refresh=1` to force a refetch. The page auto refreshes every 5 minutes.

Poetry users can instead run `poetry install` and then `poetry run sma-tqqq`.

## Start automatically with the PC (Linux, systemd)

```bash
scripts/install-autostart.sh
```

This installs a systemd user service that starts the server at every login and restarts it if it crashes. To have it up even before anyone logs in, additionally run `loginctl enable-linger $USER` once. Remove everything with `scripts/uninstall-autostart.sh`.

## Hosting it on AWS (serverless)

The same code runs as a single Lambda function behind CloudFront, with the JSON cache in S3 instead of data/. `sma_tqqq/aws.py` is the handler (`sma_tqqq.aws.handler`); setting `SMA_TQQQ_S3_BUCKET` switches the cache to that bucket (boto3 is imported only in that mode, so the local app stays dependency free).

One time setup, all within the free tier at hobby traffic: a private S3 bucket for the cache, an IAM role with basic execution plus GetObject and PutObject on that bucket, the function itself (python3.12, 256 MB, 60 s timeout, the env var above), a function URL with AWS_IAM auth, and a CloudFront distribution whose origin is that function URL with an origin access control signing requests, granted lambda:InvokeFunctionUrl for the distribution. After that, every code change ships with `scripts/deploy-aws.sh`.

Abuse protection is layered so a refresh spammer can neither run up the bill nor get the data API blocked: CloudFront caches every path for 5 minutes and its cache policy drops query strings, so `?refresh=1` never reaches the function (the public handler never forces a refetch anyway, and the page hides the refresh link); reserved concurrency caps the function at 2 parallel runs; and the function URL rejects anything not signed by CloudFront. The upstream APIs see at most one short fetch burst per cache expiry no matter the traffic. AWS has no hard spending cap, so a monthly budget with email alerts covers the rest.

## Macro context: the VIX and inflation

Below the signal cards the page shows two outside gauges the rule ignores, each with what it has historically meant for a 3x Nasdaq-100 fund. The VIX card shows CBOE's delayed quote (FRED's close when the quote is unavailable), its change on the day, where it sits against the past year and against every day since 1990, and its regime. The inflation card shows the latest CPI print as year over year inflation, the reading six months earlier and its trend.

Each card carries a table built from every trading day since 1991: for each regime, the median 3x fund return over the following 12 months, how often that year was positive, the worst case, and the average wealth of the 5/218 signal relative to holding over that year. Before TQQQ existed the fund is simulated from the Nasdaq-100 and fed funds exactly like the crash replay, and inflation is taken as it was known on the day, so each CPI print counts from its publication date. A one line read under each table says what the current regime has meant, and the VIX read flags a one day fear spike. The histories come from FRED and refresh daily.

## Phone alerts when the signal flips

The notifier posts to an [ntfy](https://ntfy.sh) topic, so the phone side is just the ntfy app subscribed to the topic named in `SMA_TQQQ_NTFY_TOPIC`. Pick a long random topic name: anyone who knows it can read and post to it. Nothing else is needed, no account and no extra Python packages.

Each run fetches the latest official closes, compares the signal with the one stored at the previous close, and sends a high priority push when it has flipped, with the close, both averages, the gap and the price that would flip it back. Every close is handled once, so it is safe to run several times an evening. Set `SMA_TQQQ_NTFY_HEARTBEAT=1` to also get a quiet daily message with the current state.

```bash
python3 -m sma_tqqq.notify --test
python3 -m sma_tqqq.notify
```

The first command sends a test push, the second checks the latest close and alerts on a flip.

On AWS, `scripts/install-notify-aws.sh` sets the topic on the function, deploys the code, and creates an EventBridge Scheduler rule that invokes the function with `{"action":"notify"}` on weekdays at 17:30 and 20:30 New York time, the second run covering evenings where the data provider posts the close late. Locally, the same check can run from a cron entry or a systemd timer after the close.

## Configuration

Copy `.env.example` to `.env` (gitignored) and edit as needed. Everything is optional; defaults are shown.

| Variable | Default | Meaning |
|---|---|---|
| SMA_TQQQ_HOST | 127.0.0.1 | Bind address. Keep loopback unless you want LAN access. |
| SMA_TQQQ_PORT | 8742 | Port the dashboard serves on. |
| SMA_TQQQ_HISTORY_TTL_MINUTES | 30 | How long fetched daily history is reused before refetching. |
| SMA_TQQQ_QUOTE_TTL_SECONDS | 120 | How long live quotes are reused before refetching. |
| SMA_TQQQ_DATA_DIR | ./data | Where fetched data is cached. |
| SMA_TQQQ_ALPHAVANTAGE_KEY | (unset) | Optional Alpha Vantage key, used as a backup data source. |
| SMA_TQQQ_REMOTE_CACHE | (empty) | URL of the deployed dashboard. When every direct source fails, the local server pulls that instance's cache, so a Yahoo rate limit on the home IP does not stale the page. |
| SMA_TQQQ_S3_BUCKET | (empty) | Lambda only: S3 bucket the cache files sync to between invocations. |
| SMA_TQQQ_NTFY_TOPIC | (empty) | ntfy topic that receives signal flip alerts. Alerts are off while it is empty. |
| SMA_TQQQ_NTFY_SERVER | https://ntfy.sh | ntfy server, for a self hosted instance. |
| SMA_TQQQ_NTFY_HEARTBEAT | 0 | Set to 1 to also send a low priority daily message with the current state. |

The ntfy topic is the one value worth keeping out of git, since knowing it is enough to read or spoof the alerts; the .env is gitignored for that reason.

## Endpoints

| Path | What it returns |
|---|---|
| `/` | The dashboard. |
| `/api/status` | The same numbers as JSON, for scripts or phone widgets. |
| `/healthz` | `ok`, for monitoring. |

## How data is handled

Fetched history and quotes are cached as JSON under `data/` (or the S3 bucket when deployed on AWS), which is gitignored along with `.env`; nothing fetched is ever committed. The decade of history used by the backtest refreshes daily, and the fixed 2000 era series from FRED is fetched once and kept. If a fetch fails, the page serves the cached data and shows a warning banner with the age of the last good fetch.

## Project layout

```
sma_tqqq/           the package: config, fetch + cache, stats, macro, chart, html, server, notify
systemd/            service template used by the install script
scripts/            autostart install and uninstall, AWS deploy and notifier setup
data/               local cache, created at runtime, never committed
```

## License

MIT

## Hosted on AWS (Lambda + CloudFront)

The same code runs as a Lambda function (`sma_tqqq.aws.handler`) behind a
CloudFront distribution, with the data cache in an S3 bucket named by the
`SMA_TQQQ_S3_BUCKET` Lambda environment variable. The public handler never
forces a refetch, answers `/healthz` instantly, and serves stale data with a
warning rather than hanging when the market sources are down.

After changing the code, redeploy with:

```bash
scripts/deploy-aws.sh              # update the function code
scripts/deploy-aws.sh --configure  # also (re)apply handler/timeout/memory
```

It uses the AWS CLI profile `perso` and region `us-east-1` by default;
override with `SMA_TQQQ_AWS_PROFILE`, `SMA_TQQQ_AWS_REGION`,
`SMA_TQQQ_FUNCTION`.
