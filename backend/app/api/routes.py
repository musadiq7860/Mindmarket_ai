import logging
from dataclasses import asdict
from datetime import UTC, datetime
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.database import get_session
from backend.app.market_data.binance import (
    SUPPORTED_INTERVALS,
    BinanceSpotClient,
    BinanceUsdMFuturesClient,
    ProviderError,
)
from backend.app.market_data.binance_testnet import (
    TESTNET_MAX_ORDER_NOTIONAL_USDT,
    TESTNET_SYMBOL,
    BinanceUsdMFuturesTestnetClient,
)
from backend.app.market_data.collector import collect_latest_candles
from backend.app.market_data.collector_state import collector_state
from backend.app.market_data.kraken import KrakenSpotClient
from backend.app.market_data.service import count_missing_intervals, interval_duration
from backend.app.models import Candle, ResearchSignal
from backend.app.paper_trading import (
    PAPER_FEE_BPS,
    PAPER_SLIPPAGE_BPS,
    PaperTradingError,
    get_paper_account_snapshot,
    place_paper_buy,
    place_paper_sell,
    reset_paper_account,
)
from backend.app.risk_calculator import calculate_paper_risk
from backend.app.schemas import (
    BacktestRead,
    CandleRead,
    ChronologicalHoldoutRead,
    ComponentHealth,
    DataQualityRead,
    FuturesBacktestWindowRead,
    FuturesSetupRead,
    FuturesSMA200EvaluationRead,
    FuturesWalkForwardRead,
    HealthRead,
    IngestRead,
    MarketTickerRead,
    MLEvaluationRead,
    PaperAccountRead,
    PaperAccountResetRequest,
    PaperBuyRequest,
    PaperPositionRead,
    PaperRiskRead,
    PaperRiskRequest,
    PaperTradeActionRead,
    PaperTradeRead,
    ResearchSignalRead,
    RollingEvaluationRead,
    TestnetCancelRequest,
    TestnetLimitOrderRequest,
    TestnetOrderRead,
    TestnetStatusRead,
)
from backend.app.signals.backtest import (
    BacktestResult,
    latest_contiguous_candles,
    run_backtest,
    run_chronological_holdout,
    run_rolling_evaluation,
)
from backend.app.signals.engine import RULE_VERSION
from backend.app.signals.futures_backtest import (
    DEFAULT_FEE_BPS,
    DEFAULT_INITIAL_BALANCE,
    DEFAULT_SLIPPAGE_BPS,
    FuturesWalkForwardResult,
    run_futures_walk_forward,
)
from backend.app.signals.futures_setup import (
    FUTURES_SETUP_RULE_VERSION,
    evaluate_futures_setup,
)
from backend.app.signals.futures_sma200 import (
    SMA200_RULE_VERSION,
    run_daily_sma200_evaluation,
)
from backend.app.signals.ml_evaluation import evaluate_next_candle_direction
from backend.app.signals.service import record_latest_signal

router = APIRouter()
logger = logging.getLogger(__name__)
FUTURES_SIGNALS_DISABLED_REASON = (
    "Trade signals are disabled: this rule lost in each of five windows in a "
    "six-month historical evaluation. Redesign and independent validation are "
    "required before considering any trade levels."
)


def market_data_status(settings: Settings) -> ComponentHealth:
    if settings.market_data_provider == "disabled":
        return ComponentHealth(status="blocked", detail="No market-data provider is configured.")
    if settings.market_data_provider == "kraken_spot" and not settings.market_data_research_only:
        return ComponentHealth(
            status="blocked",
            detail=(
                "Kraken is enabled only for personal/research use until "
                "commercial rights are confirmed."
            ),
        )
    if (
        settings.market_data_provider != "kraken_spot"
        and not settings.market_data_license_confirmed
    ):
        return ComponentHealth(
            status="blocked",
            detail=(
                "Provider use is disabled until its terms authorize the intended storage, "
                "analysis, and customer-facing use."
            ),
        )
    status, detail = collector_state.health(settings.market_data_poll_interval_seconds)
    if status == "available":
        if settings.market_data_provider == "kraken_spot":
            detail = "Kraken public BTC/USD Spot data is active for personal research only."
        else:
            detail = "Configured market-data provider is active."
    return ComponentHealth(status=status, detail=detail)


