from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.market_data.service import interval_duration
from backend.app.models import Candle, PaperAccount, PaperPosition, PaperTrade, ResearchSignal
from backend.app.signals.engine import RULE_VERSION

DEFAULT_PAPER_BALANCE = Decimal("10000")
PAPER_FEE_BPS = Decimal("10")
PAPER_SLIPPAGE_BPS = Decimal("5")
QUANTITY_STEP = Decimal("0.000000000000000001")
BPS_DENOMINATOR = Decimal("10000")


class PaperTradingError(ValueError):
    pass


@dataclass(frozen=True)
class PaperPositionSnapshot:
    venue: str
    symbol: str
    quantity: Decimal
    average_entry_price: Decimal
    cost_basis: Decimal
    mark_price: Decimal | None
    liquidation_value: Decimal | None
    unrealized_pnl: Decimal | None


@dataclass(frozen=True)
class PaperAccountSnapshot:
    account: PaperAccount
    equity: Decimal | None
    realized_pnl: Decimal
    unrealized_pnl: Decimal | None
    total_return_pct: Decimal | None
    position: PaperPositionSnapshot | None
    recent_trades: list[PaperTrade]
    market_data_as_of: datetime | None
    market_data_fresh: bool


def get_or_create_account(
    session: Session,
    *,
    initial_balance: Decimal = DEFAULT_PAPER_BALANCE,
) -> PaperAccount:
    account = session.get(PaperAccount, 1)
    if account is not None:
        return account

    now = datetime.now(UTC)
    account = PaperAccount(
        id=1,
        initial_balance=initial_balance,
        cash_balance=initial_balance,
        created_at=now,
        updated_at=now,
    )
    session.add(account)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        account = session.get(PaperAccount, 1)
        if account is None:
            raise
        return account
    session.refresh(account)
    return account


