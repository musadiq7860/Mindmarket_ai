from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from statistics import fmean, median

from backend.app.market_data.binance import CandlePayload, FundingRate
from backend.app.market_data.service import interval_duration
from backend.app.signals.engine import MINIMUM_CANDLES
from backend.app.signals.futures_setup import evaluate_futures_setup

WALK_FORWARD_WINDOWS = 5
MINIMUM_HISTORY_DAYS = 90
DEFAULT_INITIAL_BALANCE = 10_000.0
DEFAULT_FEE_BPS = 5.0
DEFAULT_SLIPPAGE_BPS = 2.0


@dataclass(frozen=True)
class FuturesBacktestWindow:
    start_time: datetime
    end_time: datetime
    evaluation_candles: int
    completed_trades: int
    winning_trades: int
    total_return_pct: float
    buy_and_hold_return_pct: float
    max_drawdown_pct: float
    fees_paid: float
    slippage_paid: float
    funding_paid: float
    profit_factor: float | None


@dataclass(frozen=True)
class FuturesWalkForwardResult:
    candle_count: int
    funding_rate_count: int
    window_count: int
    positive_windows: int
    mean_return_pct: float
    median_return_pct: float
    mean_buy_and_hold_return_pct: float
    total_trades: int
    windows: tuple[FuturesBacktestWindow, ...]


def run_futures_walk_forward(
    candles: list[CandlePayload],
    funding_rates: list[FundingRate],
    *,
    symbol: str,
    interval: str = "5m",
    initial_balance: float = DEFAULT_INITIAL_BALANCE,
    fee_bps: float = DEFAULT_FEE_BPS,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    window_count: int = WALK_FORWARD_WINDOWS,
) -> FuturesWalkForwardResult:
    if initial_balance <= 0:
        raise ValueError("Initial balance must be greater than zero.")
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("Fee and slippage assumptions cannot be negative.")
    if not 3 <= window_count <= 10:
        raise ValueError("Walk-forward evaluation needs between 3 and 10 windows.")

    ordered = sorted(candles, key=lambda candle: candle.open_time)
    closed = [
        candle
        for candle in ordered
        if candle.close_time <= datetime.now(UTC)
    ]
    if len(closed) <= MINIMUM_CANDLES:
        raise ValueError(
            f"Futures evaluation needs more than {MINIMUM_CANDLES} closed candles."
        )
    minimum_history = timedelta(days=MINIMUM_HISTORY_DAYS)
    if closed[-1].close_time - closed[0].open_time < minimum_history:
        raise ValueError(
            "Futures walk-forward evaluation needs at least "
            f"{MINIMUM_HISTORY_DAYS} days of closed candles."
        )
    _require_contiguous(closed, interval)
    if any(candle.close <= 0 for candle in closed):
        raise ValueError("Futures evaluation requires positive candle prices.")

    rates = sorted(funding_rates, key=lambda rate: rate.funding_time)
    if not rates:
        raise ValueError(
            "Funding history is unavailable; a perpetual-futures evaluation cannot omit funding."
        )
    coverage_tolerance = timedelta(hours=24)
    if (
        rates[0].funding_time - closed[0].open_time > coverage_tolerance
        or closed[-1].close_time - rates[-1].funding_time > coverage_tolerance
        or any(
            current.funding_time - previous.funding_time > coverage_tolerance
            for previous, current in zip(rates, rates[1:], strict=False)
        )
    ):
        raise ValueError(
            "Funding history does not cover the candle range closely enough for evaluation."
        )

    signal_count = len(closed) - MINIMUM_CANDLES - 1
    minimum_per_window = MINIMUM_CANDLES + 1
    if signal_count < window_count * minimum_per_window:
        raise ValueError(
            f"Futures walk-forward evaluation needs at least "
            f"{MINIMUM_CANDLES + window_count * minimum_per_window + 1} "
            "closed candles for the requested windows."
        )
    if signal_count < window_count:
        raise ValueError("Not enough closed futures candles for the requested windows.")
    window_signal_count = signal_count
    windows: list[FuturesBacktestWindow] = []
    for window_index in range(window_count):
        start_index = (
            MINIMUM_CANDLES + window_signal_count * window_index // window_count
        )
        end_index = (
            MINIMUM_CANDLES + window_signal_count * (window_index + 1) // window_count
        )
        if end_index - start_index < minimum_per_window:
            raise ValueError("Each futures evaluation window is too short.")
        windows.append(
            _run_window(
                closed,
                rates,
                start_index=start_index,
                end_index=end_index,
                symbol=symbol,
                interval=interval,
                initial_balance=initial_balance,
                fee_bps=fee_bps,
                slippage_bps=slippage_bps,
            )
        )

    returns = [window.total_return_pct for window in windows]
    return FuturesWalkForwardResult(
        candle_count=len(closed),
        funding_rate_count=len(rates),
        window_count=window_count,
        positive_windows=sum(value > 0 for value in returns),
        mean_return_pct=fmean(returns),
        median_return_pct=median(returns),
        mean_buy_and_hold_return_pct=fmean(
            window.buy_and_hold_return_pct for window in windows
        ),
        total_trades=sum(window.completed_trades for window in windows),
        windows=tuple(windows),
    )


