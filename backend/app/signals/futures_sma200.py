from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from backend.app.market_data.binance import CandlePayload, FundingRate
from backend.app.market_data.service import interval_duration

SMA200_RULE_VERSION = "close-above-sma200-daily-v1"
SMA_PERIOD = 200
MINIMUM_DAILY_CANDLES = 1825
HOLDOUT_FRACTION = 0.2
DEFAULT_INITIAL_BALANCE = 10_000.0
DEFAULT_FEE_BPS = 5.0
DEFAULT_SLIPPAGE_BPS = 2.0
STRESS_FEE_BPS = 10.0
STRESS_SLIPPAGE_BPS = 5.0


@dataclass(frozen=True)
class SMA200PeriodResult:
    start_time: datetime
    end_time: datetime
    total_return_pct: float
    buy_and_hold_return_pct: float
    max_drawdown_pct: float
    position_changes: int
    exposure_pct: float
    fees_paid: float
    slippage_paid: float
    funding_paid: float


@dataclass(frozen=True)
class SMA200EvaluationResult:
    candle_count: int
    funding_rate_count: int
    split_time: datetime
    initial_balance: float
    fee_bps_per_side: float
    slippage_bps_per_side: float
    development: SMA200PeriodResult
    holdout: SMA200PeriodResult
    stressed_holdout: SMA200PeriodResult
    full_sample: SMA200PeriodResult


def run_daily_sma200_evaluation(
    candles: list[CandlePayload],
    funding_rates: list[FundingRate],
    *,
    initial_balance: float = DEFAULT_INITIAL_BALANCE,
    fee_bps: float = DEFAULT_FEE_BPS,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    now: datetime | None = None,
) -> SMA200EvaluationResult:
    if initial_balance <= 0:
        raise ValueError("Initial balance must be greater than zero.")
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("Fee and slippage assumptions cannot be negative.")

    current_time = _as_utc(now or datetime.now(UTC))
    closed = sorted(
        (candle for candle in candles if _as_utc(candle.close_time) <= current_time),
        key=lambda candle: _as_utc(candle.open_time),
    )
    if len(closed) < MINIMUM_DAILY_CANDLES:
        raise ValueError(
            "Daily SMA200 evaluation needs at least "
            f"{MINIMUM_DAILY_CANDLES} closed candles for its one-year holdout."
        )

    _require_contiguous_daily_candles(closed)
    if any(candle.open <= 0 or candle.close <= 0 for candle in closed):
        raise ValueError("Daily SMA200 evaluation requires positive prices.")

    rates = sorted(funding_rates, key=lambda rate: _as_utc(rate.funding_time))
    _require_funding_coverage(closed, rates)

    split_index = int(len(closed) * (1 - HOLDOUT_FRACTION))
    if split_index <= SMA_PERIOD or len(closed) - split_index < 365:
        raise ValueError("Daily SMA200 evaluation needs at least 365 holdout candles.")

    positions = _long_positions(closed)
    development = _simulate_period(
        closed,
        rates,
        positions,
        start_index=SMA_PERIOD,
        end_index=split_index,
        initial_balance=initial_balance,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
    )
    holdout = _simulate_period(
        closed,
        rates,
        positions,
        start_index=split_index,
        end_index=len(closed),
        initial_balance=initial_balance,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
    )
    stressed_holdout = _simulate_period(
        closed,
        rates,
        positions,
        start_index=split_index,
        end_index=len(closed),
        initial_balance=initial_balance,
        fee_bps=STRESS_FEE_BPS,
        slippage_bps=STRESS_SLIPPAGE_BPS,
    )
    full_sample = _simulate_period(
        closed,
        rates,
        positions,
        start_index=SMA_PERIOD,
        end_index=len(closed),
        initial_balance=initial_balance,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
    )
    return SMA200EvaluationResult(
        candle_count=len(closed),
        funding_rate_count=len(rates),
        split_time=_as_utc(closed[split_index].open_time),
        initial_balance=initial_balance,
        fee_bps_per_side=fee_bps,
        slippage_bps_per_side=slippage_bps,
        development=development,
        holdout=holdout,
        stressed_holdout=stressed_holdout,
        full_sample=full_sample,
    )


def _long_positions(candles: list[CandlePayload]) -> list[int]:
    closes = [float(candle.close) for candle in candles]
    positions = [0] * len(candles)
    rolling_sum = sum(closes[:SMA_PERIOD])
    for index in range(SMA_PERIOD - 1, len(candles)):
        if index >= SMA_PERIOD:
            rolling_sum += closes[index] - closes[index - SMA_PERIOD]
        moving_average = rolling_sum / SMA_PERIOD
        positions[index] = int(closes[index] > moving_average)
    return positions


