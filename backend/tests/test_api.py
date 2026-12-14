from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.api.routes import market_data_status
from backend.app.config import Settings, get_settings
from backend.app.database import Base, get_session
from backend.app.main import app
from backend.app.market_data.binance import (
    BinanceUsdMFuturesClient,
    CandlePayload,
    FundingRate,
)
from backend.app.market_data.binance_testnet import BinanceUsdMFuturesTestnetClient
from backend.app.market_data.collector_state import collector_state
from backend.app.models import Candle, ResearchSignal
from backend.app.signals.futures_backtest import (
    FuturesBacktestWindow,
    FuturesWalkForwardResult,
)
from backend.app.signals.futures_setup import FuturesSetup
from backend.app.signals.futures_sma200 import (
    SMA200EvaluationResult,
    SMA200PeriodResult,
)
from backend.app.signals.ml_evaluation import MLEvaluationResult


@pytest.fixture(autouse=True)
def disable_live_collector(monkeypatch):
    from backend.app import main

    monkeypatch.setattr(
        main,
        "settings",
        Settings(environment="test", market_data_provider="disabled"),
    )


def test_ingestion_is_blocked_without_provider_license():
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="binance_spot",
        market_data_license_confirmed=False,
    )
    try:
        with TestClient(app) as client:
            response = client.post("/api/v1/market/ingest")
        assert response.status_code == 403
        assert "disabled" in response.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()


def test_ingestion_is_unavailable_without_a_provider():
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="disabled",
        market_data_license_confirmed=False,
    )
    try:
        with TestClient(app) as client:
            response = client.post("/api/v1/market/ingest")
        assert response.status_code == 503
        assert "provider" in response.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()


def test_spot_ticker_endpoint_returns_current_exchange_price(monkeypatch):
    async def fake_fetch_ticker(self, symbol):
        assert symbol == "XBTUSD"
        return Decimal("12345.67"), datetime.now(UTC)

    monkeypatch.setattr("backend.app.api.routes.KrakenSpotClient.fetch_ticker", fake_fetch_ticker)
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_research_only=True,
        market_data_symbol="XBTUSD",
    )
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/market/ticker")
        assert response.status_code == 200
        assert response.json()["price"] == "12345.67"
        assert response.json()["price_type"] == "last_trade"
        assert response.json()["venue"] == "kraken_spot"
    finally:
        app.dependency_overrides.clear()


def test_futures_setup_is_gated_and_returns_research_only_result(monkeypatch):
    app.dependency_overrides[get_settings] = lambda: Settings(
        futures_market_data_license_confirmed=False,
    )
    try:
        with TestClient(app) as client:
            gated = client.get("/api/v1/signals/futures/latest")
        assert gated.status_code == 403
        assert "FUTURES_MARKET_DATA_LICENSE_CONFIRMED" in gated.json()["detail"]
    finally:
        app.dependency_overrides.clear()

    async def empty_futures_candles(self, symbol, interval, limit):
        assert (symbol, interval, limit) == ("BTCUSDT", "5m", 100)
        return []

    monkeypatch.setattr(
        BinanceUsdMFuturesClient,
        "fetch_candles",
        empty_futures_candles,
    )
    app.dependency_overrides[get_settings] = lambda: Settings(
        futures_market_data_license_confirmed=True,
    )
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/signals/futures/latest")
        assert response.status_code == 200
        assert response.json()["direction"] == "NO_TRADE"
        assert response.json()["setup_type"] == "NO TRADE"
        assert response.json()["validation_status"] == "disabled"
        assert response.json()["live_orders_enabled"] is False
        assert "No leverage is recommended" in response.json()["leverage_notice"]

        now = datetime.now(UTC)
        monkeypatch.setattr(
            "backend.app.api.routes.evaluate_futures_setup",
            lambda *args, **kwargs: FuturesSetup(
                direction="LONG",
                reason="The experimental rule suggests a long.",
                symbol="BTCUSDT",
                interval="5m",
                rule_version="test-rule",
                candle_time=now,
                generated_at=now,
                valid_until=now + timedelta(minutes=5),
                reference_price=Decimal("50000"),
                atr=Decimal("100"),
                entry_low=Decimal("49900"),
                entry_high=Decimal("50000"),
                target_1=Decimal("50100"),
                target_2=Decimal("50200"),
                target_3=Decimal("50300"),
                stop_loss=Decimal("49800"),
            ),
        )
        with TestClient(app) as client:
            disabled = client.get("/api/v1/signals/futures/latest")
        result = disabled.json()
        assert disabled.status_code == 200
        assert result["direction"] == "NO_TRADE"
        assert result["entry_low"] is None
        assert result["target_1"] is None
        assert result["stop_loss"] is None
        assert "disabled" in result["reason"].lower()
    finally:
        app.dependency_overrides.clear()


