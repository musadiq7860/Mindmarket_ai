import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.config import Settings
from backend.app.database import Base
from backend.app.market_data.binance import CandlePayload
from backend.app.market_data.collector import collect_latest_candles
from backend.app.market_data.kraken import KRAKEN_INTERVAL_MINUTES
from backend.app.market_data.service import count_missing_intervals, store_candles
from backend.app.models import Candle
from backend.app.schemas import CandleRead


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as database_session:
        yield database_session
    engine.dispose()


def valid_payload(**overrides) -> CandlePayload:
    now = datetime.now(UTC)
    values = {
        "open_time": now - timedelta(minutes=1),
        "close_time": now - timedelta(seconds=1),
        "open": Decimal("100"),
        "high": Decimal("105"),
        "low": Decimal("95"),
        "close": Decimal("102"),
        "volume": Decimal("2.5"),
        "quote_volume": Decimal("250"),
        "trade_count": 8,
        "taker_buy_base_volume": Decimal("1.2"),
        "taker_buy_quote_volume": Decimal("120"),
    }
    return CandlePayload(**(values | overrides))


def test_rejects_invalid_ohlc_and_negative_volume():
    with pytest.raises(ValueError, match="high"):
        valid_payload(high=Decimal("101"))

    with pytest.raises(ValueError, match="nonnegative"):
        valid_payload(volume=Decimal("-1"))

    with pytest.raises(ValueError, match="finite"):
        valid_payload(close=Decimal("NaN"))


def test_ingestion_is_idempotent_and_updates_open_candles(session):
    payload = valid_payload(close_time=datetime.now(UTC) + timedelta(minutes=1))
    inserted, updated = store_candles(
        session,
        symbol="BTCUSDT",
        interval="1m",
        candles=[payload],
    )
    assert (inserted, updated) == (1, 0)

    corrected = payload.model_copy(update={"close": Decimal("103")})
    inserted, updated = store_candles(
        session,
        symbol="BTCUSDT",
        interval="1m",
        candles=[corrected],
    )

    stored = session.scalar(select(Candle))
    assert (inserted, updated) == (0, 1)
    assert stored is not None
    assert stored.close == Decimal("103")
    assert CandleRead.model_validate(stored).open_time.tzinfo is not None
    assert len(session.scalars(select(Candle)).all()) == 1


def test_missing_interval_count_only_covers_gaps_between_observations():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    observed_times = [
        start,
        start + timedelta(minutes=1),
        start + timedelta(minutes=3),
    ]

    assert count_missing_intervals(observed_times, timedelta(minutes=1)) == 1
    assert count_missing_intervals(observed_times[:2], timedelta(minutes=1)) == 0


def test_collector_persists_provider_candles(session):
    class FixtureProvider:
        async def fetch_candles(self, symbol, interval, limit):
            assert (symbol, interval, limit) == ("BTCUSDT", "1m", 2)
            return [valid_payload()]

    settings = Settings(market_data_symbol="BTCUSDT", market_data_interval="1m")
    candles, inserted, updated = asyncio.run(
        collect_latest_candles(session, FixtureProvider(), settings, limit=2)
    )

    assert len(candles) == 1
    assert (inserted, updated) == (1, 0)


def test_kraken_intervals_are_keyless_spot_intervals():
    assert KRAKEN_INTERVAL_MINUTES["1m"] == 1
    assert KRAKEN_INTERVAL_MINUTES["1d"] == 1440


def test_duplicate_payload_times_update_one_row(session):
    payload = valid_payload()
    inserted, updated = store_candles(
        session,
        symbol="BTCUSDT",
        interval="1m",
        candles=[payload, payload],
    )

    assert (inserted, updated) == (1, 1)
    assert len(session.scalars(select(Candle)).all()) == 1
