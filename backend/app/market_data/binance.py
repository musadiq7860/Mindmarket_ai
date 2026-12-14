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


class FundingRate(BaseModel):
    model_config = ConfigDict(frozen=True)

    funding_time: datetime
    funding_rate: Decimal
    mark_price: Decimal | None = None

    @model_validator(mode="after")
    def validate_funding_values(self):
        if not self.funding_rate.is_finite():
            raise ValueError("funding rate must be finite")
        if self.mark_price is not None and (
            not self.mark_price.is_finite() or self.mark_price <= 0
        ):
            raise ValueError("funding mark price must be finite and positive")
        return self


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
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    async def fetch_candles(
        self,
        symbol: str,
        interval: str,
        limit: int,
        *,
        start_time_ms: int | None = None,
        end_time_ms: int | None = None,
    ) -> list[CandlePayload]:
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"unsupported futures candle interval: {interval}")
        if limit < 1 or limit > 1500:
            raise ValueError("Binance USD-M futures candle limit must be between 1 and 1500")

        if start_time_ms is not None and start_time_ms < 0:
            raise ValueError("Binance futures start time must be nonnegative")
        if end_time_ms is not None and end_time_ms < 0:
            raise ValueError("Binance futures end time must be nonnegative")
        if (
            start_time_ms is not None
            and end_time_ms is not None
            and start_time_ms > end_time_ms
        ):
            raise ValueError("Binance futures start time must precede end time")

        params: dict[str, str | int] = {
            "symbol": symbol.upper(),
            "interval": interval,
            "limit": limit,
        }
        if start_time_ms is not None:
            params["startTime"] = start_time_ms
        if end_time_ms is not None:
            params["endTime"] = end_time_ms
        url = f"{self._base_url}/fapi/v1/klines"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
                raw_candles = response.json()
        except httpx.HTTPError as error:
            raise ProviderError(f"Binance USD-M futures request failed: {error}") from error

        if not isinstance(raw_candles, list):
            raise ProviderError("Binance futures returned an unexpected candle response")
        return _parse_binance_candles(raw_candles, market_name="Binance futures")

    async def fetch_historical_candles(
        self,
        symbol: str,
        interval: str,
        limit: int,
    ) -> list[CandlePayload]:
        from backend.app.market_data.service import interval_duration

        if limit < 1 or limit > 210_000:
            raise ValueError("Futures historical candle limit must be between 1 and 210000")
        duration_ms = int(interval_duration(interval).total_seconds() * 1000)
        if duration_ms <= 0:
            raise ValueError("Futures historical interval must have a positive duration")

        end_time_ms = int(datetime.now(UTC).timestamp() * 1000)
        start_time_ms = end_time_ms - duration_ms * limit
        start_time_ms -= start_time_ms % duration_ms
        cursor_ms = start_time_ms
        candles: list[CandlePayload] = []
        while cursor_ms <= end_time_ms and len(candles) < limit:
            page_limit = min(1500, limit - len(candles))
            page = await self.fetch_candles(
                symbol,
                interval,
                page_limit,
                start_time_ms=cursor_ms,
                end_time_ms=end_time_ms,
            )
            if not page:
                break
            candles.extend(page)
            next_cursor = int(page[-1].open_time.timestamp() * 1000) + 1
            if next_cursor <= cursor_ms:
                raise ProviderError("Binance futures history pagination did not advance")
            cursor_ms = next_cursor
            if len(page) < page_limit:
                break

        unique = {candle.open_time: candle for candle in candles}
        return sorted(unique.values(), key=lambda candle: candle.open_time)[-limit:]

    async def fetch_funding_rates(
        self,
        symbol: str,
        *,
        start_time_ms: int,
        end_time_ms: int,
        limit: int = 1000,
    ) -> list[FundingRate]:
        if start_time_ms < 0 or end_time_ms < start_time_ms:
            raise ValueError("Funding history requires a valid chronological time range")
        if limit < 1 or limit > 1000:
            raise ValueError("Binance funding history limit must be between 1 and 1000")
        params = {
            "symbol": symbol.upper(),
            "startTime": start_time_ms,
            "endTime": end_time_ms,
            "limit": limit,
        }
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.get(
                    f"{self._base_url}/fapi/v1/fundingRate",
                    params=params,
                )
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as error:
            raise ProviderError(f"Binance futures funding request failed: {error}") from error

        if not isinstance(payload, list):
            raise ProviderError("Binance futures returned an unexpected funding response")
        results: list[FundingRate] = []
        for item in payload:
            if not isinstance(item, dict) or item.get("symbol") != symbol.upper():
                raise ProviderError("Binance futures returned a malformed funding record")
            try:
                raw_mark_price = item.get("markPrice")
                results.append(
                    FundingRate(
                        funding_time=datetime.fromtimestamp(
                            int(item["fundingTime"]) / 1000,
                            tz=UTC,
                        ),
                        funding_rate=Decimal(str(item["fundingRate"])),
                        mark_price=(
                            Decimal(str(raw_mark_price))
                            if raw_mark_price not in (None, "")
                            else None
                        ),
                    )
                )
            except (InvalidOperation, KeyError, TypeError, ValueError) as error:
                raise ProviderError(
                    f"Binance futures returned invalid funding data: {error}"
                ) from error
        return sorted(results, key=lambda value: value.funding_time)

    async def fetch_historical_funding_rates(
        self,
        symbol: str,
        *,
        start_time_ms: int,
        end_time_ms: int,
    ) -> list[FundingRate]:
        if start_time_ms < 0 or end_time_ms < start_time_ms:
            raise ValueError("Funding history requires a valid chronological time range")
        cursor_ms = start_time_ms
        rates: list[FundingRate] = []
        while cursor_ms <= end_time_ms:
            page = await self.fetch_funding_rates(
                symbol,
                start_time_ms=cursor_ms,
                end_time_ms=end_time_ms,
                limit=1000,
            )
            if not page:
                break
            rates.extend(page)
            next_cursor = int(page[-1].funding_time.timestamp() * 1000) + 1
            if next_cursor <= cursor_ms:
                raise ProviderError("Binance funding history pagination did not advance")
            cursor_ms = next_cursor
            if len(page) < 1000:
                break
        unique = {rate.funding_time: rate for rate in rates}
        return sorted(unique.values(), key=lambda rate: rate.funding_time)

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