def test_futures_backtest_is_gated_and_returns_costed_walk_forward_result(monkeypatch):
    app.dependency_overrides[get_settings] = lambda: Settings(
        futures_market_data_license_confirmed=False,
    )
    try:
        with TestClient(app) as client:
            gated = client.post("/api/v1/signals/futures/backtest")
        assert gated.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_futures_sma200_evaluation_is_gated_and_returns_research_metrics(monkeypatch):
    app.dependency_overrides[get_settings] = lambda: Settings(
        futures_market_data_license_confirmed=False,
    )
    try:
        with TestClient(app) as client:
            gated = client.post("/api/v1/signals/futures/sma200/evaluation")
        assert gated.status_code == 403
    finally:
        app.dependency_overrides.clear()

    now = datetime.now(UTC)
    start = now - timedelta(days=2)
    candle = CandlePayload(
        open_time=start,
        close_time=start + timedelta(days=1) - timedelta(milliseconds=1),
        open=Decimal("50000"),
        high=Decimal("50100"),
        low=Decimal("49900"),
        close=Decimal("50050"),
        volume=Decimal("1"),
        quote_volume=Decimal("0"),
        trade_count=1,
        taker_buy_base_volume=Decimal("0"),
        taker_buy_quote_volume=Decimal("0"),
    )

    async def fake_fetch_historical_candles(self, symbol, interval, limit):
        assert (symbol, interval, limit) == ("BTCUSDT", "1d", 1828)
        return [candle]

    async def fake_fetch_historical_funding_rates(
        self,
        symbol,
        *,
        start_time_ms,
        end_time_ms,
    ):
        assert symbol == "BTCUSDT"
        assert start_time_ms < end_time_ms
        return []

    period = SMA200PeriodResult(
        start_time=start,
        end_time=candle.close_time,
        total_return_pct=1.25,
        buy_and_hold_return_pct=-50.0,
        max_drawdown_pct=18.0,
        position_changes=2,
        exposure_pct=20.0,
        fees_paid=10.0,
        slippage_paid=4.0,
        funding_paid=5.0,
    )
    result = SMA200EvaluationResult(
        candle_count=1828,
        funding_rate_count=5484,
        split_time=start,
        initial_balance=10_000,
        fee_bps_per_side=5,
        slippage_bps_per_side=2,
        development=period,
        holdout=period,
        stressed_holdout=period,
        full_sample=period,
    )

    monkeypatch.setattr(
        BinanceUsdMFuturesClient,
        "fetch_historical_candles",
        fake_fetch_historical_candles,
    )
    monkeypatch.setattr(
        BinanceUsdMFuturesClient,
        "fetch_historical_funding_rates",
        fake_fetch_historical_funding_rates,
    )
    monkeypatch.setattr(
        "backend.app.api.routes.run_daily_sma200_evaluation",
        lambda *args, **kwargs: result,
    )
    app.dependency_overrides[get_settings] = lambda: Settings(
        futures_market_data_license_confirmed=True,
    )
    try:
        with TestClient(app) as client:
            response = client.post("/api/v1/signals/futures/sma200/evaluation")
        assert response.status_code == 200
        payload = response.json()
        assert payload["rule_version"] == "close-above-sma200-daily-v1"
        assert payload["holdout"]["total_return_pct"] == 1.25
        assert payload["stressed_holdout"]["max_drawdown_pct"] == 18.0
        assert payload["validation_status"] == "unvalidated"
        assert "No trade signal" in payload["disclaimer"]
    finally:
        app.dependency_overrides.clear()

    now = datetime.now(UTC)
    start = now - timedelta(days=90)
    candles = [
        CandlePayload(
            open_time=start,
            close_time=start + timedelta(minutes=5) - timedelta(milliseconds=1),
            open=Decimal("50000"),
            high=Decimal("50001"),
            low=Decimal("49999"),
            close=Decimal("50000"),
            volume=Decimal("1"),
            quote_volume=Decimal("0"),
            trade_count=1,
            taker_buy_base_volume=Decimal("0"),
            taker_buy_quote_volume=Decimal("0"),
        )
    ]
    funding_rates = [
        FundingRate(
            funding_time=start + timedelta(hours=8),
            funding_rate=Decimal("0.0001"),
            mark_price=Decimal("50000"),
        ),
    ]

    class FakeFuturesClient:
        async def fetch_historical_candles(self, symbol, interval, limit):
            assert (symbol, interval, limit) == ("BTCUSDT", "5m", 52_560)
            return candles

        async def fetch_historical_funding_rates(
            self,
            symbol,
            *,
            start_time_ms,
            end_time_ms,
        ):
            assert symbol == "BTCUSDT"
            assert start_time_ms < end_time_ms
            return funding_rates

    def fake_walk_forward(*args, **kwargs):
        assert kwargs["window_count"] == 5
        window = FuturesBacktestWindow(
            start_time=start,
            end_time=now,
            evaluation_candles=61,
            completed_trades=2,
            winning_trades=1,
            total_return_pct=-1.0,
            buy_and_hold_return_pct=2.0,
            max_drawdown_pct=1.5,
            fees_paid=10.0,
            slippage_paid=4.0,
            funding_paid=1.0,
            profit_factor=0.8,
        )
        return FuturesWalkForwardResult(
            candle_count=1,
            funding_rate_count=1,
            window_count=5,
            positive_windows=0,
            mean_return_pct=-1.0,
            median_return_pct=-1.0,
            mean_buy_and_hold_return_pct=2.0,
            total_trades=10,
            windows=(window,) * 5,
        )

    monkeypatch.setattr(
        "backend.app.api.routes._binance_futures_client",
        lambda settings: FakeFuturesClient(),
    )
    monkeypatch.setattr(
        "backend.app.api.routes.run_futures_walk_forward",
        fake_walk_forward,
    )
    app.dependency_overrides[get_settings] = lambda: Settings(
        futures_market_data_license_confirmed=True,
    )
    try:
        with TestClient(app) as client:
            response = client.post("/api/v1/signals/futures/backtest")
        assert response.status_code == 200
        assert response.json()["candle_count"] == 1
        assert response.json()["window_count"] == 5
        assert response.json()["fee_bps_per_side"] == 5
        assert response.json()["slippage_bps_per_side"] == 2
        assert response.json()["validation_status"] == "unvalidated"
        assert "historical funding" in response.json()["disclaimer"]
    finally:
        app.dependency_overrides.clear()


