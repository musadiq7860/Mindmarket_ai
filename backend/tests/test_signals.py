from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from backend.app.models import Candle
from backend.app.signals.backtest import (
    run_backtest,
    run_chronological_holdout,
    run_rolling_evaluation,
)
from backend.app.signals.engine import evaluate_signal


def candle_at(
    index: int,
    close: Decimal,
    *,
    start: datetime,
    is_closed: bool = True,
) -> Candle:
    opened = start + timedelta(minutes=index)
    return Candle(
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
        is_closed=is_closed,
        source="test",
        ingested_at=opened + timedelta(minutes=1),
    )


def test_signal_requires_enough_closed_candles():
    now = datetime.now(UTC)
    candles = [
        candle_at(index, Decimal("100"), start=now - timedelta(minutes=100))
        for index in range(10)
    ]

    result = evaluate_signal(candles, timedelta(minutes=1), now=now)

    assert result.direction == "NO_TRADE"
    assert result.candle_time is None
    assert result.entry_price is None


def test_signal_rejects_stale_candles():
    now = datetime.now(UTC)
    start = now - timedelta(minutes=120)
    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(60)
    ]

    result = evaluate_signal(candles, timedelta(minutes=1), now=now)

    assert result.direction == "NO_TRADE"
    assert "stale" in result.reason.lower()


def test_signal_returns_explainable_buy_for_aligned_uptrend():
    now = datetime.now(UTC)
    start = now - timedelta(minutes=61)
    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(60)
    ]

    result = evaluate_signal(
        candles,
        timedelta(minutes=1),
        now=now + timedelta(seconds=2),
    )

    assert result.direction == "BUY"
    assert result.entry_price == 159
    assert result.evidence["rule_version"] == "ema-momentum-v1"
    assert result.evidence["momentum_pct"] > 0


def test_signal_returns_no_trade_when_recent_data_has_a_gap():
    now = datetime.now(UTC)
    start = now - timedelta(minutes=61)
    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(60)
    ]
    candles[-1].open_time += timedelta(minutes=2)
    candles[-1].close_time += timedelta(minutes=2)

    result = evaluate_signal(
        candles,
        timedelta(minutes=1),
        now=now + timedelta(seconds=2),
    )

    assert result.direction == "NO_TRADE"
    assert "gap" in result.reason.lower()


def test_backtest_executes_after_signal_and_accounts_for_costs():
    now = datetime.now(UTC)
    start = now - timedelta(minutes=121)
    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(120)
    ]

    result = run_backtest(candles, "1m")

    assert result.candle_count == 120
    assert result.evaluated_signals == 60
    assert result.completed_trades == 1
    assert result.winning_trades == 1
    assert result.fees_paid > 0
    assert result.slippage_paid > 0
    assert result.final_balance > 10_000
    assert result.total_return_pct == pytest.approx((result.final_balance / 10_000 - 1) * 100)


def test_backtest_rejects_insufficient_or_gapped_candles():
    now = datetime.now(UTC)
    start = now - timedelta(minutes=61)
    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(60)
    ]

    with pytest.raises(ValueError, match="at least 61 closed candles"):
        run_backtest(candles, "1m")

    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(61)
    ]
    candles[40].open_time += timedelta(minutes=1)
    candles[40].close_time += timedelta(minutes=1)
    with pytest.raises(ValueError, match="gap"):
        run_backtest(candles, "1m")


def test_chronological_holdout_uses_later_data_without_reusing_earlier_trades():
    now = datetime.now(UTC)
    start = now - timedelta(minutes=301)
    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(300)
    ]

    result = run_chronological_holdout(candles, "1m")

    assert result.split_percent == 70
    assert result.split_index == 210
    assert result.development.evaluation_candle_count == 150
    assert result.holdout.evaluation_candle_count == 90
    assert result.holdout.warmup_candle_count == 60
    assert result.development.end_time <= result.holdout.start_time
    assert result.holdout.evaluated_signals == 90


def test_chronological_holdout_requires_enough_history_in_both_segments():
    now = datetime.now(UTC)
    start = now - timedelta(minutes=121)
    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(120)
    ]

    with pytest.raises(ValueError, match="61 closed candles in both"):
        run_chronological_holdout(candles, "1m")


def test_rolling_evaluation_keeps_test_windows_chronological_and_disjoint():
    now = datetime.now(UTC)
    start = now - timedelta(minutes=501)
    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(500)
    ]

    result = run_rolling_evaluation(candles, "1m", window_count=5)

    assert result.window_count == 5
    assert len(result.windows) == 5
    assert result.positive_windows == 5
    assert result.mean_return_pct == pytest.approx(
        sum(window.total_return_pct for window in result.windows) / 5
    )
    assert all(window.evaluation_candle_count == 88 for window in result.windows)
    assert all(
        previous.end_time <= current.start_time
        for previous, current in zip(result.windows, result.windows[1:], strict=False)
    )


def test_rolling_evaluation_requires_minimum_test_length_per_window():
    now = datetime.now(UTC)
    start = now - timedelta(minutes=364)
    candles = [
        candle_at(index, Decimal(100 + index), start=start)
        for index in range(364)
    ]

    with pytest.raises(ValueError, match="at least 365 closed candles"):
        run_rolling_evaluation(candles, "1m", window_count=5)