@router.get("/health", response_model=HealthRead)
def health(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HealthRead:
    try:
        session.execute(text("SELECT 1"))
        database_health = ComponentHealth(
            status="available", detail="Database connection is ready."
        )
    except SQLAlchemyError as error:
        logger.exception("Database health check failed")
        database_health = ComponentHealth(
            status="unavailable",
            detail=f"Database connection check failed ({type(error).__name__}).",
        )

    source_health = market_data_status(settings)
    status = (
        "healthy"
        if database_health.status == "available" and source_health.status == "available"
        else "degraded"
    )
    return HealthRead(
        status=status,
        database=database_health,
        market_data=source_health,
        market_data_provider=settings.market_data_provider,
        research_only=settings.market_data_research_only,
        license_confirmed=settings.market_data_license_confirmed,
        checked_at=datetime.now(UTC),
    )


@router.get("/market/candles", response_model=list[CandleRead])
def list_candles(
    symbol: str = Query(default="XBTUSD", min_length=3, max_length=32),
    interval: str = Query(default="1m", min_length=2, max_length=4),
    limit: int = Query(default=300, ge=1, le=1000),
    session: Session = Depends(get_session),
) -> list[CandleRead]:
    if interval not in SUPPORTED_INTERVALS:
        raise HTTPException(status_code=422, detail=f"Unsupported interval: {interval}")
    statement = (
        select(Candle)
        .where(Candle.symbol == symbol.upper(), Candle.interval == interval)
        .order_by(Candle.open_time.desc())
        .limit(limit)
    )
    candles = list(reversed(session.scalars(statement).all()))
    return [CandleRead.model_validate(candle) for candle in candles]


@router.get("/market/quality", response_model=DataQualityRead)
def inspect_data_quality(
    symbol: str = Query(default="XBTUSD", min_length=3, max_length=32),
    interval: str = Query(default="1m", min_length=2, max_length=4),
    limit: int = Query(default=1000, ge=2, le=5000),
    session: Session = Depends(get_session),
) -> DataQualityRead:
    if interval not in SUPPORTED_INTERVALS:
        raise HTTPException(status_code=422, detail=f"Unsupported interval: {interval}")
    try:
        duration = interval_duration(interval)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    statement = (
        select(Candle)
        .where(Candle.symbol == symbol.upper(), Candle.interval == interval)
        .order_by(Candle.open_time.desc())
        .limit(limit)
    )
    candles = list(reversed(session.scalars(statement).all()))
    missing_intervals = count_missing_intervals(
        [candle.open_time for candle in candles],
        duration,
    )
    return DataQualityRead(
        symbol=symbol.upper(),
        interval=interval,
        inspected_candles=len(candles),
        missing_intervals=missing_intervals,
        checked_at=datetime.now(UTC),
    )


def _source_venue(settings: Settings) -> str:
    if settings.market_data_provider == "kraken_spot":
        return "kraken_spot"
    return "binance_spot"


def _require_spot_market_data(settings: Settings) -> None:
    if settings.market_data_provider == "disabled":
        raise HTTPException(
            status_code=503,
            detail="Spot market data requires a configured provider.",
        )
    if settings.market_data_provider == "kraken_spot":
        if not settings.market_data_research_only:
            raise HTTPException(
                status_code=403,
                detail="Kraken paper trading is restricted to the configured research-only mode.",
            )
    elif not settings.market_data_license_confirmed:
        raise HTTPException(
            status_code=403,
            detail="Spot market data is disabled until the configured data-use gate is confirmed.",
        )


def _require_futures_market_data(settings: Settings) -> None:
    if not settings.futures_market_data_license_confirmed:
        raise HTTPException(
            status_code=403,
            detail=(
                "Futures research data is disabled until you review the provider terms and "
                "set FUTURES_MARKET_DATA_LICENSE_CONFIRMED=true."
            ),
        )


@lru_cache(maxsize=4)
def _kraken_client(
    base_url: str,
    timeout_seconds: float,
    dns_fallback_enabled: bool,
    doh_resolver_url: str,
) -> KrakenSpotClient:
    return KrakenSpotClient(
        base_url=base_url,
        timeout_seconds=timeout_seconds,
        dns_fallback_enabled=dns_fallback_enabled,
        doh_resolver_url=doh_resolver_url,
    )


def _binance_spot_client(settings: Settings) -> BinanceSpotClient:
    return BinanceSpotClient(
        settings.market_data_base_url,
        timeout_seconds=settings.market_data_timeout_seconds,
    )


def _binance_futures_client(settings: Settings) -> BinanceUsdMFuturesClient:
    return BinanceUsdMFuturesClient(
        settings.futures_market_data_base_url,
        timeout_seconds=settings.market_data_timeout_seconds,
    )


def _paper_account_read(
    session: Session,
    *,
    settings: Settings,
) -> PaperAccountRead:
    venue = _source_venue(settings)
    snapshot = get_paper_account_snapshot(
        session,
        venue=venue,
        symbol=settings.market_data_symbol.upper(),
        interval=settings.market_data_interval,
    )
    return PaperAccountRead(
        id=snapshot.account.id,
        initial_balance=snapshot.account.initial_balance,
        cash_balance=snapshot.account.cash_balance,
        equity=snapshot.equity,
        realized_pnl=snapshot.realized_pnl,
        unrealized_pnl=snapshot.unrealized_pnl,
        total_return_pct=snapshot.total_return_pct,
        position=(
            PaperPositionRead.model_validate(snapshot.position)
            if snapshot.position is not None
            else None
        ),
        recent_trades=[
            PaperTradeRead.model_validate(trade) for trade in snapshot.recent_trades
        ],
        market_data_as_of=snapshot.market_data_as_of,
        market_data_fresh=snapshot.market_data_fresh,
        fee_bps_per_side=PAPER_FEE_BPS,
        slippage_bps_per_side=PAPER_SLIPPAGE_BPS,
        live_orders_enabled=False,
    )


def _binance_testnet_client(settings: Settings) -> BinanceUsdMFuturesTestnetClient:
    api_key = settings.binance_futures_testnet_api_key
    api_secret = settings.binance_futures_testnet_api_secret
    if (
        api_key is None
        or api_secret is None
        or not api_key.get_secret_value().strip()
        or not api_secret.get_secret_value().strip()
    ):
        raise HTTPException(
            status_code=503,
            detail=(
                "Binance Futures Testnet credentials are not configured in the backend .env."
            ),
        )
    return BinanceUsdMFuturesTestnetClient(
        api_key=api_key.get_secret_value(),
        api_secret=api_secret.get_secret_value(),
        timeout_seconds=settings.market_data_timeout_seconds,
    )


def _require_testnet_orders(settings: Settings) -> None:
    if not settings.futures_testnet_trading_enabled:
        raise HTTPException(
            status_code=403,
            detail=(
                "Testnet order submission is disabled. Review the testnet setup before enabling it."
            ),
        )
    if not _testnet_credentials_configured(settings):
        raise HTTPException(
            status_code=503,
            detail="Binance Futures Testnet credentials are not configured in the backend .env.",
        )


def _testnet_credentials_configured(settings: Settings) -> bool:
    api_key = settings.binance_futures_testnet_api_key
    api_secret = settings.binance_futures_testnet_api_secret
    return bool(
        api_key is not None
        and api_secret is not None
        and api_key.get_secret_value().strip()
        and api_secret.get_secret_value().strip()
    )


@router.get("/paper/account", response_model=PaperAccountRead)
def paper_account(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> PaperAccountRead:
    return _paper_account_read(session, settings=settings)


@router.get("/market/ticker", response_model=MarketTickerRead)
async def market_ticker(
    settings: Settings = Depends(get_settings),
) -> MarketTickerRead:
    _require_spot_market_data(settings)
    symbol = settings.market_data_symbol.upper()
    client = (
        _kraken_client(
            settings.market_data_base_url,
            settings.market_data_timeout_seconds,
            settings.market_data_doh_fallback_enabled,
            settings.market_data_doh_resolver_url,
        )
        if settings.market_data_provider == "kraken_spot"
        else _binance_spot_client(settings)
    )
    try:
        price, observed_at = await client.fetch_ticker(symbol)
    except ProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return MarketTickerRead(
        venue=_source_venue(settings),
        symbol=symbol,
        price=price,
        observed_at=observed_at,
    )


@router.get("/market/futures/ticker", response_model=MarketTickerRead)
async def futures_market_ticker(
    settings: Settings = Depends(get_settings),
) -> MarketTickerRead:
    _require_futures_market_data(settings)
    symbol = settings.futures_market_symbol.upper()
    try:
        price, observed_at = await _binance_futures_client(settings).fetch_ticker(symbol)
    except ProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return MarketTickerRead(
        venue="binance_usdm_futures",
        symbol=symbol,
        price=price,
        observed_at=observed_at,
    )


@router.get("/signals/futures/latest", response_model=FuturesSetupRead)
async def latest_futures_setup(
    settings: Settings = Depends(get_settings),
) -> FuturesSetupRead:
    _require_futures_market_data(settings)
    symbol = settings.futures_market_symbol.upper()
    interval = settings.futures_market_interval
    try:
        candles = await _binance_futures_client(settings).fetch_candles(
            symbol,
            interval,
            100,
        )
    except ProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    setup = evaluate_futures_setup(candles, symbol=symbol, interval=interval)
    signals_disabled = setup.direction != "NO_TRADE"
    return FuturesSetupRead(
        venue="binance_usdm_futures",
        symbol=setup.symbol,
        interval=setup.interval,
        direction="NO_TRADE" if signals_disabled else setup.direction,
        setup_type="NO TRADE",
        rule_version=setup.rule_version,
        candle_time=setup.candle_time,
        generated_at=setup.generated_at,
        valid_until=setup.valid_until,
        reference_price=setup.reference_price,
        atr=setup.atr,
        entry_low=None if signals_disabled else setup.entry_low,
        entry_high=None if signals_disabled else setup.entry_high,
        target_1=None if signals_disabled else setup.target_1,
        target_2=None if signals_disabled else setup.target_2,
        target_3=None if signals_disabled else setup.target_3,
        stop_loss=None if signals_disabled else setup.stop_loss,
        reason=FUTURES_SIGNALS_DISABLED_REASON if signals_disabled else setup.reason,
        leverage_notice="No leverage is recommended or applied; futures carry liquidation risk.",
        sizing_notice="Position sizing is not calculated. Use only a demo account.",
        disclaimer=(
            "The signal rule is disabled after a severely negative historical evaluation. "
            "No levels are actionable, no profitability is established, and no live orders "
            "are sent."
        ),
        live_orders_enabled=False,
    )


@router.post("/signals/futures/backtest", response_model=FuturesWalkForwardRead)
async def futures_walk_forward_backtest(
    limit: int = Query(default=52_560, ge=26_280, le=210_000),
    window_count: int = Query(default=5, ge=3, le=10),
    initial_balance: float = Query(
        default=DEFAULT_INITIAL_BALANCE,
        gt=0,
        le=1_000_000_000,
    ),
    fee_bps: float = Query(default=DEFAULT_FEE_BPS, ge=0, le=100),
    slippage_bps: float = Query(default=DEFAULT_SLIPPAGE_BPS, ge=0, le=100),
    settings: Settings = Depends(get_settings),
) -> FuturesWalkForwardRead:
    _require_futures_market_data(settings)
    symbol = settings.futures_market_symbol.upper()
    interval = settings.futures_market_interval
    client = _binance_futures_client(settings)
    try:
        candles = await client.fetch_historical_candles(symbol, interval, limit)
        if not candles:
            raise HTTPException(
                status_code=502,
                detail="Binance returned no historical futures candles for evaluation.",
            )
        start_time_ms = int(candles[0].open_time.timestamp() * 1000)
        end_time_ms = int(candles[-1].close_time.timestamp() * 1000)
        funding_rates = await client.fetch_historical_funding_rates(
            symbol,
            start_time_ms=start_time_ms,
            end_time_ms=end_time_ms,
        )
        result = run_futures_walk_forward(
            candles,
            funding_rates,
            symbol=symbol,
            interval=interval,
            initial_balance=initial_balance,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            window_count=window_count,
        )
    except ProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return _futures_walk_forward_read(
        result,
        symbol=symbol,
        interval=interval,
        initial_balance=initial_balance,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
    )


@router.post(
    "/signals/futures/sma200/evaluation",
    response_model=FuturesSMA200EvaluationRead,
)
async def futures_sma200_evaluation(
    limit: int = Query(default=1_828, ge=1_825, le=3_650),
    initial_balance: float = Query(
        default=10_000,
        gt=0,
        le=1_000_000_000,
    ),
    fee_bps: float = Query(default=5, ge=0, le=100),
    slippage_bps: float = Query(default=2, ge=0, le=100),
    settings: Settings = Depends(get_settings),
) -> FuturesSMA200EvaluationRead:
    _require_futures_market_data(settings)
    symbol = settings.futures_market_symbol.upper()
    client = _binance_futures_client(settings)
    try:
        downloaded = await client.fetch_historical_candles(symbol, "1d", limit)
        candles = [
            candle for candle in downloaded if candle.close_time <= datetime.now(UTC)
        ]
        if not candles:
            raise HTTPException(
                status_code=502,
                detail="Binance returned no closed daily candles for SMA200 evaluation.",
            )
        funding_rates = await client.fetch_historical_funding_rates(
            symbol,
            start_time_ms=int(candles[0].open_time.timestamp() * 1000),
            end_time_ms=int(candles[-1].close_time.timestamp() * 1000),
        )
        result = run_daily_sma200_evaluation(
            candles,
            funding_rates,
            initial_balance=initial_balance,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
        )
    except ProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    return FuturesSMA200EvaluationRead(
        symbol=symbol,
        rule_version=SMA200_RULE_VERSION,
        candle_count=result.candle_count,
        funding_rate_count=result.funding_rate_count,
        split_time=result.split_time,
        initial_balance=result.initial_balance,
        fee_bps_per_side=result.fee_bps_per_side,
        slippage_bps_per_side=result.slippage_bps_per_side,
        development=asdict(result.development),
        holdout=asdict(result.holdout),
        stressed_holdout=asdict(result.stressed_holdout),
        full_sample=asdict(result.full_sample),
        disclaimer=(
            "Fixed daily close-above-SMA200 long/flat rule, with decisions executed at the "
            "next daily open, 1x notional, historical funding, fees and slippage. Missing "
            "funding mark prices use the daily open as a proxy. The last 20% is a single "
            "chronological holdout; this simulation does not establish a trading edge or "
            "validate live fills. No trade signal or live order is emitted."
        ),
    )


def _futures_walk_forward_read(
    result: FuturesWalkForwardResult,
    *,
    symbol: str,
    interval: str,
    initial_balance: float,
    fee_bps: float,
    slippage_bps: float,
) -> FuturesWalkForwardRead:
    return FuturesWalkForwardRead(
        symbol=symbol,
        interval=interval,
        rule_version=FUTURES_SETUP_RULE_VERSION,
        candle_count=result.candle_count,
        funding_rate_count=result.funding_rate_count,
        initial_balance=initial_balance,
        fee_bps_per_side=fee_bps,
        slippage_bps_per_side=slippage_bps,
        window_count=result.window_count,
        positive_windows=result.positive_windows,
        mean_return_pct=result.mean_return_pct,
        median_return_pct=result.median_return_pct,
        mean_buy_and_hold_return_pct=result.mean_buy_and_hold_return_pct,
        total_trades=result.total_trades,
        windows=[
            FuturesBacktestWindowRead.model_validate(asdict(window))
            for window in result.windows
        ],
        disclaimer=(
            "Fixed, untuned experimental rule evaluated in five chronological windows on "
            "1x notional with next-candle limit-entry assumptions, stop-first handling when "
            "both stop and target touch, taker fees, slippage, and historical funding. This "
            "simplified OHLC simulation is not an executable-fill model or proof of future "
            "profitability. No parameters were optimized on these windows."
        ),
    )


@router.post("/signals/ml/train", response_model=MLEvaluationRead)
def train_ml_research_model(
    interval: str | None = Query(default=None, min_length=2, max_length=4),
    limit: int = Query(default=1000, ge=240, le=5000),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MLEvaluationRead:
    research_interval = interval or settings.market_data_interval
    if research_interval not in SUPPORTED_INTERVALS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported candle interval: {research_interval}",
        )
    statement = (
        select(Candle)
        .where(
            Candle.venue == _source_venue(settings),
            Candle.symbol == settings.market_data_symbol.upper(),
            Candle.interval == research_interval,
            Candle.is_closed.is_(True),
        )
        .order_by(Candle.open_time.desc())
        .limit(limit)
    )
    candles = latest_contiguous_candles(list(reversed(session.scalars(statement).all())))
    try:
        result = evaluate_next_candle_direction(candles)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return MLEvaluationRead(
        venue=_source_venue(settings),
        symbol=settings.market_data_symbol.upper(),
        interval=research_interval,
        model_version=result.model_version,
        candle_count=result.candle_count,
        feature_sample_count=result.feature_sample_count,
        training_sample_count=result.training_sample_count,
        holdout_sample_count=result.holdout_sample_count,
        training_start_time=result.training_start_time,
        training_end_time=result.training_end_time,
        holdout_start_time=result.holdout_start_time,
        holdout_end_time=result.holdout_end_time,
        holdout_accuracy_pct=result.holdout_accuracy_pct,
        majority_baseline_accuracy_pct=result.majority_baseline_accuracy_pct,
        balanced_accuracy_pct=result.balanced_accuracy_pct,
        up_predictions=result.up_predictions,
        down_predictions=result.down_predictions,
        disclaimer=(
            "A logistic-regression classifier was fit only to the earlier 80% of these "
            "historical samples and measured on the later 20%. Accuracy describes next-candle "
            "direction classification, not probability of profit. The holdout is one limited "
            "historical test; no model is saved or used for live signals or orders."
        ),
    )


@router.post("/paper/risk-scenario", response_model=PaperRiskRead)
def paper_risk_scenario(request: PaperRiskRequest) -> PaperRiskRead:
    result = calculate_paper_risk(request)
    return PaperRiskRead(
        risk_budget=result.risk_budget,
        unit_risk=result.unit_risk,
        quantity=result.quantity,
        notional=result.notional,
        initial_margin=result.initial_margin,
        estimated_loss_at_stop=result.estimated_loss_at_stop,
        stop_loss_percent_of_initial_margin=result.stop_loss_percent_of_initial_margin,
        theoretical_margin_exhaustion_price=result.theoretical_margin_exhaustion_price,
        stop_loss_beyond_theoretical_margin_exhaustion=(
            result.stop_loss_beyond_theoretical_margin_exhaustion
        ),
        initial_margin_exceeds_equity=result.initial_margin_exceeds_equity,
        disclaimer=result.disclaimer,
    )


@router.get("/futures/testnet/status", response_model=TestnetStatusRead)
def futures_testnet_status(
    settings: Settings = Depends(get_settings),
) -> TestnetStatusRead:
    credentials_configured = _testnet_credentials_configured(settings)
    return TestnetStatusRead(
        symbol=TESTNET_SYMBOL,
        trading_enabled=settings.futures_testnet_trading_enabled,
        credentials_configured=credentials_configured,
        can_submit_orders=settings.futures_testnet_trading_enabled and credentials_configured,
        maximum_order_notional_usdt=min(
            settings.futures_testnet_max_order_notional_usdt,
            TESTNET_MAX_ORDER_NOTIONAL_USDT,
        ),
    )


@router.post("/futures/testnet/orders", response_model=TestnetOrderRead)
async def place_futures_testnet_order(
    request: TestnetLimitOrderRequest,
    settings: Settings = Depends(get_settings),
) -> TestnetOrderRead:
    _require_testnet_orders(settings)
    maximum_notional = min(
        settings.futures_testnet_max_order_notional_usdt,
        TESTNET_MAX_ORDER_NOTIONAL_USDT,
    )
    if request.quantity * request.price > maximum_notional:
        raise HTTPException(
            status_code=422,
            detail=f"Testnet limit orders are capped at {maximum_notional} USDT notional.",
        )
    client = _binance_testnet_client(settings)
    try:
        order = await client.place_limit_order(
            symbol=TESTNET_SYMBOL,
            side=request.side,
            quantity=request.quantity,
            price=request.price,
        )
    except ProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return TestnetOrderRead(**order)


@router.post(
    "/futures/testnet/orders/{order_id}/cancel",
    response_model=TestnetOrderRead,
)
async def cancel_futures_testnet_order(
    order_id: int,
    request: TestnetCancelRequest,
    settings: Settings = Depends(get_settings),
) -> TestnetOrderRead:
    _require_testnet_orders(settings)
    client = _binance_testnet_client(settings)
    try:
        order = await client.cancel_order(
            symbol=TESTNET_SYMBOL,
            order_id=order_id,
        )
    except ProviderError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return TestnetOrderRead(**order)


@router.post("/paper/account/reset", response_model=PaperAccountRead)
def reset_paper_account_endpoint(
    request: PaperAccountResetRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> PaperAccountRead:
    reset_paper_account(session, initial_balance=request.initial_balance)
    return _paper_account_read(session, settings=settings)


@router.post("/paper/trades/buy", response_model=PaperTradeActionRead)
def paper_buy(
    request: PaperBuyRequest,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> PaperTradeActionRead:
    _require_spot_market_data(settings)
    venue = _source_venue(settings)
    symbol = settings.market_data_symbol.upper()
    interval = settings.market_data_interval
    try:
        trade = place_paper_buy(
            session,
            venue=venue,
            symbol=symbol,
            interval=interval,
            quote_budget=request.quote_budget,
        )
    except PaperTradingError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return PaperTradeActionRead(
        trade=PaperTradeRead.model_validate(trade),
        account=_paper_account_read(session, settings=settings),
    )


@router.post("/paper/trades/sell", response_model=PaperTradeActionRead)
def paper_sell(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> PaperTradeActionRead:
    _require_spot_market_data(settings)
    venue = _source_venue(settings)
    symbol = settings.market_data_symbol.upper()
    interval = settings.market_data_interval
    try:
        trade = place_paper_sell(
            session,
            venue=venue,
            symbol=symbol,
            interval=interval,
        )
    except PaperTradingError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return PaperTradeActionRead(
        trade=PaperTradeRead.model_validate(trade),
        account=_paper_account_read(session, settings=settings),
    )


@router.get("/signals/latest", response_model=ResearchSignalRead)
def latest_research_signal(
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ResearchSignalRead:
    symbol = settings.market_data_symbol.upper()
    interval = settings.market_data_interval
    venue = _source_venue(settings)
    try:
        return record_latest_signal(
            session,
            venue=venue,
            symbol=symbol,
            interval=interval,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/signals/history", response_model=list[ResearchSignalRead])
def research_signal_history(
    limit: int = Query(default=50, ge=1, le=500),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[ResearchSignalRead]:
    statement = (
        select(ResearchSignal)
        .where(
            ResearchSignal.venue == _source_venue(settings),
            ResearchSignal.symbol == settings.market_data_symbol.upper(),
            ResearchSignal.interval == settings.market_data_interval,
        )
        .order_by(ResearchSignal.generated_at.desc())
        .limit(limit)
    )
    return [
        ResearchSignalRead.model_validate(signal)
        for signal in session.scalars(statement).all()
    ]


@router.get("/signals/backtest", response_model=BacktestRead)
def research_signal_backtest(
    interval: str | None = Query(default=None, min_length=2, max_length=4),
    limit: int = Query(default=720, ge=61, le=5000),
    initial_balance: float = Query(default=10_000, gt=0, le=1_000_000_000),
    fee_bps: float = Query(default=10, ge=0, le=100),
    slippage_bps: float = Query(default=5, ge=0, le=100),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> BacktestRead:
    research_interval = interval or settings.market_data_interval
    if research_interval not in SUPPORTED_INTERVALS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported candle interval: {research_interval}",
        )
    statement = (
        select(Candle)
        .where(
            Candle.venue == _source_venue(settings),
            Candle.symbol == settings.market_data_symbol.upper(),
            Candle.interval == research_interval,
            Candle.is_closed.is_(True),
        )
        .order_by(Candle.open_time.desc())
        .limit(limit)
    )
    candles = list(reversed(session.scalars(statement).all()))
    closed_candles = latest_contiguous_candles(candles)
    excluded_candles = len(candles) - len(closed_candles)
    try:
        result = run_backtest(
            closed_candles,
            research_interval,
            initial_balance=initial_balance,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return _backtest_read(
        result,
        settings=settings,
        interval=research_interval,
        excluded_candles=excluded_candles,
    )


def _backtest_read(
    result: BacktestResult,
    *,
    settings: Settings,
    interval: str,
    excluded_candles: int,
) -> BacktestRead:
    win_rate_pct = (
        result.winning_trades / result.completed_trades * 100
        if result.completed_trades
        else 0.0
    )
    return BacktestRead(
        venue=_source_venue(settings),
        symbol=settings.market_data_symbol.upper(),
        interval=interval,
        rule_version=RULE_VERSION,
        candle_count=result.candle_count,
        evaluation_candle_count=result.evaluation_candle_count,
        warmup_candle_count=result.warmup_candle_count,
        excluded_candles=excluded_candles,
        evaluated_signals=result.evaluated_signals,
        start_time=result.start_time,
        end_time=result.end_time,
        initial_balance=result.initial_balance,
        final_balance=result.final_balance,
        total_return_pct=result.total_return_pct,
        buy_and_hold_return_pct=result.buy_and_hold_return_pct,
        max_drawdown_pct=result.max_drawdown_pct,
        completed_trades=result.completed_trades,
        winning_trades=result.winning_trades,
        win_rate_pct=win_rate_pct,
        fees_paid=result.fees_paid,
        slippage_paid=result.slippage_paid,
        fee_bps=result.fee_bps,
        slippage_bps=result.slippage_bps,
        execution_assumption=(
            "Signals are evaluated after each closed candle; entries/exits use the next "
            "candle open. Open positions are liquidated at the final close. Spot long-only."
        ),
    )


@router.get("/signals/holdout", response_model=ChronologicalHoldoutRead)
def research_signal_holdout(
    interval: str | None = Query(default=None, min_length=2, max_length=4),
    limit: int = Query(default=720, ge=204, le=5000),
    initial_balance: float = Query(default=10_000, gt=0, le=1_000_000_000),
    fee_bps: float = Query(default=10, ge=0, le=100),
    slippage_bps: float = Query(default=5, ge=0, le=100),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ChronologicalHoldoutRead:
    research_interval = interval or settings.market_data_interval
    if research_interval not in SUPPORTED_INTERVALS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported candle interval: {research_interval}",
        )
    statement = (
        select(Candle)
        .where(
            Candle.venue == _source_venue(settings),
            Candle.symbol == settings.market_data_symbol.upper(),
            Candle.interval == research_interval,
            Candle.is_closed.is_(True),
        )
        .order_by(Candle.open_time.desc())
        .limit(limit)
    )
    candles = list(reversed(session.scalars(statement).all()))
    contiguous = latest_contiguous_candles(candles)
    excluded_candles = len(candles) - len(contiguous)
    try:
        result = run_chronological_holdout(
            contiguous,
            research_interval,
            initial_balance=initial_balance,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return ChronologicalHoldoutRead(
        venue=_source_venue(settings),
        symbol=settings.market_data_symbol.upper(),
        interval=research_interval,
        rule_version=RULE_VERSION,
        split_percent=result.split_percent,
        total_candles=len(contiguous),
        excluded_candles=excluded_candles,
        development=_backtest_read(
            result.development,
            settings=settings,
            interval=research_interval,
            excluded_candles=0,
        ),
        holdout=_backtest_read(
            result.holdout,
            settings=settings,
            interval=research_interval,
            excluded_candles=0,
        ),
        disclaimer=(
            "Chronological holdout for a fixed, untuned rule. One short sample is not "
            "robust out-of-sample validation and does not establish a trading edge."
        ),
    )


@router.get("/signals/rolling-evaluation", response_model=RollingEvaluationRead)
def research_signal_rolling_evaluation(
    interval: str | None = Query(default=None, min_length=2, max_length=4),
    limit: int = Query(default=720, ge=243, le=5000),
    window_count: int = Query(default=5, ge=3, le=10),
    initial_balance: float = Query(default=10_000, gt=0, le=1_000_000_000),
    fee_bps: float = Query(default=10, ge=0, le=100),
    slippage_bps: float = Query(default=5, ge=0, le=100),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> RollingEvaluationRead:
    research_interval = interval or settings.market_data_interval
    if research_interval not in SUPPORTED_INTERVALS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported candle interval: {research_interval}",
        )
    statement = (
        select(Candle)
        .where(
            Candle.venue == _source_venue(settings),
            Candle.symbol == settings.market_data_symbol.upper(),
            Candle.interval == research_interval,
            Candle.is_closed.is_(True),
        )
        .order_by(Candle.open_time.desc())
        .limit(limit)
    )
    candles = list(reversed(session.scalars(statement).all()))
    contiguous = latest_contiguous_candles(candles)
    excluded_candles = len(candles) - len(contiguous)
    try:
        result = run_rolling_evaluation(
            contiguous,
            research_interval,
            initial_balance=initial_balance,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
            window_count=window_count,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return RollingEvaluationRead(
        venue=_source_venue(settings),
        symbol=settings.market_data_symbol.upper(),
        interval=research_interval,
        rule_version=RULE_VERSION,
        total_candles=len(contiguous),
        excluded_candles=excluded_candles,
        window_count=result.window_count,
        mean_return_pct=result.mean_return_pct,
        median_return_pct=result.median_return_pct,
        mean_buy_and_hold_return_pct=result.mean_buy_and_hold_return_pct,
        positive_windows=result.positive_windows,
        windows=[
            _backtest_read(
                window,
                settings=settings,
                interval=research_interval,
                excluded_candles=0,
            )
            for window in result.windows
        ],
        disclaimer=(
            "Repeated chronological windows for a fixed, untuned rule. Window returns are "
            "separate simulations and are not compounded. This small historical sample is "
            "not proof of future profitability."
        ),
    )


@router.post("/market/ingest", response_model=IngestRead)
async def ingest_latest_candles(
    limit: int = Query(default=500, ge=1, le=1000),
    interval: str | None = Query(default=None, min_length=2, max_length=4),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> IngestRead:
    ingest_interval = interval or settings.market_data_interval
    if ingest_interval not in SUPPORTED_INTERVALS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported candle interval: {ingest_interval}",
        )
    if settings.market_data_provider == "kraken_spot" and limit > 720:
        raise HTTPException(
            status_code=422,
            detail="Kraken OHLC ingestion is limited to 720 candles per request.",
        )
    if settings.market_data_provider == "disabled":
        raise HTTPException(status_code=503, detail="No market-data provider is configured.")
    if settings.market_data_provider == "kraken_spot":
        if not settings.market_data_research_only:
            raise HTTPException(
                status_code=403,
                detail=(
                    "Kraken ingestion requires a research-only scope or "
                    "confirmed commercial rights."
                ),
            )
    elif not settings.market_data_license_confirmed:
        raise HTTPException(
            status_code=403,
            detail=(
                "Market-data ingestion is disabled. Confirm that the provider terms authorize "
                "the intended use before enabling the license setting."
            ),
        )

    if settings.market_data_provider == "kraken_spot":
        client = KrakenSpotClient(
            base_url=settings.market_data_base_url,
            timeout_seconds=settings.market_data_timeout_seconds,
            dns_fallback_enabled=settings.market_data_doh_fallback_enabled,
            doh_resolver_url=settings.market_data_doh_resolver_url,
        )
    else:
        client = BinanceSpotClient(
            settings.market_data_base_url,
            timeout_seconds=settings.market_data_timeout_seconds,
        )
    try:
        candles, inserted, updated = await collect_latest_candles(
            session,
            client,
            settings.model_copy(update={"market_data_interval": ingest_interval}),
            limit,
        )
    except ProviderError as error:
        collector_state.failed(error)
        raise HTTPException(status_code=502, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    try:
        record_latest_signal(
            session,
            venue=_source_venue(settings),
            symbol=settings.market_data_symbol.upper(),
            interval=ingest_interval,
        )
    except ValueError as error:
        logger.warning("Signal evaluation skipped after candle ingestion: %s", error)
    collector_state.succeeded()
    latest_open_time = candles[-1].open_time if candles else None
    return IngestRead(
        symbol=settings.market_data_symbol.upper(),
        interval=ingest_interval,
        received=len(candles),
        inserted=inserted,
        updated=updated,
        latest_open_time=latest_open_time,
        message="Candles ingested from the configured provider.",
    )
