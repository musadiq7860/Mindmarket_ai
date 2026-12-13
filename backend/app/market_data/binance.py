from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

import httpx
from pydantic import BaseModel, ConfigDict, model_validator

SUPPORTED_INTERVALS = {
    "1s",
    "1m",
    "3m",
    "5m",
    "15m",
    "30m",
    "1h",
    "2h",
    "4h",
    "6h",
    "8h",
    "12h",
    "1d",
    "3d",
    "1w",
    "1M",
}


class ProviderError(Exception):
    pass


class CandlePayload(BaseModel):
    model_config = ConfigDict(frozen=True)

    open_time: datetime
    close_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    quote_volume: Decimal
    trade_count: int
    taker_buy_base_volume: Decimal
    taker_buy_quote_volume: Decimal

    @model_validator(mode="after")
    def validate_market_values(self):
        prices = (self.open, self.high, self.low, self.close)
        volumes = (
            self.volume,
            self.quote_volume,
            self.taker_buy_base_volume,
            self.taker_buy_quote_volume,
        )
        if any(not value.is_finite() for value in (*prices, *volumes)):
            raise ValueError("candle prices and volumes must be finite")
        if self.close_time < self.open_time:
            raise ValueError("candle close time precedes open time")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("candle high is below another OHLC value")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("candle low is above another OHLC value")
        if min(volumes) < 0:
            raise ValueError("candle volumes must be nonnegative")
        if self.trade_count < 0:
            raise ValueError("candle trade count must be nonnegative")
        return self


class BinanceSpotClient:
    def __init__(self, base_url: str, timeout_seconds: float = 10.0):
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

    async def fetch_candles(
        self,
        symbol: str,
        interval: str,
        limit: int,
    ) -> list[CandlePayload]:
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"unsupported candle interval: {interval}")

        url = f"{self._base_url}/api/v3/klines"
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.get(
                    url,
                    params={
                        "symbol": symbol.upper(),
                        "interval": interval,
                        "limit": limit,
                    },
                )
                response.raise_for_status()
                raw_candles = response.json()
        except httpx.HTTPError as error:
            raise ProviderError(f"Binance market-data request failed: {error}") from error

        if not isinstance(raw_candles, list):
            raise ProviderError("Binance returned a response in an unexpected format")
        return _parse_binance_candles(raw_candles, market_name="Binance")

    async def fetch_ticker(self, symbol: str) -> tuple[Decimal, datetime]:
        return await _fetch_binance_ticker(
            base_url=self._base_url,
            path="/api/v3/ticker/price",
            symbol=symbol,
            timeout_seconds=self._timeout_seconds,
            market_name="Binance Spot",
        )


class BinanceUsdMFuturesClient:
    def __init__(
        self,
        base_url: str = "https://fapi.binance.com",
        timeout_seconds: float = 10.0,
    ):
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds

    async def fetch_candles(
        self,
        symbol: str,
        interval: str,
        limit: int,
    ) -> list[CandlePayload]:
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"unsupported futures candle interval: {interval}")
        if limit < 1 or limit > 1500:
            raise ValueError("Binance USD-M futures candle limit must be between 1 and 1500")

        url = f"{self._base_url}/fapi/v1/klines"
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.get(
                    url,
                    params={
                        "symbol": symbol.upper(),
                        "interval": interval,
                        "limit": limit,
                    },
                )
                response.raise_for_status()
                raw_candles = response.json()
        except httpx.HTTPError as error:
            raise ProviderError(f"Binance USD-M futures request failed: {error}") from error

        if not isinstance(raw_candles, list):
            raise ProviderError("Binance futures returned an unexpected candle response")
        return _parse_binance_candles(raw_candles, market_name="Binance futures")

    async def fetch_ticker(self, symbol: str) -> tuple[Decimal, datetime]:
        return await _fetch_binance_ticker(
            base_url=self._base_url,
            path="/fapi/v1/ticker/price",
            symbol=symbol,
            timeout_seconds=self._timeout_seconds,
            market_name="Binance USD-M futures",
        )


async def _fetch_binance_ticker(
    *,
    base_url: str,
    path: str,
    symbol: str,
    timeout_seconds: float,
    market_name: str,
) -> tuple[Decimal, datetime]:
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            response = await client.get(
                f"{base_url}{path}",
                params={"symbol": symbol.upper()},
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPError as error:
        raise ProviderError(f"{market_name} ticker request failed: {error}") from error

    if not isinstance(payload, dict) or payload.get("symbol") != symbol.upper():
        raise ProviderError(f"{market_name} returned an unexpected ticker response")
    try:
        price = Decimal(str(payload["price"]))
    except (InvalidOperation, KeyError, TypeError, ValueError) as error:
        raise ProviderError(f"{market_name} returned an invalid ticker price") from error
    if not price.is_finite() or price <= 0:
        raise ProviderError(f"{market_name} returned a non-positive ticker price")
    return price, datetime.now(UTC)


def _from_milliseconds(value: object) -> datetime:
    return datetime.fromtimestamp(int(value) / 1000, tz=UTC)


def _parse_binance_candles(
    raw_candles: list[object],
    *,
    market_name: str,
) -> list[CandlePayload]:
    candles: list[CandlePayload] = []
    for raw in raw_candles:
        if not isinstance(raw, list) or len(raw) < 11:
            raise ProviderError(f"{market_name} returned a malformed candle")
        try:
            candles.append(
                CandlePayload(
                    open_time=_from_milliseconds(raw[0]),
                    open=raw[1],
                    high=raw[2],
                    low=raw[3],
                    close=raw[4],
                    volume=raw[5],
                    close_time=_from_milliseconds(raw[6]),
                    quote_volume=raw[7],
                    trade_count=raw[8],
                    taker_buy_base_volume=raw[9],
                    taker_buy_quote_volume=raw[10],
                )
            )
        except (TypeError, ValueError) as error:
            raise ProviderError(f"{market_name} returned an invalid candle: {error}") from error

    if len({candle.open_time for candle in candles}) != len(candles):
        raise ProviderError(f"{market_name} returned duplicate candle open times")
    return candles