def test_ml_training_endpoint_returns_a_chronological_research_evaluation(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    with Session(engine) as session:
        session.add(
            Candle(
                venue="kraken_spot",
                symbol="XBTUSD",
                interval="1m",
                open_time=now - timedelta(minutes=2),
                close_time=now - timedelta(minutes=1),
                open=Decimal("100"),
                high=Decimal("101"),
                low=Decimal("99"),
                close=Decimal("100"),
                volume=Decimal("1"),
                quote_volume=Decimal("0"),
                trade_count=1,
                taker_buy_base_volume=Decimal("0"),
                taker_buy_quote_volume=Decimal("0"),
                is_closed=True,
                source="test",
                ingested_at=now,
            )
        )
        session.commit()

    def fake_evaluation(candles):
        assert len(candles) == 1
        return MLEvaluationResult(
            model_version="test-model",
            candle_count=1,
            feature_sample_count=1,
            training_sample_count=1,
            holdout_sample_count=1,
            training_start_time=now - timedelta(minutes=2),
            training_end_time=now - timedelta(minutes=1),
            holdout_start_time=now,
            holdout_end_time=now,
            holdout_accuracy_pct=50,
            majority_baseline_accuracy_pct=50,
            balanced_accuracy_pct=None,
            up_predictions=1,
            down_predictions=0,
        )

    def override_session():
        with Session(engine) as session:
            yield session

    monkeypatch.setattr(
        "backend.app.api.routes.evaluate_next_candle_direction",
        fake_evaluation,
    )
    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_symbol="XBTUSD",
        market_data_interval="1m",
    )
    try:
        with TestClient(app) as client:
            response = client.post("/api/v1/signals/ml/train?interval=1m&limit=240")
        assert response.status_code == 200
        assert response.json()["training_sample_count"] == 1
        assert response.json()["holdout_accuracy_pct"] == 50
        assert response.json()["validation_status"] == "unvalidated"
        assert "no model is saved" in response.json()["disclaimer"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_paper_risk_scenario_returns_input_driven_calculation():
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/paper/risk-scenario",
            json={
                "account_equity": "10000",
                "risk_percent": "1",
                "direction": "LONG",
                "entry_price": "100",
                "stop_loss": "95",
                "leverage": "10",
            },
        )

    assert response.status_code == 200
    assert response.json()["quantity"] == "20"
    assert response.json()["initial_margin"] == "200"
    assert response.json()["live_orders_enabled"] is False
    assert "not a liquidation price" in response.json()["disclaimer"]


