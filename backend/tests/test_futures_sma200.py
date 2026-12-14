from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from backend.app.market_data.binance import CandlePayload, FundingRate
from backend.app.signals.futures_sma200 import run_daily_sma200_evaluation


def build_market_history(
    count: int = 1_825,
) -> tuple[list[CandlePayload], list[FundingRate]]:
    now = datetime.now(UTC)
    start = (now - timedelta(days=count + 2)).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
    candles = []
    previous_close = Decimal("50000")
    for index in range(count):
        close = previous_close + Decimal("10")
        candle_open_time = start + timedelta(days=index)
        candles.append(
            CandlePayload(
                open_time=candle_open_time,
                close_time=candle_open_time + timedelta(days=1) - timedelta(milliseconds=1),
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

    funding_rates = []
    funding_time = start + timedelta(hours=8)
    while funding_time <= candles[-1].close_time:
        funding_rates.append(
            FundingRate(
                funding_time=funding_time,
                funding_rate=Decimal("0.00001"),
                mark_price=None,
            )
        )
        funding_time += timedelta(hours=8)
    return candles, funding_rates


def test_daily_sma200_evaluation_uses_costs_funding_and_chronological_holdout():
    candles, funding_rates = build_market_history()

    result = run_daily_sma200_evaluation(candles, funding_rates)

    assert result.candle_count == len(candles)
    assert result.funding_rate_count == len(funding_rates)
    assert result.split_time == candles[int(len(candles) * 0.8)].open_time
    assert result.holdout.position_changes == 1
    assert result.holdout.exposure_pct == 100
    assert result.holdout.fees_paid > 0
    assert result.holdout.slippage_paid > 0
    assert result.holdout.funding_paid > 0
    assert result.stressed_holdout.total_return_pct < result.holdout.total_return_pct


def test_daily_sma200_rejects_gapped_history_and_incomplete_funding():
    candles, funding_rates = build_market_history()
    gap_index = 500
    candles[gap_index] = candles[gap_index].model_copy(
        update={
            "open_time": candles[gap_index].open_time + timedelta(days=1),
            "close_time": candles[gap_index].close_time + timedelta(days=1),
        }
    )

    with pytest.raises(ValueError, match="gaps"):
        run_daily_sma200_evaluation(candles, funding_rates)

    candles, funding_rates = build_market_history()
    with pytest.raises(ValueError, match="Funding history"):
        run_daily_sma200_evaluation(candles, funding_rates[-1:])


def test_daily_sma200_requires_a_full_year_holdout():
    candles, funding_rates = build_market_history(count=1_824)

    with pytest.raises(ValueError, match="1825 closed candles"):
        run_daily_sma200_evaluation(candles, funding_rates)
