import asyncio
import logging
from typing import Protocol

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.config import Settings
from backend.app.database import SessionLocal
from backend.app.market_data.binance import (
    BinanceSpotClient,
    CandlePayload,
    ProviderError,
)
from backend.app.market_data.collector_state import collector_state
from backend.app.market_data.kraken import KrakenSpotClient
from backend.app.market_data.service import store_candles
from backend.app.signals.service import record_latest_signal

logger = logging.getLogger(__name__)


class CandleProvider(Protocol):
    async def fetch_candles(
        self,
        symbol: str,
        interval: str,
        limit: int,
    ) -> list[CandlePayload]: ...


async def collect_latest_candles(
    session: Session,
    client: CandleProvider,
    settings: Settings,
    limit: int,
) -> tuple[list[CandlePayload], int, int]:
    candles = await client.fetch_candles(
        settings.market_data_symbol,
        settings.market_data_interval,
        limit,
    )
    if not candles:
        raise ProviderError("The market-data provider returned no candles")
    inserted, updated = store_candles(
        session,
        symbol=settings.market_data_symbol.upper(),
        interval=settings.market_data_interval,
        candles=candles,
        venue=("kraken_spot" if settings.market_data_provider == "kraken_spot" else "binance_spot"),
    )
    return candles, inserted, updated


async def run_market_data_collector(settings: Settings) -> None:
    if settings.market_data_provider == "kraken_spot":
        client: CandleProvider = KrakenSpotClient(
            base_url=settings.market_data_base_url,
            timeout_seconds=settings.market_data_timeout_seconds,
            dns_fallback_enabled=settings.market_data_doh_fallback_enabled,
            doh_resolver_url=settings.market_data_doh_resolver_url,
        )
    else:
        client = BinanceSpotClient(
            settings.market_data_base_url,
            timeout_seconds=settings.market_data_timeout_seconds,
        )
    retry_delay = 5.0
    initial_poll = True
    while True:
        try:
            with SessionLocal() as session:
                candles, inserted, updated = await collect_latest_candles(
                    session,
                    client,
                    settings,
                    limit=720 if initial_poll else 2,
                )
                try:
                    signal = record_latest_signal(
                        session,
                        venue=settings.market_data_provider,
                        symbol=settings.market_data_symbol.upper(),
                        interval=settings.market_data_interval,
                    )
                except ValueError as error:
                    logger.warning("Signal evaluation skipped: %s", error)
                    signal = None
            logger.info(
                "Market-data poll succeeded for %s %s: received=%s inserted=%s "
                "updated=%s signal=%s",
                settings.market_data_symbol,
                settings.market_data_interval,
                len(candles),
                inserted,
                updated,
                signal.direction if signal is not None else "not_evaluated",
            )
            collector_state.succeeded()
            initial_poll = False
            retry_delay = 5.0
            delay = settings.market_data_poll_interval_seconds
        except (ProviderError, SQLAlchemyError, ValueError) as error:
            collector_state.failed(error)
            logger.exception(
                "Market-data poll failed; retrying in %.0f seconds",
                retry_delay,
            )
            delay = retry_delay
            retry_delay = min(retry_delay * 2, 300.0)
        await asyncio.sleep(delay)
