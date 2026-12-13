from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import fmean, median

from backend.app.market_data.service import interval_duration
from backend.app.models import Candle
from backend.app.signals.engine import MINIMUM_CANDLES, evaluate_signal


@dataclass(frozen=True)
class BacktestResult:
    candle_count: int
    evaluation_candle_count: int
    warmup_candle_count: int
    evaluated_signals: int
    start_time: datetime
    end_time: datetime
    initial_balance: float
    final_balance: float
    total_return_pct: float
    buy_and_hold_return_pct: float
    max_drawdown_pct: float
    completed_trades: int
    winning_trades: int
    fees_paid: float
    slippage_paid: float
    fee_bps: float
    slippage_bps: float


@dataclass(frozen=True)
class ChronologicalHoldoutResult:
    split_index: int
    split_percent: int
    development: BacktestResult
    holdout: BacktestResult


@dataclass(frozen=True)
class RollingEvaluationResult:
    window_count: int
    mean_return_pct: float
    median_return_pct: float
    mean_buy_and_hold_return_pct: float
    positive_windows: int
    windows: tuple[BacktestResult, ...]


def latest_contiguous_candles(candles: list[Candle]) -> list[Candle]:
    ordered = sorted(
        (candle for candle in candles if candle.is_closed),
        key=lambda candle: candle.open_time,
    )
    for index in range(len(ordered) - 1, 0, -1):
        gap = _as_utc(ordered[index].open_time) - _as_utc(ordered[index - 1].close_time)
        if gap > timedelta(seconds=1):
            return ordered[index:]
    return ordered


def run_backtest(
    candles: list[Candle],
    interval: str,
    *,
    initial_balance: float = 10_000,
    fee_bps: float = 10,
    slippage_bps: float = 5,
    trade_start_index: int = MINIMUM_CANDLES,
) -> BacktestResult:
    if initial_balance <= 0:
        raise ValueError("Initial balance must be greater than zero.")
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("Fee and slippage assumptions cannot be negative.")
    duration = interval_duration(interval)
    closed = sorted(
        (candle for candle in candles if candle.is_closed),
        key=lambda candle: candle.open_time,
    )
    if trade_start_index < MINIMUM_CANDLES:
        raise ValueError(f"Backtest needs {MINIMUM_CANDLES} warmup candles.")
    if len(closed) <= trade_start_index:
        raise ValueError(
            f"Backtesting needs at least {trade_start_index + 1} closed candles "
            "to allow next-candle execution."
        )
    _require_contiguous_candles(closed)

    fee_rate = fee_bps / 10_000
    slippage_rate = slippage_bps / 10_000
    cash = initial_balance
    quantity = 0.0
    entry_equity = 0.0
    completed_trades = 0
    winning_trades = 0
    fees_paid = 0.0
    slippage_paid = 0.0
    evaluated_signals = 0
    peak_equity = initial_balance
    max_drawdown = 0.0

    for index in range(trade_start_index - 1, len(closed) - 1):
        candle = closed[index]
        next_candle = closed[index + 1]
        evaluation = evaluate_signal(
            closed[index - MINIMUM_CANDLES + 1 : index + 1],
            duration,
            now=candle.close_time,
        )
        evaluated_signals += 1

        if evaluation.direction == "BUY" and quantity == 0:
            reference_price = float(next_candle.open)
            entry_price = reference_price * (1 + slippage_rate)
            entry_equity = cash
            quantity = cash / (entry_price * (1 + fee_rate))
            entry_fee = quantity * entry_price * fee_rate
            fees_paid += entry_fee
            slippage_paid += quantity * (entry_price - reference_price)
            cash = 0.0
        elif evaluation.direction == "SELL" and quantity > 0:
            reference_price = float(next_candle.open)
            exit_price = reference_price * (1 - slippage_rate)
            gross_proceeds = quantity * exit_price
            exit_fee = gross_proceeds * fee_rate
            fees_paid += exit_fee
            slippage_paid += quantity * (reference_price - exit_price)
            cash = gross_proceeds - exit_fee
            completed_trades += 1
            winning_trades += int(cash > entry_equity)
            peak_equity = max(peak_equity, cash)
            if peak_equity > 0:
                max_drawdown = max(max_drawdown, (peak_equity - cash) / peak_equity)
            quantity = 0.0

        equity = _liquidation_value(
            cash,
            quantity,
            float(next_candle.close),
            fee_rate,
            slippage_rate,
        )
        peak_equity = max(peak_equity, equity)
        if peak_equity > 0:
            max_drawdown = max(max_drawdown, (peak_equity - equity) / peak_equity)

    last_candle = closed[-1]
    if quantity > 0:
        reference_price = float(last_candle.close)
        exit_price = reference_price * (1 - slippage_rate)
        gross_proceeds = quantity * exit_price
        exit_fee = gross_proceeds * fee_rate
        fees_paid += exit_fee
        slippage_paid += quantity * (reference_price - exit_price)
        cash = gross_proceeds - exit_fee
        completed_trades += 1
        winning_trades += int(cash > entry_equity)

    comparable_start_price = float(closed[trade_start_index].open)
    comparable_end_price = float(last_candle.close)
    buy_and_hold_start = comparable_start_price * (1 + slippage_rate)
    buy_and_hold_quantity = initial_balance / (buy_and_hold_start * (1 + fee_rate))
    buy_and_hold_end = comparable_end_price * (1 - slippage_rate)
    buy_and_hold_final = buy_and_hold_quantity * buy_and_hold_end * (1 - fee_rate)

    return BacktestResult(
        candle_count=len(closed),
        evaluation_candle_count=len(closed) - trade_start_index,
        warmup_candle_count=trade_start_index,
        evaluated_signals=evaluated_signals,
        start_time=closed[trade_start_index].open_time,
        end_time=last_candle.close_time,
        initial_balance=initial_balance,
        final_balance=cash,
        total_return_pct=(cash / initial_balance - 1) * 100,
        buy_and_hold_return_pct=(buy_and_hold_final / initial_balance - 1) * 100,
        max_drawdown_pct=max_drawdown * 100,
        completed_trades=completed_trades,
        winning_trades=winning_trades,
        fees_paid=fees_paid,
        slippage_paid=slippage_paid,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
    )