def test_testnet_orders_are_disabled_by_default_and_do_not_expose_credentials():
    app.dependency_overrides[get_settings] = lambda: Settings(
        futures_testnet_trading_enabled=False,
        binance_futures_testnet_api_key=SecretStr("test-key"),
        binance_futures_testnet_api_secret=SecretStr("test-secret"),
    )
    try:
        with TestClient(app) as client:
            status = client.get("/api/v1/futures/testnet/status")
            order = client.post(
                "/api/v1/futures/testnet/orders",
                json={
                    "side": "BUY",
                    "quantity": "0.001",
                    "price": "50000",
                    "confirmation": "PLACE_TESTNET_ORDER",
                },
            )
        assert status.status_code == 200
        assert status.json()["can_submit_orders"] is False
        assert "test-key" not in status.text
        assert "test-secret" not in status.text
        assert order.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_testnet_order_requires_gate_and_confirmation_and_never_enables_live_orders(monkeypatch):
    async def fake_place_order(self, *, symbol, side, quantity, price):
        assert symbol == "BTCUSDT"
        assert (side, quantity, price) == (
            "BUY",
            Decimal("0.001"),
            Decimal("50000"),
        )
        return {
            "order_id": 123,
            "client_order_id": "test-client-order",
            "symbol": symbol,
            "side": side,
            "status": "NEW",
            "order_type": "LIMIT",
            "quantity": str(quantity),
            "price": str(price),
        }

    async def fake_cancel_order(self, *, symbol, order_id):
        assert (symbol, order_id) == ("BTCUSDT", 123)
        return {
            "order_id": order_id,
            "client_order_id": "test-client-order",
            "symbol": symbol,
            "side": "BUY",
            "status": "CANCELED",
            "order_type": "LIMIT",
            "quantity": "0.001",
            "price": "50000",
        }

    monkeypatch.setattr(
        BinanceUsdMFuturesTestnetClient,
        "place_limit_order",
        fake_place_order,
    )
    monkeypatch.setattr(
        BinanceUsdMFuturesTestnetClient,
        "cancel_order",
        fake_cancel_order,
    )
    app.dependency_overrides[get_settings] = lambda: Settings(
        futures_testnet_trading_enabled=True,
        binance_futures_testnet_api_key=SecretStr("test-key"),
        binance_futures_testnet_api_secret=SecretStr("test-secret"),
    )
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/futures/testnet/orders",
                json={
                    "side": "BUY",
                    "quantity": "0.001",
                    "price": "50000",
                    "confirmation": "PLACE_TESTNET_ORDER",
                },
            )
            bad_confirmation = client.post(
                "/api/v1/futures/testnet/orders",
                json={
                    "side": "BUY",
                    "quantity": "0.001",
                    "price": "50000",
                    "confirmation": "PLACE_LIVE_ORDER",
                },
            )
            too_large = client.post(
                "/api/v1/futures/testnet/orders",
                json={
                    "side": "BUY",
                    "quantity": "0.01",
                    "price": "50000",
                    "confirmation": "PLACE_TESTNET_ORDER",
                },
            )
            cancelled = client.post(
                "/api/v1/futures/testnet/orders/123/cancel",
                json={"confirmation": "CANCEL_TESTNET_ORDER"},
            )
        assert response.status_code == 200
        assert response.json()["order_id"] == 123
        assert response.json()["live_orders_enabled"] is False
        assert bad_confirmation.status_code == 422
        assert too_large.status_code == 422
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "CANCELED"
    finally:
        app.dependency_overrides.clear()


