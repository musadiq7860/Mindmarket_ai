from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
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


class PaperAccount(Base):
    __tablename__ = "paper_accounts"
    __table_args__ = (
        CheckConstraint("initial_balance > 0", name="ck_paper_initial_balance_positive"),
        CheckConstraint("cash_balance >= 0", name="ck_paper_cash_balance_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    initial_balance: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    cash_balance: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaperPosition(Base):
    __tablename__ = "paper_positions"
    __table_args__ = (
        UniqueConstraint("account_id", "venue", "symbol", name="uq_paper_position_identity"),
        CheckConstraint("quantity > 0", name="ck_paper_position_quantity_positive"),
        CheckConstraint("cost_basis >= 0", name="ck_paper_position_cost_basis_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    venue: Mapped[str] = mapped_column(String(32))
    symbol: Mapped[str] = mapped_column(String(32))
    quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    cost_basis: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PaperTrade(Base):
    __tablename__ = "paper_trades"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_paper_trade_quantity_positive"),
        CheckConstraint("market_price > 0", name="ck_paper_trade_market_price_positive"),
        CheckConstraint("execution_price > 0", name="ck_paper_trade_execution_price_positive"),
        CheckConstraint("fee >= 0", name="ck_paper_trade_fee_nonnegative"),
        CheckConstraint("slippage >= 0", name="ck_paper_trade_slippage_nonnegative"),
        Index("ix_paper_trades_account_created_at", "account_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    venue: Mapped[str] = mapped_column(String(32))
    symbol: Mapped[str] = mapped_column(String(32))
    interval: Mapped[str] = mapped_column(String(8))
    side: Mapped[str] = mapped_column(String(8))
    quantity: Mapped[Decimal] = mapped_column(Numeric(38, 18))
    market_price: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    execution_price: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    quote_amount: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    fee: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    slippage: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(30, 12), default=Decimal("0"))
    signal_direction: Mapped[str | None] = mapped_column(String(16), nullable=True)
    signal_candle_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