def run_chronological_holdout(
    candles: list[Candle],
    interval: str,
    *,
    initial_balance: float = 10_000,
    fee_bps: float = 10,
    slippage_bps: float = 5,
    development_percent: int = 70,
) -> ChronologicalHoldoutResult:
    if not 50 <= development_percent <= 85:
        raise ValueError("Development split must be between 50% and 85%.")
    closed = sorted(
        (candle for candle in candles if candle.is_closed),
        key=lambda candle: candle.open_time,
    )
    split_index = len(closed) * development_percent // 100
    minimum_segment_size = MINIMUM_CANDLES + 1
    if split_index < minimum_segment_size or len(closed) - split_index < minimum_segment_size:
        raise ValueError(
            "Chronological holdout needs at least 61 closed candles in both the "
            "development and holdout segments."
        )
    _require_contiguous_candles(closed)
    development = run_backtest(
        closed[:split_index],
        interval,
        initial_balance=initial_balance,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
    )
    holdout_context = closed[split_index - MINIMUM_CANDLES :]
    holdout = run_backtest(
        holdout_context,
        interval,
        initial_balance=initial_balance,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
    )
    return ChronologicalHoldoutResult(
        split_index=split_index,
        split_percent=development_percent,
        development=development,
        holdout=holdout,
    )


def run_rolling_evaluation(
    candles: list[Candle],
    interval: str,
    *,
    initial_balance: float = 10_000,
    fee_bps: float = 10,
    slippage_bps: float = 5,
    window_count: int = 5,
) -> RollingEvaluationResult:
    if not 3 <= window_count <= 10:
        raise ValueError("Rolling evaluation needs between 3 and 10 windows.")
    closed = sorted(
        (candle for candle in candles if candle.is_closed),
        key=lambda candle: candle.open_time,
    )
    evaluation_candle_count = len(closed) - MINIMUM_CANDLES
    minimum_window_size = MINIMUM_CANDLES + 1
    if evaluation_candle_count < window_count * minimum_window_size:
        required = MINIMUM_CANDLES + window_count * minimum_window_size
        raise ValueError(
            f"Rolling evaluation needs at least {required} closed candles to provide "
            f"{minimum_window_size} evaluation candles in each of {window_count} windows."
        )
    _require_contiguous_candles(closed)

    results: list[BacktestResult] = []
    for window_index in range(window_count):
        evaluation_start = (
            MINIMUM_CANDLES + evaluation_candle_count * window_index // window_count
        )
        evaluation_end = (
            MINIMUM_CANDLES + evaluation_candle_count * (window_index + 1) // window_count
        )
        window_candles = closed[
            evaluation_start - MINIMUM_CANDLES : evaluation_end
        ]
        results.append(
            run_backtest(
                window_candles,
                interval,
                initial_balance=initial_balance,
                fee_bps=fee_bps,
                slippage_bps=slippage_bps,
            )
        )

    returns = [result.total_return_pct for result in results]
    return RollingEvaluationResult(
        window_count=window_count,
        mean_return_pct=fmean(returns),
        median_return_pct=median(returns),
        mean_buy_and_hold_return_pct=fmean(
            result.buy_and_hold_return_pct for result in results
        ),
        positive_windows=sum(result.total_return_pct > 0 for result in results),
        windows=tuple(results),
    )


def _require_contiguous_candles(candles: list[Candle]) -> None:
    for previous, current in zip(candles, candles[1:], strict=False):
        previous_close = _as_utc(previous.close_time)
        current_open = _as_utc(current.open_time)
        if current_open - previous_close > timedelta(seconds=1):
            raise ValueError(
                "Backtest data contains a candle gap; repair or select a contiguous range first."
            )
        if current_open < previous_close - timedelta(seconds=1):
            raise ValueError("Backtest data contains overlapping candles.")


def _liquidation_value(
    cash: float,
    quantity: float,
    close: float,
    fee_rate: float,
    slippage_rate: float,
) -> float:
    if quantity == 0:
        return cash
    return quantity * close * (1 - slippage_rate) * (1 - fee_rate)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