def test_ingestion_can_fetch_a_historical_interval(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    payload = CandlePayload(
        open_time=now - timedelta(days=1),
        close_time=now,
        open=Decimal("100"),
        high=Decimal("100"),
        low=Decimal("100"),
        close=Decimal("100"),
        volume=Decimal("1"),
        quote_volume=Decimal("0"),
        trade_count=1,
        taker_buy_base_volume=Decimal("0"),
        taker_buy_quote_volume=Decimal("0"),
    )
    seen = {}

    async def fake_collect(session, client, settings, limit):
        seen["interval"] = settings.market_data_interval
        seen["limit"] = limit
        return [payload], 1, 0

    monkeypatch.setattr("backend.app.api.routes.collect_latest_candles", fake_collect)
    monkeypatch.setattr(
        "backend.app.api.routes.record_latest_signal",
        lambda *args, **kwargs: None,
    )

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_research_only=True,
        market_data_interval="1m",
    )
    try:
        with TestClient(app) as client:
            response = client.post("/api/v1/market/ingest?interval=1d&limit=720")
            too_many = client.post("/api/v1/market/ingest?interval=1d&limit=721")
        assert response.status_code == 200
        assert response.json()["interval"] == "1d"
        assert response.json()["received"] == 1
        assert seen == {"interval": "1d", "limit": 720}
        assert too_many.status_code == 422
        assert "720" in too_many.json()["detail"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_enabled_market_data_is_unavailable_until_a_poll_succeeds(monkeypatch):
    monkeypatch.setattr(collector_state, "last_success", None)
    monkeypatch.setattr(collector_state, "last_error", None)
    settings = Settings(
        market_data_provider="kraken_spot",
        market_data_research_only=True,
    )

    assert market_data_status(settings).status == "unavailable"

    collector_state.succeeded()

    assert market_data_status(settings).status == "available"


def test_latest_signal_defaults_to_no_trade_without_market_data():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_symbol="XBTUSD",
        market_data_interval="1m",
    )
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/signals/latest")
            history = client.get("/api/v1/signals/history")
        assert response.status_code == 200
        assert response.json()["direction"] == "NO_TRADE"
        assert response.json()["recorded"] is False
        assert history.json() == []
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_signal_is_recorded_once_for_each_closed_candle():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    start = now - timedelta(minutes=61)
    with Session(engine) as session:
        for index in range(60):
            close = Decimal(100 + index)
            opened = start + timedelta(minutes=index)
            session.add(
                Candle(
                    venue="kraken_spot",
                    symbol="XBTUSD",
                    interval="1m",
                    open_time=opened,
                    close_time=opened + timedelta(minutes=1),
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    volume=Decimal("1"),
                    quote_volume=Decimal("0"),
                    trade_count=1,
                    taker_buy_base_volume=Decimal("0"),
                    taker_buy_quote_volume=Decimal("0"),
                    is_closed=True,
                    source="test",
                    ingested_at=opened + timedelta(minutes=1),
                )
            )
        session.commit()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_symbol="XBTUSD",
        market_data_interval="1m",
    )
    try:
        with TestClient(app) as client:
            first = client.get("/api/v1/signals/latest")
            second = client.get("/api/v1/signals/latest")
            history = client.get("/api/v1/signals/history")
        assert first.status_code == 200
        assert first.json()["direction"] == "BUY"
        assert first.json()["validation_status"] == "unvalidated"
        assert first.json()["recorded"] is True
        assert second.json()["candle_time"] == first.json()["candle_time"]
        assert len(history.json()) == 1
        with Session(engine) as session:
            assert len(session.scalars(select(ResearchSignal)).all()) == 1
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_backtest_api_returns_cost_assumptions_and_comparison():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    start = now - timedelta(days=1, minutes=121)
    with Session(engine) as session:
        for index in range(190):
            recent_index = index - 70 if index >= 70 else index
            gap_offset = timedelta(days=1) if index >= 70 else timedelta()
            close = Decimal(100 + recent_index)
            opened = start + gap_offset + timedelta(minutes=index)
            session.add(
                Candle(
                    venue="kraken_spot",
                    symbol="XBTUSD",
                    interval="1m",
                    open_time=opened,
                    close_time=opened + timedelta(minutes=1),
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    volume=Decimal("1"),
                    quote_volume=Decimal("0"),
                    trade_count=1,
                    taker_buy_base_volume=Decimal("0"),
                    taker_buy_quote_volume=Decimal("0"),
                    is_closed=True,
                    source="test",
                    ingested_at=opened + timedelta(minutes=1),
                )
            )
        session.commit()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_symbol="XBTUSD",
        market_data_interval="1m",
    )
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/signals/backtest?limit=190")
        assert response.status_code == 200
        result = response.json()
        assert result["validation_status"] == "unvalidated"
        assert result["completed_trades"] == 1
        assert result["candle_count"] == 120
        assert result["excluded_candles"] == 70
        assert result["fee_bps"] == 10
        assert result["slippage_bps"] == 5
        assert "next candle open" in result["execution_assumption"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_chronological_holdout_api_returns_separate_segments():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    start = now - timedelta(days=241)
    with Session(engine) as session:
        for index in range(240):
            close = Decimal(100 + index)
            opened = start + timedelta(days=index)
            session.add(
                Candle(
                    venue="kraken_spot",
                    symbol="XBTUSD",
                    interval="1d",
                    open_time=opened,
                    close_time=opened + timedelta(days=1),
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    volume=Decimal("1"),
                    quote_volume=Decimal("0"),
                    trade_count=1,
                    taker_buy_base_volume=Decimal("0"),
                    taker_buy_quote_volume=Decimal("0"),
                    is_closed=True,
                    source="test",
                    ingested_at=opened + timedelta(days=1),
                )
            )
        session.commit()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_symbol="XBTUSD",
        market_data_interval="1m",
    )
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/signals/holdout?interval=1d&limit=240")
        assert response.status_code == 200
        result = response.json()
        assert result["validation_status"] == "unvalidated"
        assert result["interval"] == "1d"
        assert result["development"]["interval"] == "1d"
        assert result["holdout"]["interval"] == "1d"
        assert result["split_percent"] == 70
        assert result["total_candles"] == 240
        assert result["development"]["evaluation_candle_count"] == 108
        assert result["holdout"]["evaluation_candle_count"] == 72
        assert result["holdout"]["warmup_candle_count"] == 60
        assert "not robust out-of-sample validation" in result["disclaimer"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_rolling_evaluation_api_returns_chronological_window_metrics():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    start = now - timedelta(days=401)
    with Session(engine) as session:
        for index in range(400):
            close = Decimal(100 + index)
            opened = start + timedelta(days=index)
            session.add(
                Candle(
                    venue="kraken_spot",
                    symbol="XBTUSD",
                    interval="1d",
                    open_time=opened,
                    close_time=opened + timedelta(days=1),
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    volume=Decimal("1"),
                    quote_volume=Decimal("0"),
                    trade_count=1,
                    taker_buy_base_volume=Decimal("0"),
                    taker_buy_quote_volume=Decimal("0"),
                    is_closed=True,
                    source="test",
                    ingested_at=opened + timedelta(days=1),
                )
            )
        session.commit()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_symbol="XBTUSD",
        market_data_interval="1m",
    )
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/signals/rolling-evaluation?interval=1d&limit=400&window_count=5"
            )
        assert response.status_code == 200
        result = response.json()
        assert result["validation_status"] == "unvalidated"
        assert result["interval"] == "1d"
        assert result["total_candles"] == 400
        assert result["window_count"] == 5
        assert len(result["windows"]) == 5
        assert result["windows"][0]["end_time"] <= result["windows"][1]["start_time"]
        assert "not compounded" in result["disclaimer"]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_paper_trading_uses_fresh_market_data_and_simulated_costs():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    close_time = datetime.now(UTC) - timedelta(seconds=5)
    opened = close_time - timedelta(minutes=1)
    with Session(engine) as session:
        candle = Candle(
            venue="kraken_spot",
            symbol="XBTUSD",
            interval="1m",
            open_time=opened,
            close_time=close_time,
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=Decimal("1"),
            quote_volume=Decimal("0"),
            trade_count=1,
            taker_buy_base_volume=Decimal("0"),
            taker_buy_quote_volume=Decimal("0"),
            is_closed=True,
            source="test",
            ingested_at=close_time,
        )
        session.add(candle)
        session.add(
            ResearchSignal(
                venue="kraken_spot",
                symbol="XBTUSD",
                interval="1m",
                candle_time=opened,
                generated_at=close_time,
                direction="BUY",
                reason="Test research signal",
                entry_price=Decimal("100"),
                evidence={},
                rule_version="ema-momentum-v1",
                validation_status="unvalidated",
            )
        )
        session.commit()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_research_only=True,
        market_data_symbol="XBTUSD",
        market_data_interval="1m",
    )
    try:
        with TestClient(app) as client:
            buy = client.post("/api/v1/paper/trades/buy", json={"quote_budget": "1000"})
            assert buy.status_code == 200
            bought = buy.json()
            assert bought["trade"]["side"] == "BUY"
            assert bought["trade"]["signal_direction"] == "BUY"
            assert Decimal(bought["trade"]["fee"]) > 0
            assert Decimal(bought["trade"]["slippage"]) > 0
            assert bought["account"]["live_orders_enabled"] is False
            assert bought["account"]["position"] is not None
            assert Decimal(bought["account"]["cash_balance"]) < Decimal("9000.01")

            with Session(engine) as session:
                stored_candle = session.scalar(select(Candle))
                stored_candle.close = Decimal("110")
                stored_candle.high = Decimal("110")
                session.commit()

            sell = client.post("/api/v1/paper/trades/sell")
            assert sell.status_code == 200
            sold = sell.json()
            assert sold["trade"]["side"] == "SELL"
            assert Decimal(sold["trade"]["realized_pnl"]) > 0
            assert sold["account"]["position"] is None
            assert Decimal(sold["account"]["cash_balance"]) > Decimal("10000")
            assert len(sold["account"]["recent_trades"]) == 2
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_paper_trading_rejects_stale_data_and_reset_requires_confirmation():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    stale_close = datetime.now(UTC) - timedelta(minutes=10)
    stale_open = stale_close - timedelta(minutes=1)
    with Session(engine) as session:
        session.add(
            Candle(
                venue="kraken_spot",
                symbol="XBTUSD",
                interval="1m",
                open_time=stale_open,
                close_time=stale_close,
                open=Decimal("100"),
                high=Decimal("100"),
                low=Decimal("100"),
                close=Decimal("100"),
                volume=Decimal("1"),
                quote_volume=Decimal("0"),
                trade_count=1,
                taker_buy_base_volume=Decimal("0"),
                taker_buy_quote_volume=Decimal("0"),
                is_closed=True,
                source="test",
                ingested_at=stale_close,
            )
        )
        session.commit()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_settings] = lambda: Settings(
        market_data_provider="kraken_spot",
        market_data_research_only=True,
        market_data_symbol="XBTUSD",
        market_data_interval="1m",
    )
    try:
        with TestClient(app) as client:
            stale_buy = client.post(
                "/api/v1/paper/trades/buy",
                json={"quote_budget": "100"},
            )
            bad_reset = client.post(
                "/api/v1/paper/account/reset",
                json={"initial_balance": "5000", "confirmation": "yes"},
            )
            reset = client.post(
                "/api/v1/paper/account/reset",
                json={
                    "initial_balance": "5000",
                    "confirmation": "RESET_PAPER_ACCOUNT",
                },
            )
        assert stale_buy.status_code == 409
        assert "stale" in stale_buy.json()["detail"].lower()
        assert bad_reset.status_code == 422
        assert reset.status_code == 200
        assert Decimal(reset.json()["initial_balance"]) == Decimal("5000.000000000000")
        assert Decimal(reset.json()["cash_balance"]) == Decimal("5000.000000000000")
        assert reset.json()["recent_trades"] == []
        assert reset.json()["live_orders_enabled"] is False
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
