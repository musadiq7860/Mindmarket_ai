from datetime import UTC, datetime, timedelta
from decimal import Decimal

from backend.app.market_data.binance import CandlePayload
from backend.app.signals.futures_setup import evaluate_futures_setup


def build_candles(*, trend: Decimal, count: int = 70) -> tuple[list[CandlePayload], datetime]:
    now = datetime.now(UTC)
    start = now - timedelta(minutes=5 * count)
    candles = []
    previous_close = Decimal("50000")
    for index in range(count):
        close = previous_close + trend
        open_price = close - Decimal("0.1")
        candles.append(
            CandlePayload(
                open_time=start + timedelta(minutes=5 * index),
                close_time=start + timedelta(minutes=5 * (index + 1)) - timedelta(milliseconds=1),
                open=open_price,
                high=close + Decimal("1"),
                low=open_price - Decimal("1"),
                close=close,
                volume=Decimal("1"),
                quote_volume=Decimal("0"),
                trade_count=1,
                taker_buy_base_volume=Decimal("0"),
                taker_buy_quote_volume=Decimal("0"),
            )
        )
        previous_close = close
    return candles, candles[-1].close_time + timedelta(seconds=1)


def test_futures_setup_creates_long_levels_and_expiry_from_closed_candles():
    candles, now = build_candles(trend=Decimal("20"))

    setup = evaluate_futures_setup(candles, symbol="BTCUSDT", now=now)

    assert setup.direction == "LONG"
    assert setup.entry_low is not None
    assert setup.entry_high == setup.reference_price
    assert setup.stop_loss is not None and setup.stop_loss < setup.entry_low
    assert setup.target_1 is not None and setup.target_1 > setup.entry_high
    assert setup.target_2 is not None and setup.target_2 > setup.target_1
    assert setup.target_3 is not None and setup.target_3 > setup.target_2
    assert setup.valid_until == candles[-1].close_time + timedelta(minutes=5)


def test_futures_setup_supports_short_levels_and_returns_no_trade_for_stale_data():
    candles, now = build_candles(trend=Decimal("-20"))
    setup = evaluate_futures_setup(candles, symbol="BTCUSDT", now=now)
    stale = evaluate_futures_setup(
        candles,
        symbol="BTCUSDT",
        now=candles[-1].close_time + timedelta(minutes=20),
    )

    assert setup.direction == "SHORT"
    assert setup.entry_low == setup.reference_price
    assert setup.stop_loss is not None and setup.stop_loss > setup.entry_high
    assert setup.target_1 is not None and setup.target_1 < setup.entry_low
    assert setup.target_3 is not None and setup.target_3 < setup.target_2
    assert stale.direction == "NO_TRADE"
    assert stale.entry_low is None


def test_futures_setup_does_not_make_levels_when_history_is_insufficient():
    candles, now = build_candles(trend=Decimal("20"), count=30)

    setup = evaluate_futures_setup(candles, symbol="BTCUSDT", now=now)

    assert setup.direction == "NO_TRADE"
    assert setup.entry_low is None
    assert "at least" in setup.reason


def test_futures_setup_returns_no_trade_when_recent_candles_have_a_gap():
    candles, now = build_candles(trend=Decimal("20"))
    shifted = [
        candle.model_copy(
            update={
                "open_time": candle.open_time + timedelta(minutes=10),
                "close_time": candle.close_time + timedelta(minutes=10),
            }
        )
        for candle in candles[30:]
    ]
    gapped = candles[:30] + shifted

    setup = evaluate_futures_setup(
        gapped,
        symbol="BTCUSDT",
        now=now + timedelta(minutes=10),
    )

    assert setup.direction == "NO_TRADE"
    assert "gap" in setup.reason
    assert setup.entry_low is None


def test_futures_setup_returns_no_trade_after_setup_expiry():
    candles, _ = build_candles(trend=Decimal("20"))
    now = candles[-1].close_time + timedelta(minutes=5, seconds=1)

    setup = evaluate_futures_setup(candles, symbol="BTCUSDT", now=now)

    assert setup.direction == "NO_TRADE"
    assert "expired" in setup.reason
    assert setup.entry_low is None