def _run_window(
    candles: list[CandlePayload],
    funding_rates: list[FundingRate],
    *,
    start_index: int,
    end_index: int,
    symbol: str,
    interval: str,
    initial_balance: float,
    fee_bps: float,
    slippage_bps: float,
) -> FuturesBacktestWindow:
    fee_rate = fee_bps / 10_000
    slippage_rate = slippage_bps / 10_000
    equity = initial_balance
    peak_equity = initial_balance
    max_drawdown = 0.0
    fees_paid = 0.0
    slippage_paid = 0.0
    funding_paid = 0.0
    winning_trades = 0
    trade_returns: list[float] = []

    for index in range(start_index, end_index):
        signal_candle = candles[index]
        next_candle = candles[index + 1]
        setup = evaluate_futures_setup(
            candles[index - MINIMUM_CANDLES + 1 : index + 1],
            symbol=symbol,
            interval=interval,
            now=signal_candle.close_time + timedelta(milliseconds=1),
        )
        if setup.direction == "NO_TRADE":
            continue
        if setup.entry_low is None or setup.entry_high is None:
            continue

        direction = 1 if setup.direction == "LONG" else -1
        limit_price = setup.entry_high if direction == 1 else setup.entry_low
        raw_entry = _limit_fill_price(next_candle, direction, limit_price)
        if raw_entry is None:
            continue

        stop = setup.stop_loss
        target = setup.target_1
        if stop is None or target is None:
            continue
        raw_exit = _conservative_exit_price(
            next_candle,
            direction=direction,
            stop_loss=stop,
            target=target,
        )

        entry_price = raw_entry * (1 + direction * slippage_rate)
        exit_price = raw_exit * (1 - direction * slippage_rate)
        quantity = equity / entry_price
        entry_notional = quantity * entry_price
        exit_notional = quantity * exit_price
        entry_fee = entry_notional * fee_rate
        exit_fee = exit_notional * fee_rate
        funding_cost = _funding_cost(
            funding_rates,
            entry_time=next_candle.open_time,
            exit_time=next_candle.close_time,
            quantity=quantity,
            entry_price=entry_price,
            direction=direction,
        )
        trade_slippage = quantity * (
            abs(entry_price - raw_entry) + abs(exit_price - raw_exit)
        )
        gross_pnl = quantity * (exit_price - entry_price) * direction
        net_pnl = gross_pnl - entry_fee - exit_fee - funding_cost
        trade_return = net_pnl / equity
        equity += net_pnl
        fees_paid += entry_fee + exit_fee
        slippage_paid += trade_slippage
        funding_paid += funding_cost
        winning_trades += int(net_pnl > 0)
        trade_returns.append(trade_return)
        peak_equity = max(peak_equity, equity)
        if peak_equity > 0:
            max_drawdown = max(max_drawdown, (peak_equity - equity) / peak_equity)
        if equity <= 0:
            equity = 0.0
            break

    test_start = candles[start_index].open_time
    test_end = candles[end_index].close_time
    buy_and_hold_return = _buy_and_hold_return(
        candles[start_index : end_index + 1],
        funding_rates,
        initial_balance=initial_balance,
        fee_rate=fee_rate,
        slippage_rate=slippage_rate,
    )
    gross_profit = sum(value for value in trade_returns if value > 0)
    gross_loss = abs(sum(value for value in trade_returns if value < 0))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else None
    return FuturesBacktestWindow(
        start_time=test_start,
        end_time=test_end,
        evaluation_candles=end_index - start_index,
        completed_trades=len(trade_returns),
        winning_trades=winning_trades,
        total_return_pct=(equity / initial_balance - 1) * 100,
        buy_and_hold_return_pct=buy_and_hold_return * 100,
        max_drawdown_pct=max_drawdown * 100,
        fees_paid=fees_paid,
        slippage_paid=slippage_paid,
        funding_paid=funding_paid,
        profit_factor=profit_factor,
    )


