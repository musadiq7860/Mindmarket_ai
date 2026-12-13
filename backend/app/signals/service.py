from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.market_data.service import interval_duration
from backend.app.models import Candle, ResearchSignal
from backend.app.schemas import ResearchSignalRead
from backend.app.signals.engine import RULE_VERSION, evaluate_signal


def record_latest_signal(
    session: Session,
    *,
    venue: str,
    symbol: str,
    interval: str,
) -> ResearchSignalRead:
    statement = (
        select(Candle)
        .where(
            Candle.venue == venue,
            Candle.symbol == symbol,
            Candle.interval == interval,
        )
        .order_by(Candle.open_time.desc())
        .limit(200)
    )
    candles = list(reversed(session.scalars(statement).all()))
    evaluation = evaluate_signal(candles, interval_duration(interval))
    if evaluation.candle_time is None:
        return ResearchSignalRead(
            direction=evaluation.direction,
            symbol=symbol,
            venue=venue,
            interval=interval,
            candle_time=None,
            generated_at=datetime.now(UTC),
            entry_price=None,
            reason=evaluation.reason,
            evidence=evaluation.evidence,
            rule_version=RULE_VERSION,
            validation_status="unvalidated",
            recorded=False,
        )

    existing = session.scalar(
        select(ResearchSignal).where(
            ResearchSignal.venue == venue,
            ResearchSignal.symbol == symbol,
            ResearchSignal.interval == interval,
            ResearchSignal.candle_time == evaluation.candle_time,
            ResearchSignal.rule_version == RULE_VERSION,
        )
    )
    if existing is not None:
        return ResearchSignalRead.model_validate(existing)

    record = ResearchSignal(
        venue=venue,
        symbol=symbol,
        interval=interval,
        candle_time=evaluation.candle_time,
        generated_at=datetime.now(UTC),
        direction=evaluation.direction,
        reason=evaluation.reason,
        entry_price=(
            Decimal(str(evaluation.entry_price))
            if evaluation.entry_price is not None
            else None
        ),
        evidence=evaluation.evidence,
        rule_version=RULE_VERSION,
        validation_status="unvalidated",
    )
    session.add(record)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(
            select(ResearchSignal).where(
                ResearchSignal.venue == venue,
                ResearchSignal.symbol == symbol,
                ResearchSignal.interval == interval,
                ResearchSignal.candle_time == evaluation.candle_time,
                ResearchSignal.rule_version == RULE_VERSION,
            )
        )
        if existing is None:
            raise
        return ResearchSignalRead.model_validate(existing)
    session.refresh(record)
    return ResearchSignalRead.model_validate(record)
