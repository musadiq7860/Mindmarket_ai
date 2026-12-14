# Mindmarket AI

A research-first crypto market dashboard with experimental signals and a local virtual paper portfolio. It is **not a real-money trading bot**: only manually confirmed Binance Futures Testnet limit orders are supported after explicit opt-in. Signals and model evaluations are unvalidated and do not establish profitability.

## What is built

- FastAPI backend, SQLAlchemy persistence, SQLite local development, and PostgreSQL support.
- Candle validation/storage, UTC timestamps, health and data-quality endpoints.
- Kraken public Spot adapter for XBT/USD (`XBTUSD`), configured in personal/research-only mode.
- DNS-over-HTTPS fallback for Kraken when the system resolver cannot resolve its API hostname; Kraken TLS certificate validation remains enabled.
- Capped-retry REST collector that records each new closed-candle signal once.
- Experimental, explainable EMA(20)/EMA(50) and five-candle momentum baseline; signal history and dashboard display.
- Local historical backtest, chronological holdout, and repeated-window evaluation with dashboard summaries, next-candle execution, and explicit fee/slippage assumptions.
- Manual logistic-regression training with a chronological holdout for next-candle direction classification; no model is saved or connected to signals/orders.
- Single-user local paper portfolio with manual virtual buys/sells, estimated fees and slippage, trade history, account reset, and stale-data rejection.
- User-input paper sizing and leverage scenarios with explicit margin/liquidation limitations.
- Optional, manually confirmed BTCUSDT LIMIT orders on Binance USDⓈ-M Testnet only; fixed demo host, disabled by default, capped at 250 USDT notional, and no mainnet route.
- In-app notices when the observed research signal changes during the current dashboard session.
- Spot last-trade price polling every five seconds and a separately gated BTCUSDT perpetual setup feed.
- React, Vite, TypeScript dashboard.

## What remains / current issues

- This environment's system resolver returns a DNS failure for `api.kraken.com`. The app now retries that hostname through Cloudflare DNS-over-HTTPS when needed. A live poll successfully stored Kraken candles and a corresponding research signal; only the hostname lookup goes to Cloudflare, while candle traffic remains TLS-verified to Kraken.
- Commercial data rights are unconfirmed. Public/no-key access does not establish permission for commercial use; confirm provider terms before offering data or derived signals to customers.
- The fixed rule was evaluated on 719 daily candles across five sequential windows: 2/5 windows were positive, the mean return was +1.66%, and the median was -4.43% at default modeled costs. Only 7 trades occurred; at higher modeled costs the mean was negative. This is weak, regime-dependent evidence, not proof of an edge or future profitability.
- The futures rule failed a six-month Binance BTCUSDT perpetual walk-forward run (2026-06-14 to 2026-12-14): mean return -93.63% across five windows, 0/5 positive, versus -4.56% mean buy-and-hold. The model assumed 1x notional, 5 bps fees and 2 bps slippage per side, and included funding; this simulated result is not an executable-fill estimate. Consequently the latest-futures endpoint suppresses all LONG/SHORT levels and returns `NO_TRADE` until the rule is redesigned and independently validated.
- A separate exploratory screen tested fixed long-only hourly alternatives on 17,520 BTCUSDT perpetual candles and 2,190 funding records (2024-12-14 to 2026-12-14): 50/200 SMA cross, close above SMA200, and 55/20 Donchian breakout. With next-hour-open execution, 1x notional, historical funding, and assumed 5 bps fees / 2 bps slippage per side, all three lost money in the last 30% holdout (-7.67%, -17.63%, and -27.76%, respectively); buy-and-hold returned -45.05%. None beat a flat-cash 0% nominal return, so none is enabled as a signal. This single holdout and simplified simulation do not establish an edge.
- A five-year daily screen (2021-12-12 to 2026-12-13; 1,828 candles and 5,484 funding records) compared fixed 12-1 momentum, close above SMA200, SMA50/200 cross, and 55/20 Donchian rules. The last 366-day holdout returned -50.22%, +1.24%, -43.37%, and -14.02%, respectively, versus -50.27% for buy-and-hold, at 1x notional with historical funding and 5/2 bps assumed fees/slippage per side. The daily SMA200 filter fell to +1.07% under 10/5 bps costs and changed position only twice, which is too little evidence to infer an edge. Older funding records omit mark prices, so the evaluator used daily-open price proxies for those funding charges. These inconsistent, low-trade-count results are not validation and do not justify enabling or selling signals.