def _limit_fill_price(
    candle: CandlePayload,
    direction: int,
    limit_price: Decimal,
) -> float | None:
    price = float(limit_price)
    opened = float(candle.open)
    high = float(candle.high)
    low = float(candle.low)
    if direction == 1:
        if opened <= price:
            return opened
        return price if low <= price <= high else None
    if opened >= price:
        return opened
    return price if low <= price <= high else None


def _conservative_exit_price(
    candle: CandlePayload,
    *,
    direction: int,
    stop_loss: Decimal,
    target: Decimal,
) -> float:
    opened = float(candle.open)
    high = float(candle.high)
    low = float(candle.low)
    stop = float(stop_loss)
    take_profit = float(target)
    if direction == 1:
        if opened <= stop:
            return opened
        if low <= stop:
            return stop
        if opened >= take_profit:
            return opened
        if high >= take_profit:
            return take_profit
    else:
        if opened >= stop:
            return opened
        if high >= stop:
            return stop
        if opened <= take_profit:
            return opened
        if low <= take_profit:
            return take_profit
    return float(candle.close)


def _funding_cost(
    funding_rates: list[FundingRate],
    *,
    entry_time: datetime,
    exit_time: datetime,
    quantity: float,
    entry_price: float,
    direction: int,
) -> float:
    start = bisect_left(
        funding_rates,
        entry_time,
        key=lambda rate: rate.funding_time,
    )
    end = bisect_right(
        funding_rates,
        exit_time,
        key=lambda rate: rate.funding_time,
    )
    return sum(
        quantity
        * float(rate.mark_price or entry_price)
        * float(rate.funding_rate)
        * direction
        for rate in funding_rates[start:end]
    )


def _buy_and_hold_return(
    candles: list[CandlePayload],
    funding_rates: list[FundingRate],
    *,
    initial_balance: float,
    fee_rate: float,
    slippage_rate: float,
) -> float:
    first = candles[0]
    last = candles[-1]
    reference_entry = float(first.open)
    reference_exit = float(last.close)
    entry_price = reference_entry * (1 + slippage_rate)
    exit_price = reference_exit * (1 - slippage_rate)
    quantity = initial_balance / entry_price
    fees = quantity * entry_price * fee_rate + quantity * exit_price * fee_rate
    funding = _funding_cost(
        funding_rates,
        entry_time=first.open_time,
        exit_time=last.close_time,
        quantity=quantity,
        entry_price=entry_price,
        direction=1,
    )
    return (
        quantity * (exit_price - entry_price) - fees - funding
    ) / initial_balance


def _require_contiguous(candles: list[CandlePayload], interval: str) -> None:
    duration = interval_duration(interval)
    for previous, current in zip(candles, candles[1:], strict=False):
        elapsed = current.open_time - previous.open_time
        if elapsed > duration + timedelta(seconds=1):
            raise ValueError(
                "Futures evaluation data contains candle gaps; "
                "a complete contiguous range is required."
            )
        if elapsed < duration - timedelta(seconds=1):
            raise ValueError("Futures evaluation data contains overlapping candles.")
