from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database import Base


class Candle(Base):
    __tablename__ = "candles"
    __table_args__ = (
        UniqueConstraint(
            "venue",
            "symbol",
            "interval",
            "open_time",
            name="uq_candle_identity",
        ),
        CheckConstraint("high >= low", name="ck_candle_high_gte_low"),
        CheckConstraint("volume >= 0", name="ck_candle_volume_nonnegative"),
        Index("ix_candles_symbol_interval_open_time", "symbol", "interval", "open_time"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    venue: Mapped[str] = mapped_column(String(32), default="kraken_spot")
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    interval: Mapped[str] = mapped_column(String(8))
    open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    close_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    open: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    high: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    low: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    close: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    volume: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    quote_volume: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    trade_count: Mapped[int] = mapped_column(Integer)
    taker_buy_base_volume: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    taker_buy_quote_volume: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(64), default="rest")
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ResearchSignal(Base):
    __tablename__ = "research_signals"
    __table_args__ = (
        UniqueConstraint(
            "venue",
            "symbol",
            "interval",
            "candle_time",
            "rule_version",
            name="uq_signal_candle_rule",
        ),
        Index("ix_signals_symbol_interval_generated_at", "symbol", "interval", "generated_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    venue: Mapped[str] = mapped_column(String(32))
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    interval: Mapped[str] = mapped_column(String(8))
    candle_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    direction: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(512))
    entry_price: Mapped[Decimal | None] = mapped_column(Numeric(30, 12), nullable=True)
    evidence: Mapped[dict[str, float | int | str]] = mapped_column(JSON)
    rule_version: Mapped[str] = mapped_column(String(64))
    validation_status: Mapped[str] = mapped_column(String(32), default="unvalidated")