def place_paper_buy(
    session: Session,
    *,
    venue: str,
    symbol: str,
    interval: str,
    quote_budget: Decimal,
    now: datetime | None = None,
) -> PaperTrade:
    account = get_or_create_account(session)
    candle = _latest_fresh_candle(
        session,
        venue=venue,
        symbol=symbol,
        interval=interval,
        now=now,
    )
    if quote_budget > account.cash_balance:
        raise PaperTradingError("Paper account has insufficient cash for this buy.")

    fee_rate = PAPER_FEE_BPS / BPS_DENOMINATOR
    slippage_rate = PAPER_SLIPPAGE_BPS / BPS_DENOMINATOR
    market_price = candle.close
    execution_price = market_price * (Decimal("1") + slippage_rate)
    intended_notional = quote_budget / (Decimal("1") + fee_rate)
    quantity = (intended_notional / execution_price).quantize(
        QUANTITY_STEP,
        rounding=ROUND_DOWN,
    )
    if quantity <= 0:
        raise PaperTradingError("Paper buy amount is too small to produce a position.")

    quote_amount = quantity * execution_price
    fee = quote_amount * fee_rate
    total_cost = quote_amount + fee
    if total_cost > account.cash_balance:
        raise PaperTradingError("Paper account has insufficient cash after estimated fees.")

    position = session.scalar(
        select(PaperPosition).where(
            PaperPosition.account_id == account.id,
            PaperPosition.venue == venue,
            PaperPosition.symbol == symbol,
        )
    )
    if position is None:
        position = PaperPosition(
            account_id=account.id,
            venue=venue,
            symbol=symbol,
            quantity=Decimal("0"),
            cost_basis=Decimal("0"),
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
        session.add(position)

    position.quantity += quantity
    position.cost_basis += total_cost
    position.updated_at = datetime.now(UTC)
    account.cash_balance -= total_cost
    account.updated_at = datetime.now(UTC)

    trade = _new_trade(
        session=session,
        account=account,
        candle=candle,
        venue=venue,
        symbol=symbol,
        interval=interval,
        side="BUY",
        quantity=quantity,
        market_price=market_price,
        execution_price=execution_price,
        quote_amount=quote_amount,
        fee=fee,
        slippage=quantity * (execution_price - market_price),
    )
    session.add(trade)
    session.commit()
    session.refresh(trade)
    return trade


def place_paper_sell(
    session: Session,
    *,
    venue: str,
    symbol: str,
    interval: str,
    now: datetime | None = None,
) -> PaperTrade:
    account = get_or_create_account(session)
    candle = _latest_fresh_candle(
        session,
        venue=venue,
        symbol=symbol,
        interval=interval,
        now=now,
    )
    position = session.scalar(
        select(PaperPosition).where(
            PaperPosition.account_id == account.id,
            PaperPosition.venue == venue,
            PaperPosition.symbol == symbol,
        )
    )
    if position is None:
        raise PaperTradingError("There is no open paper position to sell.")

    fee_rate = PAPER_FEE_BPS / BPS_DENOMINATOR
    slippage_rate = PAPER_SLIPPAGE_BPS / BPS_DENOMINATOR
    market_price = candle.close
    execution_price = market_price * (Decimal("1") - slippage_rate)
    quantity = position.quantity
    quote_amount = quantity * execution_price
    fee = quote_amount * fee_rate
    proceeds = quote_amount - fee
    realized_pnl = proceeds - position.cost_basis

    account.cash_balance += proceeds
    account.updated_at = datetime.now(UTC)
    trade = _new_trade(
        session=session,
        account=account,
        candle=candle,
        venue=venue,
        symbol=symbol,
        interval=interval,
        side="SELL",
        quantity=quantity,
        market_price=market_price,
        execution_price=execution_price,
        quote_amount=quote_amount,
        fee=fee,
        slippage=quantity * (market_price - execution_price),
        realized_pnl=realized_pnl,
    )
    session.add(trade)
    session.delete(position)
    session.commit()
    session.refresh(trade)
    return trade


def reset_paper_account(
    session: Session,
    *,
    initial_balance: Decimal,
) -> PaperAccount:
    account = get_or_create_account(session, initial_balance=initial_balance)
    session.query(PaperTrade).filter(PaperTrade.account_id == account.id).delete()
    session.query(PaperPosition).filter(PaperPosition.account_id == account.id).delete()
    account.initial_balance = initial_balance
    account.cash_balance = initial_balance
    account.updated_at = datetime.now(UTC)
    session.commit()
    session.refresh(account)
    return account


def get_paper_account_snapshot(
    session: Session,
    *,
    venue: str,
    symbol: str,
    interval: str,
    now: datetime | None = None,
) -> PaperAccountSnapshot:
    current_time = now or datetime.now(UTC)
    account = get_or_create_account(session)
    candle = session.scalar(
        select(Candle)
        .where(
            Candle.venue == venue,
            Candle.symbol == symbol,
            Candle.interval == interval,
            Candle.is_closed.is_(True),
        )
        .order_by(Candle.open_time.desc())
        .limit(1)
    )
    data_fresh = _is_fresh(candle, interval=interval, now=current_time) if candle else False
    position = session.scalar(
        select(PaperPosition).where(
            PaperPosition.account_id == account.id,
            PaperPosition.venue == venue,
            PaperPosition.symbol == symbol,
        )
    )
    position_snapshot = None
    unrealized_pnl = Decimal("0") if position is None else None
    if position is not None:
        mark_price = candle.close if candle else None
        liquidation_value = None
        if mark_price is not None:
            sell_price = mark_price * (
                Decimal("1") - PAPER_SLIPPAGE_BPS / BPS_DENOMINATOR
            )
            gross_value = position.quantity * sell_price
            estimated_fee = gross_value * PAPER_FEE_BPS / BPS_DENOMINATOR
            liquidation_value = gross_value - estimated_fee
            unrealized_pnl = liquidation_value - position.cost_basis
        position_snapshot = PaperPositionSnapshot(
            venue=position.venue,
            symbol=position.symbol,
            quantity=position.quantity,
            average_entry_price=position.cost_basis / position.quantity,
            cost_basis=position.cost_basis,
            mark_price=mark_price,
            liquidation_value=liquidation_value,
            unrealized_pnl=unrealized_pnl,
        )

    equity = (
        account.cash_balance + position_snapshot.liquidation_value
        if position_snapshot is not None and position_snapshot.liquidation_value is not None
        else account.cash_balance if position_snapshot is None else None
    )
    total_return_pct = (
        (equity / account.initial_balance - Decimal("1")) * Decimal("100")
        if equity is not None
        else None
    )
    realized_pnl = session.scalar(
        select(func.coalesce(func.sum(PaperTrade.realized_pnl), 0)).where(
            PaperTrade.account_id == account.id,
            PaperTrade.side == "SELL",
        )
    )
    recent_trades = list(
        session.scalars(
            select(PaperTrade)
            .where(PaperTrade.account_id == account.id)
            .order_by(PaperTrade.created_at.desc())
            .limit(25)
        ).all()
    )
    return PaperAccountSnapshot(
        account=account,
        equity=equity,
        realized_pnl=Decimal(realized_pnl),
        unrealized_pnl=unrealized_pnl,
        total_return_pct=total_return_pct,
        position=position_snapshot,
        recent_trades=recent_trades,
        market_data_as_of=candle.close_time if candle else None,
        market_data_fresh=data_fresh,
    )


def _latest_fresh_candle(
    session: Session,
    *,
    venue: str,
    symbol: str,
    interval: str,
    now: datetime | None,
) -> Candle:
    candle = session.scalar(
        select(Candle)
        .where(
            Candle.venue == venue,
            Candle.symbol == symbol,
            Candle.interval == interval,
            Candle.is_closed.is_(True),
        )
        .order_by(Candle.open_time.desc())
        .limit(1)
    )
    if candle is None:
        raise PaperTradingError("No closed market candle is available for this paper trade.")
    if not _is_fresh(candle, interval=interval, now=now or datetime.now(UTC)):
        raise PaperTradingError("Market data is stale; refresh candles before paper trading.")
    if candle.close <= 0:
        raise PaperTradingError("Cannot paper trade a candle with an invalid price.")
    return candle


def _is_fresh(candle: Candle, *, interval: str, now: datetime) -> bool:
    candle_close_time = _as_utc(candle.close_time)
    current_time = _as_utc(now)
    duration = interval_duration(interval)
    return candle_close_time <= current_time and current_time - candle_close_time <= duration * 3


def _new_trade(
    *,
    session: Session,
    account: PaperAccount,
    candle: Candle,
    venue: str,
    symbol: str,
    interval: str,
    side: str,
    quantity: Decimal,
    market_price: Decimal,
    execution_price: Decimal,
    quote_amount: Decimal,
    fee: Decimal,
    slippage: Decimal,
    realized_pnl: Decimal = Decimal("0"),
) -> PaperTrade:
    return PaperTrade(
        account_id=account.id,
        venue=venue,
        symbol=symbol,
        interval=interval,
        side=side,
        quantity=quantity,
        market_price=market_price,
        execution_price=execution_price,
        quote_amount=quote_amount,
        fee=fee,
        slippage=slippage,
        realized_pnl=realized_pnl,
        signal_direction=_signal_direction_for_candle(
            session,
            candle,
            venue=venue,
            symbol=symbol,
            interval=interval,
        ),
        signal_candle_time=candle.open_time,
        created_at=datetime.now(UTC),
    )


def _signal_direction_for_candle(
    session: Session,
    candle: Candle,
    *,
    venue: str,
    symbol: str,
    interval: str,
) -> str | None:
    signal = session.scalar(
        select(ResearchSignal).where(
            ResearchSignal.venue == venue,
            ResearchSignal.symbol == symbol,
            ResearchSignal.interval == interval,
            ResearchSignal.candle_time == candle.open_time,
            ResearchSignal.rule_version == RULE_VERSION,
        )
    )
    return signal.direction if signal is not None else None


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
