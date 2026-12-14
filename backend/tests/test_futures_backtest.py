from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from backend.app.market_data.binance import CandlePayload, FundingRate
from backend.app.signals.futures_backtest import run_futures_walk_forward


def build_market_history(count: int = 26_400) -> tuple[list[CandlePayload], list[FundingRate]]:
    now = datetime.now(UTC)
    start = now - timedelta(minutes=5 * count)
    candles = []
    previous_close = Decimal("50000")
    for index in range(count):
        close = previous_close + Decimal("100")
        candles.append(
            CandlePayload(
                open_time=start + timedelta(minutes=5 * index),
                close_time=start + timedelta(minutes=5 * (index + 1)) - timedelta(milliseconds=1),
                open=previous_close,
                high=close + Decimal("1"),
                low=previous_close - Decimal("1"),
                close=close,
                volume=Decimal("1"),
                quote_volume=Decimal("0"),
                trade_count=1,
                taker_buy_base_volume=Decimal("0"),
                taker_buy_quote_volume=Decimal("0"),
            )
        )
        previous_close = close

    funding_times = []
    cursor = start + timedelta(hours=8)
    while cursor <= candles[-1].close_time:
        funding_times.append(cursor)
        cursor += timedelta(hours=8)
    rates = [
        FundingRate(
            funding_time=funding_time,
            funding_rate=Decimal("0.0001"),
            mark_price=Decimal("50000"),
        )
        for funding_time in sorted(set(funding_times))
    ]
    return candles, rates


def test_futures_walk_forward_includes_costs_and_funding_in_five_chronological_windows():
    candles, funding_rates = build_market_history()

    result = run_futures_walk_forward(
        candles,
        funding_rates,
        symbol="BTCUSDT",
        interval="5m",
    )

    assert result.window_count == 5
    assert result.candle_count == len(candles)
    assert result.total_trades > 0
    assert result.funding_rate_count == len(funding_rates)
    assert result.windows[0].funding_paid > 0
    assert result.windows[0].fees_paid > 0
    assert result.windows[0].slippage_paid > 0
    assert result.positive_windows == 0
    assert result.median_return_pct <= 0


def test_futures_walk_forward_rejects_gaps_and_incomplete_funding_history():
    candles, funding_rates = build_market_history()
    gap_index = 200
    candles[gap_index] = candles[gap_index].model_copy(
        update={
            "open_time": candles[gap_index].open_time + timedelta(minutes=5),
            "close_time": candles[gap_index].close_time + timedelta(minutes=5),
        }
    )
    with pytest.raises(ValueError, match="gaps"):
        run_futures_walk_forward(
            candles,
            funding_rates,
            symbol="BTCUSDT",
        )

    candles, funding_rates = build_market_history()
    with pytest.raises(ValueError, match="Funding history does not cover"):
        run_futures_walk_forward(
            candles,
            funding_rates[-1:],
            symbol="BTCUSDT",
        )


def test_futures_walk_forward_rejects_short_history():
    candles, funding_rates = build_market_history(count=20_000)

    with pytest.raises(ValueError, match="at least 90 days"):
        run_futures_walk_forward(
            candles,
            funding_rates,
            symbol="BTCUSDT",
        )
