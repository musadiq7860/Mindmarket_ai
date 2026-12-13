from datetime import UTC, datetime, timedelta
from math import floor

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.market_data.binance import CandlePayload
from backend.app.models import Candle


def store_candles(
    session: Session,
    *,
    symbol: str,
    interval: str,
    candles: list[CandlePayload],
    venue: str = "binance_spot",
    source: str = "rest",
) -> tuple[int, int]:
    if not candles:
        return 0, 0

    open_times = [_as_utc(candle.open_time) for candle in candles]
    existing = session.scalars(
        select(Candle).where(
            Candle.venue == venue,
            Candle.symbol == symbol,
            Candle.interval == interval,
            Candle.open_time.in_(open_times),
        )
    ).all()
    existing_by_time = {_as_utc(candle.open_time): candle for candle in existing}
    inserted = 0
    ingested_at = datetime.now(UTC)

    for payload in candles:
        open_time = _as_utc(payload.open_time)
        record = existing_by_time.get(open_time)
        if record is None:
            record = Candle(
                venue=venue,
                symbol=symbol,
                interval=interval,
                open_time=open_time,
                close_time=_as_utc(payload.close_time),
                open=payload.open,
                high=payload.high,
                low=payload.low,
                close=payload.close,
                volume=payload.volume,
                quote_volume=payload.quote_volume,
                trade_count=payload.trade_count,
                taker_buy_base_volume=payload.taker_buy_base_volume,
                taker_buy_quote_volume=payload.taker_buy_quote_volume,
                is_closed=payload.close_time < ingested_at,
                source=source,
                ingested_at=ingested_at,
            )
            session.add(record)
            inserted += 1
        else:
            record.open_time = open_time
            record.close_time = _as_utc(payload.close_time)
            record.open = payload.open
            record.high = payload.high
            record.low = payload.low
            record.close = payload.close
            record.volume = payload.volume
            record.quote_volume = payload.quote_volume
            record.trade_count = payload.trade_count
            record.taker_buy_base_volume = payload.taker_buy_base_volume
            record.taker_buy_quote_volume = payload.taker_buy_quote_volume
            record.is_closed = payload.close_time < ingested_at
            record.source = source
            record.ingested_at = ingested_at

        existing_by_time[open_time] = record

    session.commit()
    return inserted, len(candles) - inserted


def count_missing_intervals(open_times: list[datetime], interval_duration: timedelta) -> int:
    ordered_times = sorted(_as_utc(value) for value in open_times)
    missing = 0
    for previous, current in zip(ordered_times, ordered_times[1:], strict=False):
        difference = current - previous
        if difference > interval_duration:
            missing += max(0, floor(difference / interval_duration) - 1)
    return missing


def interval_duration(interval: str) -> timedelta:
    if interval == "1M":
        raise ValueError("Missing-interval checks do not support calendar-month candles.")
    unit = interval[-1:]
    amount = int(interval[:-1])
    durations = {
        "s": timedelta(seconds=amount),
        "m": timedelta(minutes=amount),
        "h": timedelta(hours=amount),
        "d": timedelta(days=amount),
        "w": timedelta(weeks=amount),
    }
    if unit not in durations:
        raise ValueError(f"Unsupported candle interval: {interval}")
    return durations[unit]


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
