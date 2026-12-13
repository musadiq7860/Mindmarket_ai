import json
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

import httpcore

from backend.app.market_data.binance import CandlePayload, ProviderError
from backend.app.market_data.dns_fallback import KrakenDnsFallbackBackend

KRAKEN_INTERVAL_MINUTES = {
    "1m": 1,
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "4h": 240,
    "1d": 1440,
}


class KrakenSpotClient:
    def __init__(
        self,
        base_url: str = "https://api.kraken.com",
        timeout_seconds: float = 10,
        *,
        dns_fallback_enabled: bool = True,
        doh_resolver_url: str = "https://cloudflare-dns.com/dns-query",
    ):
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._network_backend = (
            KrakenDnsFallbackBackend(
                hostname="api.kraken.com",
                resolver_url=doh_resolver_url,
                timeout_seconds=timeout_seconds,
            )
            if dns_fallback_enabled
            else None
        )

    async def fetch_candles(
        self,
        symbol: str,
        interval: str,
        limit: int,
    ) -> list[CandlePayload]:
        if interval not in KRAKEN_INTERVAL_MINUTES:
            raise ValueError(f"unsupported Kraken candle interval: {interval}")
        if limit < 1 or limit > 720:
            raise ValueError("Kraken OHLC limit must be between 1 and 720")

        url = (
            f"{self._base_url}/0/public/OHLC?"
            + urlencode(
                {
                    "pair": symbol,
                    "interval": KRAKEN_INTERVAL_MINUTES[interval],
                }
            )
        )
        try:
            async with httpcore.AsyncConnectionPool(
                network_backend=self._network_backend,
                max_connections=1,
            ) as client:
                async with client.stream(
                    "GET",
                    url,
                    headers={"accept": "application/json"},
                    extensions={
                        "timeout": {
                            "connect": self._timeout_seconds,
                            "read": self._timeout_seconds,
                            "write": self._timeout_seconds,
                            "pool": self._timeout_seconds,
                        }
                    },
                ) as response:
                    if response.status != 200:
                        raise ProviderError(
                            f"Kraken market-data request returned HTTP {response.status}"
                        )
                    payload = json.loads(await response.aread())
        except (
            httpcore.NetworkError,
            httpcore.TimeoutException,
            httpcore.ProtocolError,
            httpcore.ProxyError,
        ) as error:
            raise ProviderError(f"Kraken market-data request failed: {error}") from error
        except json.JSONDecodeError as error:
            raise ProviderError("Kraken returned invalid JSON") from error

        if not isinstance(payload, dict):
            raise ProviderError("Kraken returned a response in an unexpected format")
        errors = payload.get("error")
        if isinstance(errors, list) and errors:
            raise ProviderError(f"Kraken returned an error: {', '.join(errors)}")

        result = payload.get("result")
        if not isinstance(result, dict):
            raise ProviderError("Kraken returned no OHLC result")
        candle_rows = next(
            (value for key, value in result.items() if key != "last" and isinstance(value, list)),
            None,
        )
        if candle_rows is None:
            raise ProviderError("Kraken returned no OHLC candle rows")

        candles: list[CandlePayload] = []
        for row in candle_rows[-limit:]:
            if not isinstance(row, list) or len(row) < 8:
                raise ProviderError("Kraken returned a malformed candle")
            try:
                open_time = datetime.fromtimestamp(int(row[0]), tz=UTC)
                duration = KRAKEN_INTERVAL_MINUTES[interval]
                close_time = open_time.timestamp() + duration * 60
                candle = CandlePayload(
                    open_time=open_time,
                    close_time=datetime.fromtimestamp(close_time, tz=UTC),
                    open=Decimal(str(row[1])),
                    high=Decimal(str(row[2])),
                    low=Decimal(str(row[3])),
                    close=Decimal(str(row[4])),
                    volume=Decimal(str(row[6])),
                    quote_volume=Decimal("0"),
                    trade_count=int(row[7]),
                    taker_buy_base_volume=Decimal("0"),
                    taker_buy_quote_volume=Decimal("0"),
                )
                candles.append(candle)
            except (InvalidOperation, TypeError, ValueError) as error:
                raise ProviderError(f"Kraken returned an invalid candle: {error}") from error

        if len({candle.open_time for candle in candles}) != len(candles):
            raise ProviderError("Kraken returned duplicate candle open times")
        return candles

    async def fetch_ticker(self, symbol: str) -> tuple[Decimal, datetime]:
        url = f"{self._base_url}/0/public/Ticker?" + urlencode({"pair": symbol})
        try:
            async with httpcore.AsyncConnectionPool(
                network_backend=self._network_backend,
                max_connections=1,
            ) as client:
                async with client.stream(
                    "GET",
                    url,
                    headers={"accept": "application/json"},
                    extensions={
                        "timeout": {
                            "connect": self._timeout_seconds,
                            "read": self._timeout_seconds,
                            "write": self._timeout_seconds,
                            "pool": self._timeout_seconds,
                        }
                    },
                ) as response:
                    if response.status != 200:
                        raise ProviderError(
                            f"Kraken ticker request returned HTTP {response.status}"
                        )
                    payload = json.loads(await response.aread())
        except (
            httpcore.NetworkError,
            httpcore.TimeoutException,
            httpcore.ProtocolError,
            httpcore.ProxyError,
        ) as error:
            raise ProviderError(f"Kraken ticker request failed: {error}") from error
        except json.JSONDecodeError as error:
            raise ProviderError("Kraken returned invalid ticker JSON") from error

        if not isinstance(payload, dict):
            raise ProviderError("Kraken returned a ticker response in an unexpected format")
        errors = payload.get("error")
        if isinstance(errors, list) and errors:
            raise ProviderError(f"Kraken returned an error: {', '.join(errors)}")
        result = payload.get("result")
        if not isinstance(result, dict):
            raise ProviderError("Kraken returned no ticker result")
        ticker = next(
            (value for key, value in result.items() if key != "last" and isinstance(value, dict)),
            None,
        )
        last_trade = ticker.get("c") if ticker else None
        if not isinstance(last_trade, list) or not last_trade:
            raise ProviderError("Kraken returned no last-trade ticker price")
        try:
            price = Decimal(str(last_trade[0]))
        except (InvalidOperation, TypeError, ValueError) as error:
            raise ProviderError("Kraken returned an invalid ticker price") from error
        if not price.is_finite() or price <= 0:
            raise ProviderError("Kraken returned a non-positive ticker price")
        return price, datetime.now(UTC)