def _simulate_period(
    candles: list[CandlePayload],
    funding_rates: list[FundingRate],
    positions: list[int],
    *,
    start_index: int,
    end_index: int,
    initial_balance: float,
    fee_bps: float,
    slippage_bps: float,
    include_benchmark: bool = True,
) -> SMA200PeriodResult:
    fee_rate = fee_bps / 10_000
    slippage_rate = slippage_bps / 10_000
    cash = initial_balance
    quantity = 0.0
    fees_paid = 0.0
    slippage_paid = 0.0
    funding_paid = 0.0
    position_changes = 0
    exposed_candles = 0
    peak_equity = initial_balance
    max_drawdown = 0.0
    candle_open_times = [_as_utc(candle.open_time) for candle in candles]
    funding_times = [_as_utc(rate.funding_time) for rate in funding_rates]
    funding_index = bisect_right(funding_times, candle_open_times[start_index])

    for index in range(start_index, end_index):
        candle = candles[index]
        candle_open = float(candle.open)
        while (
            funding_index < len(funding_rates)
            and funding_times[funding_index] <= candle_open_times[index]
        ):
            rate = funding_rates[funding_index]
            funding_price = _funding_mark_price(
                rate,
                candle_open_times=candle_open_times,
                candle_opens=candles,
            )
            funding_cost = (
                quantity
                * funding_price
                * float(rate.funding_rate)
            )
            cash -= funding_cost
            funding_paid += funding_cost
            funding_index += 1

        target_position = positions[index - 1]
        current_position = int(quantity > 0)
        if target_position != current_position:
            equity_at_open = cash + quantity * candle_open
            new_quantity = max(equity_at_open, 0) * target_position / candle_open
            quantity_change = new_quantity - quantity
            if quantity_change:
                execution_price = candle_open * (
                    1 + (1 if quantity_change > 0 else -1) * slippage_rate
                )
                transaction_fee = abs(quantity_change * execution_price) * fee_rate
                cash -= quantity_change * execution_price + transaction_fee
                fees_paid += transaction_fee
                slippage_paid += abs(quantity_change) * abs(execution_price - candle_open)
                quantity = new_quantity
                position_changes += 1

        if quantity > 0:
            exposed_candles += 1
        equity_at_close = cash + quantity * float(candle.close)
        peak_equity = max(peak_equity, equity_at_close)
        if peak_equity > 0:
            max_drawdown = max(
                max_drawdown,
                (peak_equity - equity_at_close) / peak_equity,
            )
        if equity_at_close <= 0:
            cash = 0.0
            quantity = 0.0
            max_drawdown = 1.0
            break

    final_candle = candles[end_index - 1]
    while (
        funding_index < len(funding_rates)
        and funding_times[funding_index] <= _as_utc(final_candle.close_time)
    ):
        rate = funding_rates[funding_index]
        funding_price = _funding_mark_price(
            rate,
            candle_open_times=candle_open_times,
            candle_opens=candles,
        )
        funding_cost = quantity * funding_price * float(rate.funding_rate)
        cash -= funding_cost
        funding_paid += funding_cost
        funding_index += 1

    final_equity = max(cash + quantity * float(final_candle.close), 0.0)
    peak_equity = max(peak_equity, final_equity)
    if peak_equity > 0:
        max_drawdown = max(
            max_drawdown,
            (peak_equity - final_equity) / peak_equity,
        )
    return SMA200PeriodResult(
        start_time=_as_utc(candles[start_index].open_time),
        end_time=_as_utc(final_candle.close_time),
        total_return_pct=(final_equity / initial_balance - 1) * 100,
        buy_and_hold_return_pct=(
            _buy_and_hold_return(
                candles,
                funding_rates,
                start_index=start_index,
                end_index=end_index,
                initial_balance=initial_balance,
                fee_rate=fee_rate,
                slippage_rate=slippage_rate,
            )
            if include_benchmark
            else 0.0
        ),
        max_drawdown_pct=max_drawdown * 100,
        position_changes=position_changes,
        exposure_pct=exposed_candles / max(end_index - start_index, 1) * 100,
        fees_paid=fees_paid,
        slippage_paid=slippage_paid,
        funding_paid=funding_paid,
    )


def _buy_and_hold_return(
    candles: list[CandlePayload],
    funding_rates: list[FundingRate],
    *,
    start_index: int,
    end_index: int,
    initial_balance: float,
    fee_rate: float,
    slippage_rate: float,
) -> float:
    positions = [1] * len(candles)
    result = _simulate_period(
        candles,
        funding_rates,
        positions,
        start_index=start_index,
        end_index=end_index,
        initial_balance=initial_balance,
        fee_bps=fee_rate * 10_000,
        slippage_bps=slippage_rate * 10_000,
        include_benchmark=False,
    )
    return result.total_return_pct


def _funding_mark_price(
    rate: FundingRate,
    *,
    candle_open_times: list[datetime],
    candle_opens: list[CandlePayload],
) -> float:
    if rate.mark_price is not None:
        return float(rate.mark_price)
    candle_index = bisect_right(
        candle_open_times,
        _as_utc(rate.funding_time),
    ) - 1
    candle_index = max(candle_index, 0)
    return float(candle_opens[candle_index].open)


def _require_contiguous_daily_candles(candles: list[CandlePayload]) -> None:
    daily = interval_duration("1d")
    for previous, current in zip(candles, candles[1:], strict=False):
        elapsed = _as_utc(current.open_time) - _as_utc(previous.open_time)
        if elapsed > daily + timedelta(seconds=1):
            raise ValueError("Daily SMA200 history contains candle gaps.")
        if elapsed < daily - timedelta(seconds=1):
            raise ValueError("Daily SMA200 history contains overlapping candles.")


def _require_funding_coverage(
    candles: list[CandlePayload],
    rates: list[FundingRate],
) -> None:
    if not rates:
        raise ValueError("Daily SMA200 futures evaluation requires funding history.")
    first_candle = _as_utc(candles[0].open_time)
    last_candle = _as_utc(candles[-1].close_time)
    tolerance = timedelta(hours=24)
    if (
        _as_utc(rates[0].funding_time) - first_candle > tolerance
        or last_candle - _as_utc(rates[-1].funding_time) > tolerance
        or any(
            _as_utc(current.funding_time) - _as_utc(previous.funding_time) > tolerance
            for previous, current in zip(rates, rates[1:], strict=False)
        )
    ):
        raise ValueError("Funding history does not adequately cover daily SMA200 candles.")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
