import asyncio
from datetime import UTC, datetime

import httpx

from backend.app.market_data.binance import BinanceUsdMFuturesClient


def test_funding_history_accepts_missing_mark_price():
    funding_time = int(datetime(2021, 12, 14, tzinfo=UTC).timestamp() * 1000)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/fapi/v1/fundingRate"
        return httpx.Response(
            200,
            json=[
                {
                    "symbol": "BTCUSDT",
                    "fundingTime": funding_time,
                    "fundingRate": "0.0001",
                    "markPrice": "",
                }
            ],
        )

    client = BinanceUsdMFuturesClient(transport=httpx.MockTransport(handler))
    rates = asyncio.run(
        client.fetch_funding_rates(
            "BTCUSDT",
            start_time_ms=funding_time,
            end_time_ms=funding_time,
        )
    )

    assert len(rates) == 1
    assert rates[0].mark_price is None
