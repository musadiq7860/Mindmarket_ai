import asyncio
import hashlib
import hmac
from decimal import Decimal
from urllib.parse import parse_qs

import httpx
import pytest

from backend.app.market_data.binance_testnet import (
    BINANCE_FUTURES_TESTNET_BASE_URL,
    BinanceUsdMFuturesTestnetClient,
)


def test_testnet_limit_order_is_signed_and_sent_only_to_demo_host():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL(
            f"{BINANCE_FUTURES_TESTNET_BASE_URL}/fapi/v1/order"
        )
        assert request.headers["X-MBX-APIKEY"] == "test-key"
        params = parse_qs(request.content.decode())
        signature = params.pop("signature")[0]
        signed_text = request.content.decode().split("&signature=", maxsplit=1)[0]
        expected = hmac.new(
            b"test-secret",
            signed_text.encode(),
            hashlib.sha256,
        ).hexdigest()
        assert signature == expected
        assert params["symbol"] == ["BTCUSDT"]
        assert params["side"] == ["BUY"]
        assert params["type"] == ["LIMIT"]
        assert params["quantity"] == ["0.001"]
        assert params["price"] == ["50000"]
        return httpx.Response(
            200,
            json={
                "orderId": 123,
                "clientOrderId": "test-client-order",
                "symbol": "BTCUSDT",
                "side": "BUY",
                "status": "NEW",
                "type": "LIMIT",
                "origQty": "0.001",
                "price": "50000",
            },
        )

    async def place_order():
        client = BinanceUsdMFuturesTestnetClient(
            api_key="test-key",
            api_secret="test-secret",
            transport=httpx.MockTransport(handler),
        )
        return await client.place_limit_order(
            symbol="BTCUSDT",
            side="BUY",
            quantity=Decimal("0.001"),
            price=Decimal("50000"),
        )

    result = asyncio.run(place_order())

    assert result["order_id"] == 123
    assert result["status"] == "NEW"


def test_testnet_limit_order_enforces_notional_cap_before_network_call():
    def fail_if_called(_: httpx.Request) -> httpx.Response:
        pytest.fail("The capped order must not reach the exchange.")

    async def place_order():
        client = BinanceUsdMFuturesTestnetClient(
            api_key="test-key",
            api_secret="test-secret",
            transport=httpx.MockTransport(fail_if_called),
        )
        await client.place_limit_order(
            symbol="BTCUSDT",
            side="BUY",
            quantity=Decimal("0.01"),
            price=Decimal("50000"),
        )

    with pytest.raises(ValueError, match="capped"):
        asyncio.run(place_order())