`POST /api/v1/signals/futures/sma200/evaluation` reruns the daily close-above-SMA200 research evaluation using at least five years of BTCUSDT futures data. It reports an 80/20 chronological split, next-daily-open execution, 1x long/flat exposure, funding, default modeled costs and a higher-cost holdout. Empty historical funding mark prices use the closest prior daily open as a proxy. The endpoint emits no live signal or order and does not establish profitability.
- Market-data rights are not confirmed; the local paper account has no authentication and must not be exposed as a public or multi-user service.
- Browser push notifications and robust, independently replicated futures validation are not implemented. The futures walk-forward route is a local research diagnostic, not validation of live performance. ML results are a single chronological research evaluation, not robust validation.

The UI/API should show unavailable or `NO_TRADE` when data is missing, insufficient, gapped, or stale. No synthetic market prices are used.

## Data source and licensing

The default `.env.example` selects Kraken Spot in `research-only` mode. No API key is needed for the public endpoint. Treat this as personal research only until Kraken's applicable terms and any necessary permissions are confirmed. Binance is an optional provider behind a separate license-confirmation gate. `MARKET_DATA_LICENSE_CONFIRMED=true` is an operator attestation, not a license or legal determination.

## Windows setup

Requirements: Python 3.12+, Node.js 20.19+ or 22.12+, and npm. SQLite is used by default. PostgreSQL is supported with `psycopg`; install and start PostgreSQL separately if needed.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
python -m alembic upgrade head
python -m uvicorn backend.app.main:app --reload
```

In another PowerShell terminal:

```powershell
Set-Location frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open the Vite URL printed in the terminal (normally `http://localhost:5173`). FastAPI docs are at `http://localhost:8000/docs`; health is at `http://localhost:8000/api/v1/health`.

To use PostgreSQL, set `DATABASE_URL` in the root `.env`, for example:

```text
DATABASE_URL=postgresql+psycopg://mindmarket:change-me@localhost:5432/mindmarket
```

Run database migrations after changing `DATABASE_URL`. Keep `.env` files and credentials out of version control.

## Market-data configuration

The default `.env.example` uses:

```text
MARKET_DATA_PROVIDER=kraken_spot
MARKET_DATA_LICENSE_CONFIRMED=false
MARKET_DATA_RESEARCH_ONLY=true
MARKET_DATA_DOH_FALLBACK_ENABLED=true
MARKET_DATA_DOH_RESOLVER_URL=https://cloudflare-dns.com/dns-query
```

The dashboard requests the configured spot last-trade ticker every five seconds. When the futures data gate is enabled, its ticker is also requested every five seconds. Stored OHLC candles and the spot research signal continue updating on the slower candle-collector schedule. Live quotes are shown separately from the last closed candle, including as a distinct chart price line.

The DNS fallback runs only after normal resolution/connection fails for Kraken's API hostname. It queries the configured HTTPS resolver for public IPv4 records, connects to the returned address, and continues TLS verification for `api.kraken.com`. Cloudflare receives the hostname lookup only. Disable the fallback if your network policy does not allow DNS-over-HTTPS.

To select Binance instead, verify that your intended research use is permitted, then set `MARKET_DATA_PROVIDER=binance_spot`, `MARKET_DATA_BASE_URL=https://data-api.binance.vision`, and `MARKET_DATA_LICENSE_CONFIRMED=true`. Its public-data terms do not grant commercial rights; do not use that source for commercial signals, execution, or third-party distribution.

The optional BTCUSDT USDⓈ-M perpetual setup uses Binance public market data at `https://fapi.binance.com` and five-minute candles. Review [Binance's futures market-data documentation](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data), applicable terms, and availability in your region before enabling it with `FUTURES_MARKET_DATA_LICENSE_CONFIRMED=true`; this separate gate defaults to false. It does not require credentials, submit orders, or enable futures execution.

The optional test order panel connects only to Binance's [USDⓈ-M demo/testnet REST API](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/general-info), fixed in code at `https://demo-fapi.binance.com`; there is no configurable or fallback mainnet host. Create testnet-only API credentials, keep them in the backend `.env`, and set `FUTURES_TESTNET_TRADING_ENABLED=true` to opt in. The default is false and the hard maximum is 250 USDT notional per LIMIT order (a lower cap can be configured). The UI requires a typed phrase and a browser confirmation; orders are never submitted automatically from a signal or calculator, and leverage is never set. Orders use the existing leverage/margin configuration of the testnet account; the app does not inspect or change those settings. Open testnet orders can be cancelled in the UI. Do not use mainnet credentials here.

The continuous REST candle poller starts only when a provider is configured and its required gate is enabled. It first loads up to 720 recent candles to warm up the signal baseline, then fetches the latest two candles on the configured schedule, retries failures with capped exponential backoff, and shuts down with the API. The live ticker is polled separately every five seconds. These are REST polls, not WebSocket streams, and they do not backfill downtime. The manual ingestion endpoint can request up to Kraken's 720-candle OHLC limit for a chosen interval, such as `POST /api/v1/market/ingest?interval=1d&limit=720`; this fetches recent API history, not Kraken's [full downloadable archive](https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data?mode=consumerapp). The quality endpoint counts gaps only between stored candles.

## Research signals

`GET /api/v1/signals/latest` returns the latest experimental signal; `GET /api/v1/signals/history?limit=50` returns recorded history. The collector stores at most one signal per venue, symbol, interval, candle, and rule version.

The baseline needs at least 60 recent closed candles. It emits `NO_TRADE` for insufficient, stale, gapped, or invalid-price data. Otherwise it compares EMA(20) and EMA(50) with five-candle momentum using exploratory 0.1% thresholds. Results are `BUY`, `SELL`, or `HOLD`; `SELL` means exit/avoid only, not a short position. These labels are research outputs, **not financial advice or recommendations**. The thresholds are not calibrated; the historical rolling-window diagnostic is small and not robust out-of-sample validation. There is no probability or profit claim.

`GET /api/v1/signals/backtest?interval=1d&limit=720` simulates that rule against the latest contiguous segment of locally stored closed candles for the selected interval (default: configured interval). The dashboard can switch between recent 1-minute data and stored 1-day history. Fetch up to Kraken's 720-candle API limit with `POST /api/v1/market/ingest?interval=1d&limit=720`; this returns about two years of daily candles, not Kraken's full downloadable archive. Earlier candles before a gap are excluded and reported. Backtests use next-candle-open fills, long-only spot positions, forced end-of-window liquidation, and default assumptions of 10 bps fees plus 5 bps slippage per side; all are adjustable as query parameters. They report a same-window buy-and-hold comparison, trades, estimated costs, and drawdown. They do not fetch extra history, and results are in-sample, sensitive to assumptions, and **not validation, a forecast, or evidence of a trading edge**. The first 60 candles warm up the rule; the backtest requires at least 61 contiguous closed candles.

`GET /api/v1/signals/holdout?interval=1d&limit=720` compares a fixed 70/30 chronological development/holdout split using the same execution and cost assumptions. Indicators in the holdout use only prior candles; the first holdout fill is at the first holdout candle open. It requires enough latest contiguous data to provide at least 61 candles in each segment (204 total for a complete window). This is a single, short sample—not walk-forward validation, parameter calibration, or proof of a trading edge.

`GET /api/v1/signals/rolling-evaluation?interval=1d&limit=720&window_count=5` evaluates the fixed rule in 3–10 sequential, non-overlapping test windows. Each window gets only the prior 60 candles as indicator warm-up; each is simulated with a separate starting balance, and the reported mean/median returns are not compounded. At least 60 initial warm-up candles plus 61 test candles per window are required (365 candles for the default five windows). This is a repeated historical diagnostic, not model training, parameter tuning, or proof of future profitability.

`POST /api/v1/signals/ml/train?interval=1d&limit=720` manually fits a standardized logistic-regression classifier on the earlier 80% of the latest contiguous closed candles, then evaluates next-candle up/down direction on the later 20%. At least 240 candles are required. The response compares holdout accuracy with a majority-class baseline and reports sample counts/timestamps. Features use only current and prior candles; the pipeline scaler is fit only on training data. This is a small, single chronological holdout: accuracy is not a probability of profit, no model is persisted, no live prediction is emitted, and results are not connected to testnet orders.

`GET /api/v1/signals/futures/latest` evaluates the experimental BTCUSDT perpetual rule against the latest 60 closed five-minute candles, but currently suppresses every `LONG`/`SHORT` result and its levels. It returns `NO_TRADE` because the fixed rule lost in all five windows of the recorded six-month evaluation; it must be redesigned and independently validated before signals are enabled. Missing, stale, gapped, or insufficient candles also produce `NO_TRADE`. Times are displayed in Pakistan Standard Time (PKT). The app does not set leverage.

`POST /api/v1/signals/futures/backtest` manually downloads at least 90 days (default: about six months) of BTCUSDT 5-minute futures candles and matching funding history, then measures this fixed, untuned setup rule in five sequential evaluation windows. It uses 1x notional without leverage, next-candle limit-entry assumptions, conservative stop-first handling if stop and target both appear touched in one OHLC candle, and configurable assumed fees/slippage (defaults 5/2 bps per side). Funding is charged or credited from historical funding records. It reports each window, a same-window buy-and-hold comparison, trades, drawdown, costs and funding. This is a simplified OHLC simulation: intrabar order is unknown, fills and costs can differ materially, and liquidations are not simulated. It does not choose profitable parameters or enable live orders. A positive result is not proof of an edge or a profit guarantee; a weak or negative result should be treated as a reason not to trade.

## Paper portfolio

The dashboard's virtual paper portfolio starts with a local USD 10,000 balance. It supports manually entering a virtual buy budget and selling the entire open position. Simulated fills use the latest closed candle close with estimated 10 bps fees and 5 bps slippage per side; they are not order-book fills or predictions of executable prices. Paper trades are refused when the latest candle is missing, invalid, or more than three configured candle intervals old. The dashboard shows cash, estimated equity and P&L, position, market-data freshness, and recent trade history.

`GET /api/v1/paper/account` reads the local account. `POST /api/v1/paper/trades/buy` accepts `{"quote_budget":"1000"}`; `POST /api/v1/paper/trades/sell` closes the entire virtual position. `POST /api/v1/paper/account/reset` accepts an `initial_balance` and the exact confirmation string `RESET_PAPER_ACCOUNT`; it erases the paper trade history and open position. All responses explicitly report `live_orders_enabled: false`. Applying the schema uses the normal `python -m alembic upgrade head` setup command.

This is one local account (`id=1`), without user authentication or multi-user concurrency safeguards. Keep the API bound to a trusted local environment; do not expose it publicly. Paper results are not evidence of profitability and must not be interpreted as investment advice.

The risk panel calculates illustrative quantity from account equity, a risk percentage, entry, and stop values entered by the user. It also shows notional, initial-margin arithmetic, stop loss relative to initial margin, and a theoretical margin-exhaustion level for the user-entered leverage. It flags when the initial-margin arithmetic exceeds the entered equity. The exhaustion level is **not a liquidation-price estimate**; real liquidation depends on maintenance-margin tiers, fees, funding, slippage, account mode, and exchange rules. Inputs are not recommendations and are not passed automatically to either paper trades or testnet orders.

Testnet order creation is manual and limited to BTCUSDT LIMIT orders on the fixed Binance demo host. The server requires the opt-in setting, testnet-only API credentials, exact confirmation, and a maximum notional of 250 USDT. Testnet trading is a software integration check, not a realistic fill simulation. This local app has no user authentication; keep it bound to localhost and never put live/mainnet credentials in its configuration.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Database and market-data-provider status |
| `GET` | `/api/v1/market/candles?symbol=XBTUSD&interval=1m&limit=300` | Read stored candles |
| `GET` | `/api/v1/market/quality?symbol=XBTUSD&interval=1m` | Count missing intervals within stored candles |
| `GET` | `/api/v1/market/ticker` | Read the configured spot market's latest last-trade price |
| `GET` | `/api/v1/market/futures/ticker` | Read BTCUSDT perpetual last-trade price (requires futures data gate) |
| `POST` | `/api/v1/market/ingest?limit=500` | Fetch recent candles; requires provider and licensing gate |
| `GET` | `/api/v1/signals/latest` | Evaluate and return the latest configured research signal |
| `GET` | `/api/v1/signals/history?limit=50` | Read recorded research signals |
| `GET` | `/api/v1/signals/backtest?limit=720` | Run an in-sample simulation on stored candles |
| `GET` | `/api/v1/signals/holdout?limit=720` | Compare chronological development and holdout windows |
| `GET` | `/api/v1/signals/rolling-evaluation?interval=1d&limit=720&window_count=5` | Evaluate a fixed rule across chronological test windows |
| `POST` | `/api/v1/signals/ml/train?interval=1d&limit=720` | Train/evaluate a research-only classifier on a chronological split |
| `GET` | `/api/v1/signals/futures/latest` | Return experimental BTCUSDT perpetual setup levels (requires futures data gate) |
| `POST` | `/api/v1/signals/futures/backtest` | Evaluate fixed futures setup over 90+ days with funding and walk-forward windows |
| `POST` | `/api/v1/signals/futures/sma200/evaluation` | Evaluate the daily SMA200 long/flat research candidate on five years of funding-aware history |
| `POST` | `/api/v1/paper/risk-scenario` | Calculate a user-entered paper sizing/leverage scenario |
| `GET` | `/api/v1/futures/testnet/status` | Read testnet gate status without exposing credentials |
| `POST` | `/api/v1/futures/testnet/orders` | Submit a manually confirmed BTCUSDT LIMIT order on testnet only |
| `POST` | `/api/v1/futures/testnet/orders/{order_id}/cancel` | Cancel a testnet order |
| `GET` | `/api/v1/paper/account` | Read the local virtual account, position, and recent simulated trades |
| `POST` | `/api/v1/paper/trades/buy` | Simulate a virtual buy using a USD quote budget |
| `POST` | `/api/v1/paper/trades/sell` | Simulate selling the entire virtual position |
| `POST` | `/api/v1/paper/account/reset` | Reset virtual balance and erase paper history after explicit confirmation |

Supported candle intervals follow the provider formats; calendar-month signal evaluation is not supported.

## Project layout

```text
backend/app/       FastAPI routes, settings, database models, and market-data adapter
backend/tests/     Focused validation and API tests
frontend/src/      React dashboard, API client, and chart
data/              Local SQLite database (ignored by Git)
models/            Local model artifacts (ignored by Git)
```

## Checks

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\ruff.exe check backend
Set-Location frontend
npm run lint
npm run build
```

Signals, ML evaluations, and backtest outputs are experimental and unvalidated. Paper trading is local simulation; optional exchange orders are limited to the separate Binance Futures Testnet. No mainnet or real-money order execution is implemented.
